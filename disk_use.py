# ABOUTME: Counts space still allocated to files changed in the last day.
# ABOUTME: Walks trees only in a background child and shares readings between cards.
"""Run with a cutoff, CPU budget and folder paths to print one JSON line per reading."""
import asyncio
import json
import os
import stat
import sys
import time
from pathlib import Path

GB = 1_000_000_000
SF_DATALESS = 0x40000000
INTERVAL = 600
CPU_BUDGET = 20
MIN_ENTRY = 50_000_000
OVER_BUDGET = "over budget"


class BudgetExceeded(Exception):
    """The folder used its share of scanner CPU time."""


def check_limits(parent, deadline):
    if os.getppid() != parent:
        raise SystemExit
    if time.process_time() >= deadline:
        raise BudgetExceeded


def largest_entries(sizes):
    """Parents precede children. Roll each file up once, then compare against its first-level total."""
    for path in reversed(sizes):
        parent = path.rpartition("/")[0]
        if parent:
            size, at = sizes[path]
            sizes[parent][0] += size
            sizes[parent][1] = max(sizes[parent][1], at)
    entries = {}
    for path, (size, at) in sizes.items():
        if size < MIN_ENTRY:
            continue
        top = path.partition("/")[0]
        if size * 5 >= sizes[top][0] * 4:
            entries[top] = {"path": path, "bytes": size, "at": at}
    return sorted(entries.values(), key=lambda entry: (-entry["bytes"], entry["path"]))[:8]


def read_folder(folder, cutoff, requested, parent, deadline, links):
    """Allocated bytes and the largest entries. Only the root must be listable."""
    missed = 0
    first = None

    def skipped(error):
        nonlocal missed, first
        # Builds remove entries between scandir and stat.
        if not isinstance(error, FileNotFoundError):
            missed += 1
            first = first or error

    root = os.stat(folder, follow_symlinks=False)
    if not stat.S_ISDIR(root.st_mode) or getattr(root, "st_flags", 0) & SF_DATALESS:
        raise OSError(f"not a local directory: {folder}")
    pending = [(folder, "", 0)]
    total = 0
    sizes = {}
    linked = set()
    checked = 0
    while pending:
        check_limits(parent, deadline)
        path, branch, depth = pending.pop()
        descend = depth < 6 and branch.rpartition("/")[2] != ".git"
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    checked += 1
                    if checked % 128 == 0:
                        check_limits(parent, deadline)
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError as error:
                        skipped(error)
                        continue
                    if info.st_dev != root.st_dev:
                        continue
                    if depth == 0 and links is not None and stat.S_ISLNK(info.st_mode):
                        links.append(entry.path)
                    if stat.S_ISDIR(info.st_mode):
                        if not getattr(info, "st_flags", 0) & SF_DATALESS:
                            child = os.path.join(branch, entry.name) if descend else branch
                            if descend:
                                sizes[child] = [0, 0]
                            pending.append((entry.path, child, depth + 1))
                    elif stat.S_ISREG(info.st_mode) and info.st_ctime >= cutoff:
                        if info.st_nlink > 1:
                            if info.st_ino in linked:
                                continue
                            linked.add(info.st_ino)
                        size = info.st_blocks * 512
                        total += size
                        if descend and size >= MIN_ENTRY:
                            sizes[os.path.join(branch, entry.name)] = [size, info.st_ctime]
                        elif branch:
                            sizes[branch][0] += size
                            sizes[branch][1] = max(sizes[branch][1], info.st_ctime)
        except OSError as error:
            if depth == 0:
                raise
            skipped(error)
    if missed:
        noun = "entry" if missed == 1 else "entries"
        print(f"{requested!r}\t{missed} unreadable {noun}, first error: {first}", file=sys.stderr)
    return {"bytes": total, "entries": largest_entries(sizes)}


def folders(session, home, base):
    """Candidate roots for one card. The child checks existence and devices off the daemon's loop."""
    if session.get("host") or session.get("depth") or not session.get("provider"):
        return ()
    paths = []
    if session.get("path"):
        paths.append(Path(session["path"]))
    if session["provider"] == "claude" and session.get("scratchpad_dir"):
        scratch = Path(session["scratchpad_dir"])
        if (scratch.is_relative_to(base) and ".." not in scratch.parts
                and scratch.name == "scratchpad" and len(scratch.relative_to(base).parts) == 3):
            paths.append(scratch)
            slug = Path(session.get("transcript") or "").parent.name
            if slug and slug != "..":
                paths.append(base / slug)
    roots = {p for p in paths if p.is_absolute() and ".." not in p.parts and "\0" not in str(p)
             and not home.is_relative_to(p)}
    return tuple(dict.fromkeys(str(p) for p in paths if p in roots and not roots.intersection(p.parents)))


def due(paths, readings, marked):
    """Retry failures, but leave an over-budget folder alone until its last card closes."""
    return {path for path in paths if readings.get(path) is None
            or (path in marked and readings[path] != OVER_BUDGET)}


def low_space(free, threshold, low):
    """Clear the warning only after another tenth of the limit is free."""
    return free < round(threshold * GB * (11 if low else 10) / 10)


def linked_repos(links, cards, home, device, parent, deadline):
    """A shared project can have different scratch folders on different cards."""
    roots = {path: Path(path).resolve() for card in cards for path in card}
    repos = {}
    for link in links:
        check_limits(parent, deadline)
        try:
            target = Path(link).resolve(strict=True)
            if home.is_relative_to(target) or target.stat().st_dev != device or not (target / ".git").exists():
                continue
        except (OSError, RuntimeError):
            continue
        overlaps = [path for path, root in roots.items() if root.is_relative_to(target) or target.is_relative_to(root)]
        if any(set(card).isdisjoint(overlaps) for card in cards):
            repos[str(target)] = overlaps
    return dict(sorted(repos.items()))


def scan(paths, cutoff, budget=CPU_BUDGET, projects=None, cached=()):
    """Check the target of each root, keeping the spelling the card uses as its cache key."""
    parent = os.getppid()
    home = Path.home().resolve(strict=True)
    device = home.stat().st_dev
    projects = projects or {}
    pending = list(paths)
    scheduled = set(pending).union(cached)
    seen = {}
    for path in pending:
        deadline = time.process_time() + budget
        root = None
        try:
            root = Path(path).resolve(strict=True)
            if home.is_relative_to(root) or root.stat().st_dev != device:
                continue
            if root in seen:
                yield path, seen[root]
                continue
            links = [] if path in projects else None
            reading = read_folder(root, cutoff, path, parent, deadline, links)
            if links:
                repos = linked_repos(links, projects[path], home, device, parent, deadline)
                if repos:
                    reading["repos"] = repos
            check_limits(parent, deadline)
        except BudgetExceeded:
            reading = OVER_BUDGET
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, RuntimeError, ValueError) as error:
            print(f"{path!r}\t{error}", file=sys.stderr)
            reading = None
        if root is not None:
            seen[root] = reading
        yield path, reading
        if isinstance(reading, dict):
            for repo in reading.get("repos", {}):
                if repo not in scheduled:
                    pending.append(repo)
                    scheduled.add(repo)


def disk_usage(readings, total, home):
    """Round only after ranking and subtracting the entries the card can show."""
    entries = [(Path(root) / item["path"], item) for root, reading in readings.items()
               for item in reading.get("entries", ()) if item["bytes"] >= GB // 10]
    entries.sort(key=lambda pair: (-pair[1]["bytes"], pair[0]))
    paths = []
    rest = total
    for path, entry in entries[:5]:
        where = path.parent
        if where.is_relative_to(home):
            where = Path("~") / where.relative_to(home)
        paths.append({"path": str(path), "where": str(where), "gb": round(entry["bytes"] / GB, 1),
                      "at": int(entry["at"])})
        rest -= entry["bytes"]
    return {"gb": round(total / GB, 1), "top": entries[0][0].name if entries else None,
            "paths": paths, "rest_gb": round(max(0, rest) / GB, 1)}


class Disk:
    """One cache per daemon. A pass can span many rebuilds, including the start of another turn."""

    cpu_budget = CPU_BUDGET

    def __init__(self):
        self.readings = {}
        self.paths = set()
        self.projects = {}
        self.marked = set()
        self.unfinished = []
        self.totals = {}
        self.low = False
        self.reported = set()
        self.troubled = set()

    def warn(self, message, log):
        if message not in self.reported:
            self.reported.add(message)
            log(message)

    async def run(self, argv, log, timeout=300, roots=()):
        """Reap the scanner before returning, including when its parent is cancelled."""
        child = await asyncio.create_subprocess_exec(*argv, *roots, stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.PIPE)
        reading = asyncio.create_task(child.communicate())
        timed_out = False
        try:
            await asyncio.wait_for(asyncio.shield(reading), timeout)
        except asyncio.TimeoutError:
            timed_out = True
            self.warn(f"disk reading timed out after {timeout} s", log)
        finally:
            if child.returncode is None:
                try:
                    child.kill()
                except ProcessLookupError:
                    pass
            output, errors = await reading
        # A partial tree can lose different entries every pass. Remember only the root
        # until a clean reading of it, leaving the warnings for idle trees alone.
        troubled = set()
        for line in errors.decode(errors="replace").splitlines():
            root, separator, reason = line.partition("\t")
            if not separator:
                self.warn(f"disk reading: {line}", log)
            else:
                troubled.add(root)
                if root not in self.troubled:
                    log(f"disk reading {root}: {reason}")
        if child.returncode and not timed_out:
            self.warn(f"disk reading exited with {child.returncode}", log)
        # A kill can split the last line, even in the middle of a character.
        results = dict(json.loads(line) for line in output.split(b"\n")[:-1])
        self.troubled.difference_update(map(repr, results if child.returncode else roots))
        self.troubled.update(troubled)
        # A reported failure is None. Only a missing line can keep its last figure.
        self.unfinished = [path for path in roots if path not in results] if child.returncode else []
        self.marked.update(self.unfinished)
        for path in self.unfinished:
            results[path] = self.readings.get(path)
        return results

    async def refresh(self, log):
        """One low-priority child for all trees due at the start of this pass."""
        wanted = due(self.paths, self.readings, self.marked)
        if not wanted:
            return
        self.marked.clear()
        argv = ["/usr/sbin/taskpolicy", "-b", sys.executable, __file__, str(time.time() - 86400), str(self.cpu_budget)]
        argv.extend(["--projects", json.dumps(self.projects), json.dumps(sorted(self.paths - wanted))])
        try:
            # Keep the order of the unfinished tail across consecutive short passes.
            first = [path for path in self.unfinished if path in wanted]
            results = await self.run(argv, log, roots=first + sorted(wanted.difference(first)))
        except (OSError, ValueError) as error:
            self.warn(f"disk reading: {error}", log)
            results = {}
        # A project line can introduce roots the daemon did not know when it started the pass.
        for project in self.projects:
            reading = results.get(project)
            if isinstance(reading, dict):
                for repo in reading.get("repos", {}):
                    if repo not in self.paths and repo not in results:
                        self.unfinished.append(repo)
                    self.paths.add(repo)
        for path in wanted.union(results):
            if results.get(path) == OVER_BUDGET:
                log(f"disk reading {path!r}: exceeded {self.cpu_budget:g} s CPU budget")
            self.readings.pop(path, None)
            if path in self.paths and (not results or path in results):
                self.readings[path] = results.get(path)

    def free_bytes(self, log):
        """Space the current user can still allocate on the home volume."""
        try:
            volume = os.statvfs(Path.home())
            return volume.f_bavail * volume.f_frsize
        except OSError as error:
            self.warn(f"disk free: {error}", log)
            return None

    def show(self, frame, rows, sessions, settings, free):
        """Decorate top-level agent cards with the paths behind their disk totals."""
        home = Path.home()
        base = Path(f"/private/tmp/claude-{os.getuid()}")
        cards = {row["session_id"]: row for row in rows if not row["depth"]}
        paths = set()
        self.projects = {}
        self.totals = {}
        for session in sessions:
            row = cards.get(session["session_id"])
            if row is None:
                continue
            # snapshot has separated plain terminals. An unmarked agent card is Claude Code.
            roots = folders(session if session.get("provider") else dict(session, provider="claude"), home, base)
            project = str(Path(session["path"])) if session.get("path") else None
            repos = []
            if project in roots:
                self.projects.setdefault(project, []).append(roots)
                main = self.readings.get(project)
                if isinstance(main, dict) and main.get("repos"):
                    self.marked.add(project)
                    for repo, overlaps in main["repos"].items():
                        if set(roots).isdisjoint(overlaps) and not any(Path(repo).is_relative_to(r) for r in repos):
                            repos.append(repo)
                    roots += tuple(repos)
            paths.update(roots)
            readings = {path: self.readings.get(path) for path in roots if path in self.readings or path in repos}
            if OVER_BUDGET in readings.values():
                continue
            total = sum(item["bytes"] for item in readings.values() if item is not None)
            # Even small folders must age out when together they can put a card in the low-disk warning.
            if row.get("state") == "working" or row.get("busy_kids") or total >= GB:
                self.marked.update(roots)
            if not readings or None in readings.values():
                continue
            self.totals[row["session_id"]] = (project, total)
            if total >= round(settings["disk_threshold"] * GB):
                row["heavy"] = [*row.get("heavy", []), "disk"]
                row["usage"] = {**row.get("usage", {}), "disk": disk_usage(readings, total, home)}
        self.paths = paths
        self.marked.intersection_update(paths)
        self.unfinished = [path for path in self.unfinished if path in paths]
        self.troubled.intersection_update(map(repr, paths))
        self.readings = {path: value for path, value in self.readings.items() if path in paths}
        if free is not None:
            self.low = low_space(free, settings["low_disk_threshold"], self.low)
            if self.low:
                frame["disk"] = {"free_gb": free // GB, "by": self.largest(rows)}

    def largest(self, rows):
        """The first card for each project in the frame's final order, ranked before rounding."""
        projects = {}
        for row in rows:
            sid = row["session_id"]
            if sid in self.totals:
                project, total = self.totals[sid]
                projects.setdefault(project or sid, (sid, total))
        largest = sorted(projects.values(), key=lambda pair: pair[1], reverse=True)[:3]
        return [{"session_id": sid, "gb": round(size / GB, 1)} for sid, size in largest if size >= GB]


if __name__ == "__main__":
    paths = sys.argv[3:]
    projects, cached = {}, []
    if paths[:1] == ["--projects"]:
        projects, cached = json.loads(paths[1]), json.loads(paths[2])
        paths = paths[3:]
    for result in scan(paths, float(sys.argv[1]), float(sys.argv[2]), projects, cached):
        print(json.dumps(result), flush=True)
