# ABOUTME: The phone app reads every frame field the Mac's panel draws, or this file says why it does not.
# ABOUTME: The page, the daemon's frame builders and the Swift decoders supply the field names.

import ast
import json
import re
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
NOT_ON_THE_PHONE = {
    ("frame", "gateway_installed"): "Uninstall stays on the Mac",
    ("frame", "phone_rev"): "Mobile access stays on the Mac",
    ("frame", "hand_order"): "a drop on the phone reads the saved order from the settings, and its list moves only by the Mac's frames",
    ("row", "bucket"): "the phone sorts the cards into its own sections",
    ("row", "busy_kids"): "the phone lists the teammates with the state of each",
    ("row", "partner_of"): "the phone pairs two cards by `partner`",
    ("row", "position"): "the Mac's screen reader says which of iTerm2's tabs the session is in",
    ("row", "running"): "the phone reads `job`, which comes with it",
    ("subagent", "id"): "the Mac's key for a Codex job's line, never shown",
}
# Names the page uses for something else than this level's field.
ELSEWHERE = {("subagent", "effort"): "a session's effort"}


def literal_keys(mapping):
    return {key.value for key in mapping.keys if isinstance(key, ast.Constant)}


def daemon_fields():
    fields = {"frame": set(), "row": set(), "subagent": set()}
    for filename in ("sidebar.py", "disk_use.py", "taskmaster_duty.py", "omp.py"):
        tree = ast.parse((ROOT / filename).read_text())
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            # Session discovery also writes a variable named row, upstream
            # of the projection into the smaller panel payload.
            if fn.name in ("read_sessions", "read_commits", "read_project_commands", "place_ports"):
                continue
            for node in ast.walk(fn):
                if isinstance(node, ast.Dict):
                    if fn.name in ("parse_subagents", "codex_job_rows", "merge_codex_rows",
                                   "_note_agents", "_note_hub_agent", "_agent_shown"):
                        fields["subagent"].update(literal_keys(node))
                    elif fn.name == "frame":
                        fields["frame"].update(literal_keys(node))
                if fn.name == "snapshot" and isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
                    target = ast.unparse(node.targets[0])
                    if target in ("payload", "row"):
                        fields["frame" if target == "payload" else "row"].update(literal_keys(node.value))

                if not (isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store)
                        and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str)):
                    continue
                owner = ast.unparse(node.value)
                if owner in ("self.latest", "frame") or (fn.name == "snapshot" and owner == "payload"):
                    fields["frame"].add(node.slice.value)
                elif owner in ("row", "frame_row", "head", "lead", "moved[0]", "top[lower][0]", "block[0]"):
                    fields["row"].add(node.slice.value)
    return fields


# The same names also occur on DOM nodes and unrelated records. Only count
# reads of keys the daemon puts on this particular level of the frame.
RECEIVERS = {
    "frame": r"snapshot|LATEST|frame|lastSnapshot",
    "row": r"row|lead|r|mate|parent|from|to|one|was|partner|cardRow\([^()]*\)",
    "subagent": r"sub",
}


def page_script():
    page = (ROOT / "page.html").read_text()
    script = re.search(r"<script>(.*?)</script>", page, re.S)
    first = page.count("\n", 0, script.start(1)) + 1
    # Preserve line numbers and template interpolations. The meter and
    # History functions use row for DOM elements or historical records.
    skip = (r"""'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|/\*.*?\*/|//[^\n]*"""
            r"|^function (?:paintCodex|meterRow|pastEntry|reopenPast|activity\w+)\(.*?^}")
    return re.sub(skip, lambda m: "\n" * m[0].count("\n"), script[1], flags=re.S | re.M), first


def page_reads():
    code, first = page_script()
    reads = {}
    for level, written in daemon_fields().items():
        pattern = re.compile(rf"\b(?:{RECEIVERS[level]})\??\.(\w+)\b(?!\s*=(?!=))")
        for number, line in enumerate(code.splitlines(), first):
            for match in pattern.finditer(line):
                if match[1] in written and not re.search(r"\bdelete\s+$", line[:match.start()]):
                    reads.setdefault((level, match[1]), number)
    return reads


def methods(source):
    # Decoder methods are indented one level. Nested closures end deeper.
    return dict(re.findall(r"^    (?:\w+ )*func (\w+)\(.*?\{(.*?)^    }", source, re.M | re.S))


def decoder_keys(body, receiver, helpers, seen):
    # Follow calls on the same FrameFields only. A nested object's reads
    # (e.g. details?.optional) belong to neither the row nor the subagent.
    prefix = rf"{receiver}\." if receiver else r"(?:self\.)?"
    calls = rf"(?<![\w.]){prefix}"
    keys = set(re.findall(calls + r'(?:required|optional)\(\s*"(\w+)"', body))
    for name in re.findall(calls + r"(\w+)\(", body):
        if name in helpers and name not in seen:
            seen.add(name)
            keys.update(decoder_keys(helpers[name], None, helpers, seen))
    return keys


def phone_reads():
    helpers = {}
    objects = {}
    decode = ""
    for path in (ROOT / "phone-app/Sources/PhonePairing").glob("*.swift"):
        source = re.sub(r"//[^\n]*|/\*.*?\*/", "", path.read_text(), flags=re.S)
        if path.name == "PanelEvent.swift":
            decode = methods(source)["decode"]
        for kind, body in re.findall(r"(?:struct|extension) Frame(Fields|JSON) \{(.*?)^}", source, re.M | re.S):
            (helpers if kind == "Fields" else objects).update(methods(body))

    frame = decoder_keys(decode, "root", helpers, set())
    frame.update(re.findall(r'\bsection\(\s*"(\w+)"', decode))
    reads = {("frame", key) for key in frame}
    for level in ("row", "subagent"):
        body = objects[level]
        receiver = re.search(r"let (\w+) = try object\(\)", body)[1]
        reads.update((level, key) for key in decoder_keys(body, receiver, helpers, set()))
    return reads


def test_phone_reads_panel_fields_at_their_frame_level():
    page = page_reads()
    phone = phone_reads()
    for level in RECEIVERS:
        assert any(kind == level for kind, _ in page), f"No page reads found for {level}"
        assert any(kind == level for kind, _ in phone), f"No phone reads found for {level}"

    errors = []
    for field in sorted(page.keys() - phone - NOT_ON_THE_PHONE.keys()):
        errors.append(f"page.html:{page[field]} {'.'.join(field)} missing from phone decoder")
    for field in sorted(NOT_ON_THE_PHONE):
        name = ".".join(field)
        if field not in page:
            errors.append(f"NOT_ON_THE_PHONE {name} is no longer read by page.html")
        if field in phone:
            errors.append(f"NOT_ON_THE_PHONE {name} is now read by the phone")
    if errors:
        pytest.fail("\n".join(errors), pytrace=False)


def test_the_page_reads_no_frame_field_through_a_name_this_file_does_not_know():
    code, _ = page_script()
    page = page_reads()
    unknown = [f"{level}.{name}" for level, names in daemon_fields().items() for name in sorted(names)
               if (level, name) not in page and (level, name) not in ELSEWHERE and re.search(rf"\.{name}\b", code)]
    assert unknown == []


@pytest.mark.parametrize("fixture", ["daemon-frame.json", "daemon-frame-resting.json"])
def test_every_field_of_a_frame_a_rebuild_sends_is_found_in_the_daemon(fixture):
    frame = json.loads((ROOT / "phone-app/Tests/Fixtures" / fixture).read_text())
    rows = [row for group in frame["groups"] for row in group["rows"]]
    subagents = [sub for row in rows for sub in row.get("subagents", [])]
    written = daemon_fields()
    assert set(frame) - written["frame"] == set()
    assert {name for row in rows for name in row} - written["row"] == set()
    assert {name for sub in subagents for name in sub} - written["subagent"] == set()
