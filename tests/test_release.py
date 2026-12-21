# ABOUTME: Tests release.sh in scratch repositories whose `github` remote is a bare repository in a temp folder:
# ABOUTME: its take_back from the script's own text, and whole runs signed with throwaway keys; nothing real is pushed.
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "release.sh"
VERSION = "2026.11.7"
# Git with no global or system config, so no signing, hooks or templates of the machine reach the scratch repos,
# and no SSH_AUTH_SOCK, so no ssh-agent is ever asked to sign.
# GIT_ALLOW_PROTOCOL=file lets git reach local repositories alone, so no URL a test gives reaches the network.
ENV = {**{name: value for name, value in os.environ.items() if name != "SSH_AUTH_SOCK"}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@b", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@b",
       "GIT_ALLOW_PROTOCOL": "file"}
REAL_GIT = shutil.which("git")
GITHUB_URL = "https://github.com/owner/project"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=ENV).stdout.strip()


def take_back_text():
    """The take_back function exactly as release.sh defines it."""
    found = re.search(r"^take_back\(\) \{\n.*?^\}\n", RELEASE.read_text(), re.S | re.M)
    assert found, "release.sh defines take_back"
    return found.group(0)


def mid_release(tmp_path, remote_url):
    """A repository caught where release.sh pushes: the bump on main, public moved and the tag made."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "work")
    git(repo, "branch", "public")
    before = {"main": git(repo, "rev-parse", "main"), "public": git(repo, "rev-parse", "public")}
    git(repo, "commit", "-q", "--allow-empty", "-m", f"Release {VERSION}")
    commit = git(repo, "commit-tree", "-m", f"{VERSION}: summary", "-p", "public",
                 git(repo, "rev-parse", "public^{tree}"))
    git(repo, "branch", "-f", "public", commit)
    git(repo, "tag", "-a", f"v{VERSION}", "-m", "summary", commit)
    git(repo, "remote", "add", "github", str(remote_url))
    return repo, before


def bare(tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    return remote


def exit_mid_push(repo, before, pushing=1):
    """Exit as release.sh does when its push exits non-zero: the EXIT trap runs take_back."""
    script = (f"set -euo pipefail\nversion={VERSION}\nremote=github\ndestination=github\npublic_before={before['public']}\n"
              f"commit={git(repo, 'rev-parse', 'public')}\ntag_object={git(repo, 'rev-parse', f'refs/tags/v{VERSION}')}\n"
              f"bumped=1; published=0; check=\"\"; pushing={pushing}\n"
              + take_back_text() + "trap take_back EXIT\nexit 1\n")
    return subprocess.run(["bash", "-c", script], cwd=repo, capture_output=True, text=True, env=ENV)


def state(repo):
    return {"main": git(repo, "rev-parse", "main"), "public": git(repo, "rev-parse", "public"),
            "tag": git(repo, "tag", "-l", f"v{VERSION}")}


def test_a_push_that_landed_though_it_reported_failure_is_not_taken_back(tmp_path):
    repo, before = mid_release(tmp_path, bare(tmp_path))
    git(repo, "push", "-q", "--atomic", "github", "public:main", f"v{VERSION}")
    kept = state(repo)
    ran = exit_mid_push(repo, before)
    assert ran.returncode == 1
    assert state(repo) == kept
    assert ran.stderr == (f"v{VERSION} is on github although the push reported a failure: kept the tag, "
                          f"public and the bump; make the release page by hand\n")


def test_a_push_that_did_not_land_is_taken_back(tmp_path):
    repo, before = mid_release(tmp_path, bare(tmp_path))
    ran = exit_mid_push(repo, before)
    assert (ran.returncode, ran.stderr) == (1, "")
    assert state(repo) == {"main": before["main"], "public": before["public"], "tag": ""}


def test_another_releases_tag_of_the_same_version_is_a_collision_and_the_release_is_taken_back(tmp_path):
    """Two checkouts counted the same version and the other pushed first: its tag is no proof that this push landed."""
    remote = bare(tmp_path)
    repo, before = mid_release(tmp_path, remote)
    other = git(repo, "commit-tree", "-m", "another release", "-p", before["public"],
                git(repo, "rev-parse", "public^{tree}"))
    tag = subprocess.run(["git", "-C", str(repo), "mktag"], check=True, capture_output=True, text=True, env=ENV,
                         input=f"object {other}\ntype commit\ntag v{VERSION}\ntagger a <a@b> 0 +0000\n\nanother release\n"
                         ).stdout.strip()
    git(repo, "push", "-q", str(remote), f"{other}:refs/heads/main", f"{tag}:refs/tags/v{VERSION}")
    ran = exit_mid_push(repo, before)
    assert (ran.returncode, ran.stderr) == (1, f"v{VERSION} on github is another release's tag: two releases took "
                                               "this version; took back the tag, public and the bump; make public "
                                               "github's main and re-run\n")
    assert state(repo) == {"main": before["main"], "public": before["public"], "tag": ""}


def test_a_remote_that_cannot_be_asked_keeps_everything(tmp_path):
    repo, before = mid_release(tmp_path, tmp_path / "missing.git")
    kept = state(repo)
    ran = exit_mid_push(repo, before)
    assert ran.returncode == 1
    assert state(repo) == kept
    assert ran.stderr.splitlines()[-1] == (f"could not check github for v{VERSION} (git ls-remote exit 128): kept the "
                                           f"tag, public and the bump; check github before re-running")


def test_a_failure_before_the_push_is_taken_back_without_asking_the_remote(tmp_path):
    repo, before = mid_release(tmp_path, tmp_path / "missing.git")
    ran = exit_mid_push(repo, before, pushing=0)
    assert (ran.returncode, ran.stderr) == (1, "")
    assert state(repo) == {"main": before["main"], "public": before["public"], "tag": ""}


def test_the_scripts_own_push_step_asks_the_remote_when_the_push_fails(tmp_path):
    repo, before = mid_release(tmp_path, tmp_path / "missing.git")
    kept = state(repo)
    push_step = re.search(r"^.*\bgit tag -a .*?\n(.*?^published=1\n)", RELEASE.read_text(), re.S | re.M).group(1)
    script = (f"set -euo pipefail\nversion={VERSION}\nremote=github\ndestination=github\npublic_before={before['public']}\n"
              f"commit={kept['public']}\nremote_main={before['public']}\n"
              f"bumped=1; published=0; check=\"\"; pushing=0\n" + take_back_text() + "trap take_back EXIT\n" + push_step)
    ran = subprocess.run(["bash", "-c", script], cwd=repo, capture_output=True, text=True, env=ENV)
    assert ran.returncode != 0
    assert state(repo) == kept
    assert ran.stderr.splitlines()[-1] == (f"could not check github for v{VERSION} (git ls-remote exit 128): kept the "
                                           f"tag, public and the bump; check github before re-running")


# Whole runs. The scratch repository holds the scripts under test on main, a `public` branch with one signed
# release tagged, and a bare `github` remote carrying that release as its main. Signing uses a throwaway private
# key file, so no ssh-agent is asked; SSH_AUTH_SOCK is dropped so a slip cannot reach one either.
SCRIPTS = ("release.sh", "public-commit.sh", "phone-builds.sh")
PUBLIC_IDENTITY = "hex <88922+hex@users.noreply.github.com>"
# An address the check must catch, joined here so this file, which is in the public tree, carries none.
def at(user, domain):
    return "@".join([user, domain])


ADDRESS = at("someone", "example.net")
EMAIL, URL, SECRET, SCRUB = "an email address", "a URL with a user name or password", "a secret", "a scrub word"


def hits(*places):
    """The check's refusal, naming each place and what it found there, never the text itself."""
    return "error: something personal would be published; fix it and re-run:\n" + "".join(f"  {place}\n" for place in places)
MAIN_FILES = {"README.md": "an app\n", "VERSION": "2026.11.10\n", ".gitignore": "main-ignore\n",
              "plugin/.claude-plugin/plugin.json": '{\n  "name": "x",\n  "version": "2026.11.10"\n}\n',
              ".cs/memory/note.md": "a session note\n"}


def keygen(folder, name):
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(folder / name)],
                   check=True, capture_output=True)
    return folder / name


def put(repo, files):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            (repo / name).write_bytes(text)
        else:
            (repo / name).write_text(text)


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """Built once, since every git exec costs a second or more on a machine whose endpoint agent inspects it."""
    root = tmp_path_factory.mktemp("release")
    release, stranger = keygen(root, "release"), keygen(root, "stranger")
    signers = f'release namespaces="git" {Path(str(release) + ".pub").read_text().strip()}\n'
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "public")
    put(repo, {".gitignore": "public-ignore\n", "release-signers": signers, "release-revoked": "",
               "VERSION": "2026.11.10\n"})
    git(repo, "add", ".")
    git(repo, "-c", "gpg.format=ssh", "-c", f"user.signingkey={release}", "commit", "-q", "-S",
        "-m", "2026.11.10: the release before")
    git(repo, "tag", "-a", "v2026.11.10", "-m", "the release before")
    git(repo, "checkout", "-q", "--orphan", "main")
    put(repo, MAIN_FILES)
    for name in SCRIPTS:
        shutil.copy2(ROOT / name, repo / name)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "work")
    git(root, "init", "-q", "--bare", "github.git")
    git(repo, "remote", "add", "github", str(root / "github.git"))
    git(repo, "push", "-q", "github", "public:main", "v2026.11.10")
    return root


class Scratch:
    """A copy of the template for one test, with stand-ins for pytest and gh first on PATH."""

    def __init__(self, tmp_path, template):
        shutil.copytree(template, tmp_path, dirs_exist_ok=True)
        self.root, self.repo, self.remote = tmp_path, tmp_path / "repo", tmp_path / "github.git"
        git(self.repo, "remote", "set-url", "github", str(self.remote))
        self.log = tmp_path / "standins.log"
        # What gh was given for the page: its --repo and its --notes, each to a file of its own.
        self.gh_repo, self.gh_notes = tmp_path / "gh-repo", tmp_path / "gh-notes"
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        # DURING_PYTEST: a command the pytest stand-in runs, between the signature and the push.
        # NOTES_REWRITE: a file python3 rewrites, to NOTES_REWRITE_TEXT, when release.sh runs it for the bump.
        (bin_dir / "python3").write_text(
            "#!/bin/sh\n"
            f'if [ "$1 $2" = "-m pytest" ]; then echo "pytest in $PWD" >> {self.log}; '
            'if [ -n "${DURING_PYTEST:-}" ]; then sh -c "$DURING_PYTEST"; fi; exit 0; fi\n'
            'if [ "$1" = - ] && [ -n "${NOTES_REWRITE:-}" ]; then echo "$NOTES_REWRITE_TEXT" > "$NOTES_REWRITE"; fi\n'
            f'exec {sys.executable} "$@"\n')
        (bin_dir / "gh").write_text(
            "#!/bin/sh\n"
            f'echo "gh $1 $2 $3" >> {self.log}\n'
            'while [ $# -gt 1 ]; do\n'
            f'  case "$1" in --repo) printf %s "$2" > {self.gh_repo};; --notes) printf %s "$2" > {self.gh_notes};; esac\n'
            '  shift\n'
            'done\n')
        for standin in bin_dir.iterdir():
            standin.chmod(0o755)
        self.env = {**ENV, "PATH": f"{bin_dir}:{os.environ['PATH']}", "RELEASE_SCRUB": "",
                    "RELEASE_SIGNING_KEY": str(tmp_path / "release")}

    def on_github(self):
        """Names the remote by a github.com URL, which release.sh requires: a git stand-in first on PATH gives the
        bare repository in that URL's place, and nothing in the scripts knows of it."""
        stand_in = self.root / "bin" / "git"
        stand_in.write_text("#!/bin/sh\n"
                            "for arg do\n"
                            "  shift\n"
                            f'  if [ "$arg" = {GITHUB_URL} ]; then set -- "$@" {shlex.quote(str(self.remote))}; '
                            'else set -- "$@" "$arg"; fi\n'
                            "done\n"
                            f'exec {shlex.quote(REAL_GIT)} "$@"\n')
        stand_in.chmod(0o755)
        git(self.repo, "remote", "set-url", "github", GITHUB_URL)
        return self

    def run(self, *args, **env):
        return subprocess.run([str(self.repo / args[0]), *args[1:]], cwd=self.repo, capture_output=True,
                              text=True, env={**self.env, **env})

    def commit_on_main(self, files):
        put(self.repo, files)
        git(self.repo, "add", *files)
        git(self.repo, "commit", "-q", "-m", "more work")

    def remote_refs(self):
        listed = git(self.remote, "for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ") for line in listed.splitlines())

    def files(self, commit):
        return set(git(self.repo, "ls-tree", "-r", "--name-only", commit).splitlines())

    def identities(self, commit):
        return git(self.repo, "log", "-1", "--format=%an <%ae>|%cn <%ce>", commit).split("|")

    def verifies(self, commit, lists="public"):
        signers = self.root / "signers"
        signers.write_text(git(self.repo, "show", f"{lists}:release-signers") + "\n")
        return subprocess.run(["git", "-c", f"gpg.ssh.allowedSignersFile={signers}", "verify-commit", commit],
                              cwd=self.repo, capture_output=True, env=ENV).returncode == 0


def test_a_release_publishes_main_minus_the_session_files_signed_under_the_public_identity(tmp_path, template):
    scratch = Scratch(tmp_path, template).on_github()
    before = git(scratch.repo, "rev-parse", "public")
    notes = tmp_path / "notes.md"
    notes.write_text("- what changed\n")
    ran = scratch.run("release.sh", "A summary", str(notes))
    assert ran.returncode == 0, ran.stderr
    commit = git(scratch.repo, "rev-parse", "public")
    version = git(scratch.repo, "show", "main:VERSION")
    assert git(scratch.repo, "rev-parse", f"{commit}^") == before
    assert git(scratch.repo, "log", "-1", "--format=%s", commit) == f"{version}: A summary"
    assert scratch.files(commit) == {"README.md", "VERSION", ".gitignore", "plugin/.claude-plugin/plugin.json",
                                     "release-signers", "release-revoked", *SCRIPTS}
    assert git(scratch.repo, "show", f"{commit}:.gitignore") == "public-ignore"
    assert scratch.identities(commit) == [PUBLIC_IDENTITY, PUBLIC_IDENTITY]
    assert scratch.verifies(commit)
    refs = scratch.remote_refs()
    assert refs["refs/heads/main"] == commit
    assert git(scratch.repo, "rev-parse", f"refs/tags/v{version}^{{commit}}") == commit
    assert f"refs/tags/v{version}" in refs
    assert git(scratch.remote, "for-each-ref", "--format=%(taggername) %(taggeremail)",
               f"refs/tags/v{version}") == PUBLIC_IDENTITY
    assert scratch.log.read_text().splitlines()[-1] == f"gh release create v{version}"
    assert scratch.gh_repo.read_text() == "github.com/owner/project"
    assert scratch.gh_notes.read_text() == ("A summary\n\n- what changed\n\n**Full changelog**: "
                                            f"https://github.com/owner/project/compare/v2026.11.10...v{version}")


def test_a_release_whose_notes_carry_an_address_stops_and_takes_the_bump_back(tmp_path, template):
    scratch = Scratch(tmp_path, template).on_github()
    notes = tmp_path / "notes.md"
    notes.write_text(f"- thanks to {ADDRESS}\n")
    before = {"main": git(scratch.repo, "rev-parse", "main"), "public": git(scratch.repo, "rev-parse", "public"),
              "remote": scratch.remote_refs()}
    ran = scratch.run("release.sh", "A summary", str(notes))
    assert ran.returncode == 1
    assert ran.stderr == hits(f"the release page:3: {EMAIL}")
    assert {"main": git(scratch.repo, "rev-parse", "main"), "public": git(scratch.repo, "rev-parse", "public"),
            "remote": scratch.remote_refs()} == before


def test_a_release_whose_public_tree_carries_an_address_stops_and_takes_the_bump_back(tmp_path, template):
    scratch = Scratch(tmp_path, template).on_github()
    scratch.commit_on_main({"README.md": f"write to {ADDRESS}\n"})
    before = {"main": git(scratch.repo, "rev-parse", "main"), "public": git(scratch.repo, "rev-parse", "public"),
              "remote": scratch.remote_refs()}
    ran = scratch.run("release.sh", "A summary")
    assert ran.returncode == 1
    assert ran.stderr == hits(f"README.md:1: {EMAIL}")
    assert {"main": git(scratch.repo, "rev-parse", "main"), "public": git(scratch.repo, "rev-parse", "public"),
            "remote": scratch.remote_refs()} == before

def test_a_release_refuses_a_public_branch_that_is_not_githubs_main(tmp_path, template):
    """A commit on public that github's main lacks would go out with the release, never checked."""
    scratch = Scratch(tmp_path, template).on_github()
    remote_main = scratch.remote_refs()["refs/heads/main"]
    notes = scratch.root / "kept.md"
    notes.write_text(f"write to {ADDRESS}\n")
    entries = git(scratch.repo, "ls-tree", "public") + f"\n100644 blob {git(scratch.repo, 'hash-object', '-w', str(notes))}\tkept.md\n"
    tree = subprocess.run(["git", "-C", str(scratch.repo), "mktree"], input=entries, check=True, capture_output=True,
                          text=True, env=ENV).stdout.strip()
    ahead = git(scratch.repo, "commit-tree", tree, "-p", "public", "-m", "a note kept on public")
    git(scratch.repo, "branch", "-f", "public", ahead)
    before = refs(scratch)
    ran = scratch.run("release.sh", "A summary")
    assert (ran.returncode, ran.stderr) == (1, f"error: public is {ahead} but github's main is {remote_main}; "
                                               "make public github's main and re-run\n")
    assert refs(scratch) == before


def test_a_release_pushes_only_onto_the_main_it_read(tmp_path, template):
    """github's main gone between the read and the push: the push would make it anew, so it is refused."""
    scratch = Scratch(tmp_path, template).on_github()
    before = {"main": git(scratch.repo, "rev-parse", "main"), "public": git(scratch.repo, "rev-parse", "public"),
              "tags": git(scratch.repo, "tag", "-l")}
    ran = scratch.run("release.sh", "A summary",
                      DURING_PYTEST=f"git -C {shlex.quote(str(scratch.remote))} update-ref -d refs/heads/main")
    assert ran.returncode != 0
    assert scratch.remote_refs() == {"refs/tags/v2026.11.10": git(scratch.repo, "rev-parse", "v2026.11.10")}
    assert {"main": git(scratch.repo, "rev-parse", "main"), "public": git(scratch.repo, "rev-parse", "public"),
            "tags": git(scratch.repo, "tag", "-l")} == before


# phone-builds.sh: main's public tree on the public repo's phone-builds branch, for Xcode Cloud, with no release.
PUBLIC_FILES = {"README.md", "VERSION", ".gitignore", "plugin/.claude-plugin/plugin.json", "release-signers",
                "release-revoked", *SCRIPTS}


def short(repo, commit):
    return git(repo, "rev-parse", "--short", commit)


def local_refs(repo):
    return set(git(repo, "for-each-ref", "--format=%(refname) %(objectname)").splitlines())


def test_a_first_phone_build_pushes_the_public_tree_as_a_root_and_moves_nothing_else(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    remote_before, local_before = scratch.remote_refs(), own_refs(scratch.repo)
    ran = scratch.run("phone-builds.sh")
    assert ran.returncode == 0, ran.stderr
    refs = scratch.remote_refs()
    commit = refs.pop("refs/heads/phone-builds")
    assert ran.stdout == f"pushed {short(scratch.repo, commit)} to phone-builds on github\n"
    assert refs == remote_before
    # The local heads and tags stay; a remote-tracking branch may follow the push, as git 2.56 moves one for a push to
    # the remote's URL and git 2.54 does not.
    assert own_refs(scratch.repo) == local_before
    assert git(scratch.repo, "rev-list", "--parents", "-n", "1", commit) == commit
    assert git(scratch.repo, "log", "-1", "--format=%s", commit) == \
        f"Phone build of main {git(scratch.repo, 'rev-parse', '--short=12', 'main')}"
    assert scratch.files(commit) == PUBLIC_FILES
    assert git(scratch.repo, "show", f"{commit}:.gitignore") == "public-ignore"
    assert scratch.identities(commit) == [PUBLIC_IDENTITY, PUBLIC_IDENTITY]
    assert scratch.verifies(commit)


def test_the_next_phone_build_parents_on_the_branch_tip_and_an_unchanged_tree_pushes_nothing(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    assert scratch.run("phone-builds.sh").returncode == 0
    first = scratch.remote_refs()["refs/heads/phone-builds"]
    scratch.commit_on_main({"README.md": "an app, built\n"})
    ran = scratch.run("phone-builds.sh")
    assert ran.returncode == 0, ran.stderr
    second = scratch.remote_refs()["refs/heads/phone-builds"]
    assert git(scratch.repo, "rev-list", "--parents", "-n", "1", second) == f"{second} {first}"
    assert git(scratch.repo, "show", f"{second}:README.md") == "an app, built"
    assert scratch.verifies(second)
    again = scratch.run("phone-builds.sh")
    assert (again.returncode, again.stderr) == (0, "")
    assert again.stdout == (f"phone-builds already carries main's public tree at {short(scratch.repo, second)}; "
                            "nothing pushed\n")
    assert scratch.remote_refs()["refs/heads/phone-builds"] == second


def dirty(scratch):
    (scratch.repo / "README.md").write_text("an edit not committed\n")
    return {}


def address(scratch):
    scratch.commit_on_main({"README.md": f"write to {ADDRESS}\n"})
    return {}


def scrub_word(scratch):
    scratch.commit_on_main({"README.md": "built by zanzibar\n"})
    return {"RELEASE_SCRUB": "zanzibar"}


def unlisted_key(scratch):
    return {"RELEASE_SIGNING_KEY": str(scratch.root / "stranger")}


def key_listed_by_main_alone(scratch):
    """main lists the stranger's key, public does not: public's list decides, never the tree being signed."""
    stranger = Path(str(scratch.root / "stranger") + ".pub").read_text().strip()
    scratch.commit_on_main({"release-signers": f'release namespaces="git" {stranger}\n'})
    return {"RELEASE_SIGNING_KEY": str(scratch.root / "stranger")}


def off_main(scratch):
    git(scratch.repo, "checkout", "-q", "-b", "side")
    return {}


@pytest.mark.parametrize("setup, error", [
    (dirty, "error: uncommitted changes\n"),
    (address, hits(f"README.md:1: {EMAIL}")),
    (scrub_word, hits(f"README.md:1: {SCRUB}")),
    (unlisted_key, "error: the signed commit does not verify against public's release-signers\n"),
    (key_listed_by_main_alone, "error: the signed commit does not verify against public's release-signers\n"),
    (off_main, "error: run from main\n"),
], ids=["dirty", "address", "scrub word", "unlisted key", "key listed by main alone", "off main"])
def test_a_phone_build_refuses_and_pushes_nothing(tmp_path, template, setup, error):
    scratch = Scratch(tmp_path, template)
    env = setup(scratch)
    before = scratch.remote_refs()
    ran = scratch.run("phone-builds.sh", **env)
    assert (ran.returncode, ran.stdout, ran.stderr) == (1, "", error)
    assert scratch.remote_refs() == before


def test_a_phone_build_that_cannot_ask_the_remote_for_the_branch_stops(tmp_path, template):
    """Not knowing whether the branch exists is not its absence: no root is made in its place."""
    scratch = Scratch(tmp_path, template)
    git(scratch.repo, "remote", "set-url", "github", str(tmp_path / "missing.git"))
    ran = scratch.run("phone-builds.sh")
    assert ran.returncode == 1
    assert ran.stderr.splitlines()[-1] == "error: could not ask github for phone-builds (git ls-remote exit 128)"


# The check for personal words. Each case runs it over lines, as a file of main's public tree that a phone build
# publishes or as a release's notes; either way it refuses before anything moves.
def refs(scratch):
    return {"local": local_refs(scratch.repo), "remote": scratch.remote_refs()}


def line_at(side, n, name="cases.md"):
    return f"{name}:{n}" if side == "tree" else f"the release page:{n + 2}"


def check_lines(tmp_path, template, side, lines, name="cases.md", scrub_list=None, **env):
    scratch = Scratch(tmp_path, template)
    if scrub_list is not None:
        put(scratch.repo, {".cs/local/release-scrub": scrub_list})
    text = "".join(f"{line}\n" for line in lines)
    if side == "tree":
        scratch.commit_on_main({name: text})
        before = refs(scratch)
        ran = scratch.run("phone-builds.sh", **env)
    else:
        scratch.on_github()
        notes = tmp_path / name
        notes.write_text(text)
        before = refs(scratch)
        ran = scratch.run("release.sh", "A summary", str(notes), **env)
    assert refs(scratch) == before
    return ran


def found(side, cases, name="cases.md"):
    """The refusal for (line, kinds) cases: the check reports every address, then every URL, secret and scrub word."""
    return hits(*[f"{line_at(side, n, name)}: {kind}" for kind in (EMAIL, URL, SECRET, SCRUB)
                  for n, (_, kinds) in enumerate(cases, 1) if kind in kinds])


JUDGED_ALONE = [
    (f"clone git@github.com:owner/repo.git or write to {ADDRESS}", [EMAIL]),
    (f"88922+hex@users.noreply.github.com and {ADDRESS}", [EMAIL]),
    ("pull https://" + at("user:token", "github.com") + "/owner/repo", [EMAIL, URL]),
    ("pull https://" + at("TOKEN", "github.com") + "/owner/repo", [EMAIL, URL]),
    ("pull https://" + at("git", "github.com") + "/owner/repo", [EMAIL, URL]),
    ("write to " + at("someone", "github.com"), [EMAIL]),
    ("write to " + at("x", "example.com.example.net"), [EMAIL]),
    ("write to " + at("x", "notexample.com"), [EMAIL]),
    ("write to " + at("x", "users.noreply.github.com.example.net"), [EMAIL]),
    ("clone ssh://" + at("git", "github.com") + "/owner/repo", [EMAIL, URL]),
    ("write to " + at("x!git", "github.com"), [EMAIL]),
    ("write to " + at("someone!", "example.net"), [EMAIL]),
    ("write to " + at("{jane}|o'neil", "example.net"), [EMAIL]),
    ('<img src="//' + at("user:pass", "example.org") + '/x.png">', [URL]),
    ("clone git@github.com:owner/repo.git", []),
    ("signed 88922+hex@users.noreply.github.com", []),
    ("write to jane@example.com or john@example.org", []),
]


@pytest.mark.parametrize("side", ["tree", "notes"])
def test_each_address_is_judged_alone_and_only_the_allowed_ones_pass(tmp_path, template, side):
    ran = check_lines(tmp_path, template, side, [line for line, _ in JUDGED_ALONE])
    assert (ran.returncode, ran.stderr) == (1, found(side, JUDGED_ALONE))


@pytest.mark.parametrize("side", ["tree", "notes"])
def test_a_file_whose_name_holds_an_allowed_domain_hides_nothing(tmp_path, template, side):
    cases = [(f"write to {ADDRESS}", [EMAIL])]
    ran = check_lines(tmp_path, template, side, [line for line, _ in cases], name="example.com.md")
    assert (ran.returncode, ran.stderr) == (1, found(side, cases, name="example.com.md"))


ANY_DOMAIN = [
    ("write to " + at("someone", "EXAMPLE.NET"), [EMAIL]),
    ("write to " + at("someone", "example.uk"), [EMAIL]),
    ("(write to " + at("someone", "example.travel") + ").", [EMAIL]),
    ("write to " + at("someone", "example.travel"), [EMAIL]),
    ("icons icon_16x16@2x.png and AppIcon@3x.PNG", []),
    ("pinned pkg@1.2.3", []),
]


@pytest.mark.parametrize("side", ["tree", "notes"])
def test_an_address_at_any_domain_in_any_case_is_found(tmp_path, template, side):
    ran = check_lines(tmp_path, template, side, [line for line, _ in ANY_DOMAIN])
    assert (ran.returncode, ran.stderr) == (1, found(side, ANY_DOMAIN))


# Secrets, joined here so this file, which is in the public tree, carries none.
SECRETS = [
    ("token " + "gh" + "p_" + "A1b2" * 9, [SECRET]),
    ("token " + "github" + "_pat_" + "11AB" * 6 + "_" + "x9" * 10, [SECRET]),
    ("slack " + "xo" + "xb-" + "1234-5678-abcdEFGH", [SECRET]),
    ("aws " + "AK" + "IA" + "ABCDEFGHIJ234567", [SECRET]),
    ("aws " + "AS" + "IA" + "ABCDEFGHIJ234567", [SECRET]),
    ("key=" + "s" + "k-" + "proj-" + "Ab3d" * 6, [SECRET]),
    ("\t" + "s" + "k-" + "ant-api03-" + "Zz9_" * 6, [SECRET]),
    ("-" * 5 + "BEGIN OPENSSH " + "PRIVATE KEY" + "-" * 5, [SECRET]),
    ("-" * 5 + "BEGIN " + "PRIVATE KEY" + "-" * 5, [SECRET]),
    ("the task-completion-validator-for-every-run agent", []),
    ("the prefixes ghp_, xoxb- and sk- alone", []),
]


@pytest.mark.parametrize("side", ["tree", "notes"])
def test_a_secret_is_found(tmp_path, template, side):
    ran = check_lines(tmp_path, template, side, [line for line, _ in SECRETS])
    assert (ran.returncode, ran.stderr) == (1, found(side, SECRETS))


def test_a_file_the_check_cannot_read_stops_the_run(tmp_path, template):
    """git grep exits 1, as for no match, on a file it cannot read: only its complaint tells the two apart."""
    scratch = Scratch(tmp_path, template)
    scratch.commit_on_main({"cases.md": "a file git cannot read\n"})
    blob = git(scratch.repo, "rev-parse", "main:cases.md")
    (scratch.repo / ".git" / "objects" / blob[:2] / blob[2:]).chmod(0)
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh")
    errors = ran.stderr.splitlines()
    assert ran.returncode == 1
    assert errors[0] == "error: could not scan the public tree:"
    # git 2.54 complains and exits 1; git 2.56 complains, calls the object corrupt and exits 128.
    unreadable = (rf"  error: unable to open loose object {blob}: Permission denied|  error: '[0-9a-f]{{40}}:cases\.md': unable to read {blob}"
                  rf"|  fatal: loose object {blob} \(stored in \.git/objects/{blob[:2]}/{blob[2:]}\) is corrupt|  git grep exited 128")
    assert len(errors) > 1 and all(re.fullmatch(unreadable, line) for line in errors[1:]), errors
    assert refs(scratch) == before


def test_a_scrub_list_the_check_cannot_read_stops_the_run(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    put(scratch.repo, {".cs/local/release-scrub": "zanzibar\n"})
    (scratch.repo / ".cs/local/release-scrub").chmod(0)
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stderr) == (1, "cat: .cs/local/release-scrub: Permission denied\n"
                                               "error: could not read .cs/local/release-scrub\n")
    assert refs(scratch) == before


SCRUB_LIST = "# names\n\nprivate[host]\ntwo words\nzz*\n"
AS_WRITTEN = [
    ("built on private[host] today", [SCRUB]),
    ("privateh is not on the list", []),
    ("written by two words today", [SCRUB]),
    ("a zz* b", [SCRUB]),
    ("z and zz are not on the list", []),
    ("matching *.md files", [SCRUB]),
    ("# names", []),
]


@pytest.mark.parametrize("side", ["tree", "notes"])
def test_scrub_words_are_matched_as_written(tmp_path, template, side):
    """Entries of .cs/local/release-scrub, a line each, and RELEASE_SCRUB's words: never a pattern or a glob."""
    ran = check_lines(tmp_path, template, side, [line for line, _ in AS_WRITTEN], scrub_list=SCRUB_LIST,
                      RELEASE_SCRUB="*.md")
    assert (ran.returncode, ran.stderr) == (1, found(side, AS_WRITTEN))


def test_a_scrub_list_with_crlf_line_ends_finds_its_words(tmp_path, template):
    """Each line's one carriage return before its newline is no part of the word."""
    scratch = Scratch(tmp_path, template)
    put(scratch.repo, {".cs/local/release-scrub": "# names\r\n\r\nzanzibar\r\n"})
    scratch.commit_on_main({"src/zanzibar/notes.md": "a page\n"})
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stderr) == (1, hits(f"src/zanzibar/notes.md (its name): {SCRUB}"))
    assert refs(scratch) == before


def test_the_check_reads_path_names(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    token = "gh" + "p_" + "A1b2" * 9
    scratch.commit_on_main({f"docs/{ADDRESS}.md": "a page\n", f"keys/{token}.txt": "a page\n",
                            "notes-zanzibar.md": "a page\n"})
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh", RELEASE_SCRUB="zanzibar")
    assert (ran.returncode, ran.stderr) == (1, hits(f"docs/{ADDRESS}.md (its name): {EMAIL}",
                                                    f"keys/{token}.txt (its name): {SECRET}",
                                                    f"notes-zanzibar.md (its name): {SCRUB}"))
    assert refs(scratch) == before


def png_with_text(keyword, text):
    """A 1x1 PNG with a tEXt chunk, whose text is Latin-1 as PNG has it, so not UTF-8."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + chunk(b"tEXt", keyword + b"\0" + text) + chunk(b"IDAT", zlib.compress(b"\0\0")) + chunk(b"IEND", b""))


def test_the_check_reads_binary_files_as_text(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    image = png_with_text(b"Author", "été ".encode("latin-1") + ADDRESS.encode())
    line = image[:image.index(ADDRESS.encode())].count(b"\n") + 1
    scratch.commit_on_main({"icon.png": image})
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stderr) == (1, hits(f"icon.png:{line}: {EMAIL}"))
    assert refs(scratch) == before


@pytest.mark.parametrize("summary", ["2026.12.1: A summary", "v2026.12.1 x", "2026.12 x", "  v1.2 x"])
def test_a_release_refuses_a_summary_starting_with_a_version(tmp_path, template, summary):
    scratch = Scratch(tmp_path, template).on_github()
    before = refs(scratch)
    ran = scratch.run("release.sh", summary)
    assert (ran.returncode, ran.stderr) == (
        1, "error: the summary starts with a version number; release.sh puts the version before it itself\n")
    assert refs(scratch) == before


def test_a_release_accepts_a_summary_starting_with_a_year(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    ran = scratch.run("release.sh", "2026 plans", "missing.md")
    assert (ran.returncode, ran.stderr) == (1, "error: no notes file at missing.md\n")


def test_a_release_whose_summary_carries_an_address_stops_and_takes_the_bump_back(tmp_path, template):
    """The summary is the signed commit's message, the tag's and the release page's first line."""
    scratch = Scratch(tmp_path, template).on_github()
    before = refs(scratch)
    ran = scratch.run("release.sh", f"Thanks to {ADDRESS}")
    assert (ran.returncode, ran.stderr) == (1, hits(f"the summary:1: {EMAIL}", f"the release page:1: {EMAIL}"))
    assert refs(scratch) == before


def test_a_release_checks_the_notes_it_read_not_the_file_as_it_is_later(tmp_path, template):
    """The notes are read once: a file made clean after that read still stops the release whose page carries them."""
    scratch = Scratch(tmp_path, template).on_github()
    notes = tmp_path / "notes.md"
    notes.write_text(f"- thanks to {ADDRESS}\n")
    before = refs(scratch)
    ran = scratch.run("release.sh", "A summary", str(notes), NOTES_REWRITE=str(notes),
                      NOTES_REWRITE_TEXT="- what changed")
    assert (ran.returncode, ran.stderr) == (1, hits(f"the release page:3: {EMAIL}"))
    assert refs(scratch) == before
    assert not scratch.gh_notes.exists()


def second_remote(scratch):
    other = scratch.root / "other.git"
    git(scratch.root, "init", "-q", "--bare", str(other))
    return other


def push_url_elsewhere(scratch):
    git(scratch.repo, "config", "remote.github.pushurl", str(second_remote(scratch)))


def two_push_urls(scratch):
    git(scratch.repo, "config", "--add", "remote.github.pushurl", str(scratch.remote))
    git(scratch.repo, "config", "--add", "remote.github.pushurl", str(second_remote(scratch)))


def two_urls(scratch):
    git(scratch.repo, "config", "--add", "remote.github.url", str(second_remote(scratch)))


def push_rewritten_elsewhere(scratch):
    """A push URL the same as the URL, so the two read alike, which git then rewrites for a push."""
    git(scratch.repo, "config", "remote.github.pushurl", str(scratch.remote))
    git(scratch.repo, "config", f"url.{second_remote(scratch)}.pushInsteadOf", str(scratch.remote))


ONE_URL = "error: github must have one URL, the same for fetch and push\n"
REWRITTEN = ("error: a url.<base>.insteadOf or pushInsteadOf rule rewrites github's URL, so git could read or push "
             "elsewhere; remove the rule and re-run\n")


@pytest.mark.parametrize("script, args, setup, error", [
    ("phone-builds.sh", (), push_url_elsewhere, ONE_URL),
    ("phone-builds.sh", (), two_push_urls, ONE_URL),
    ("phone-builds.sh", (), two_urls, ONE_URL),
    ("release.sh", ("A summary",), push_url_elsewhere, ONE_URL),
    ("phone-builds.sh", (), push_rewritten_elsewhere, REWRITTEN),
], ids=["phone push url elsewhere", "phone two push urls", "phone two urls", "release push url elsewhere",
        "phone push rewritten elsewhere"])
def test_a_remote_that_could_push_where_it_was_not_read_stops_the_run(tmp_path, template, script, args, setup, error):
    scratch = Scratch(tmp_path, template)
    setup(scratch)
    before = refs(scratch)
    ran = scratch.run(script, *args)
    assert (ran.returncode, ran.stderr) == (1, error)
    assert refs(scratch) == before
    assert git(scratch.root / "other.git", "for-each-ref") == ""


def test_a_rule_that_rewrites_the_url_to_another_github_repository_stops_the_run(tmp_path, template):
    """git hands back a URL a rule has rewritten, so the check reads the URL as configured."""
    scratch = Scratch(tmp_path, template).on_github()
    git(scratch.repo, "config", "url.https://github.com/other/project.insteadOf", GITHUB_URL)
    before = refs(scratch)
    ran = scratch.run("release.sh", "A summary")
    assert (ran.returncode, ran.stderr) == (1, REWRITTEN)
    assert refs(scratch) == before


SHARES_HISTORY = "error: phone-builds on github shares history with github's main; remove the branch there and re-run\n"


def own_refs(repo):
    """The local refs but the remote-tracking ones, which a fetch moves to what the remote has."""
    return {ref for ref in local_refs(repo) if not ref.startswith("refs/remotes/")}


def test_a_phone_build_refuses_a_branch_that_shares_history_with_the_public_main(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    git(scratch.remote, "update-ref", "refs/heads/phone-builds", "refs/heads/main")
    before = (own_refs(scratch.repo), scratch.remote_refs())
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stdout, ran.stderr) == (1, "", SHARES_HISTORY)
    assert (own_refs(scratch.repo), scratch.remote_refs()) == before


def test_a_phone_build_refuses_such_a_branch_even_when_it_carries_mains_public_tree(tmp_path, template):
    """The check comes before the one that pushes nothing for a tree the branch already carries."""
    scratch = Scratch(tmp_path, template)
    assert scratch.run("phone-builds.sh").returncode == 0
    built = scratch.remote_refs()["refs/heads/phone-builds"]
    seeded = git(scratch.repo, "commit-tree", f"{built}^{{tree}}", "-p", "public", "-m", "seeded from main")
    git(scratch.repo, "push", "-q", "--force", str(scratch.remote), f"{seeded}:refs/heads/phone-builds")
    before = (own_refs(scratch.repo), scratch.remote_refs())
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stdout, ran.stderr) == (1, "", SHARES_HISTORY)
    assert (own_refs(scratch.repo), scratch.remote_refs()) == before


def standin(scratch, name, script):
    path = scratch.root / "bin" / name
    path.write_text(script)
    path.chmod(0o755)


def mktemp_failing_after_its_first_call(scratch):
    """The first call makes the public tree's index; the scan's own calls come after it."""
    called = scratch.root / "mktemp-called"
    standin(scratch, "mktemp", "#!/bin/sh\n"
            f'if [ $# = 0 ] && [ -e {called} ]; then echo "mktemp: injected failure" >&2; exit 1; fi\n'
            f'touch {called}\nexec /usr/bin/mktemp "$@"\n')


def awk_failing_to_judge(scratch):
    """Only the step that judges each match sets kind."""
    standin(scratch, "awk", "#!/bin/sh\n"
            'if [ -n "${kind:-}" ]; then echo "awk: injected failure" >&2; exit 2; fi\n'
            'exec /usr/bin/awk "$@"\n')


@pytest.mark.parametrize("setup, error", [
    (mktemp_failing_after_its_first_call, "mktemp: injected failure\n"
                                          "error: could not scan the public tree: no file for what the search says\n"),
    (awk_failing_to_judge, "awk: injected failure\nerror: could not judge what the scan found\n"),
], ids=["mktemp", "awk"])
def test_a_scan_whose_own_steps_fail_stops_the_run(tmp_path, template, setup, error):
    scratch = Scratch(tmp_path, template)
    scratch.commit_on_main({"README.md": f"write to {ADDRESS}\n"})
    setup(scratch)
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stderr) == (1, error)
    assert refs(scratch) == before


@pytest.mark.parametrize("script", ["phone-builds.sh", "release.sh"])
def test_a_publication_pushes_no_tag_but_its_own_with_push_follow_tags_on(tmp_path, template, script):
    """An annotated tag of this repository on the tip before is reachable from what the run pushes."""
    scratch = Scratch(tmp_path, template)
    if script == "release.sh":
        scratch.on_github()
    git(scratch.repo, "config", "push.followTags", "true")
    if script == "phone-builds.sh":
        assert scratch.run(script).returncode == 0
        previous = scratch.remote_refs()["refs/heads/phone-builds"]
        scratch.commit_on_main({"README.md": "an app, built\n"})
    else:
        previous = git(scratch.repo, "rev-parse", "public")
    git(scratch.repo, "tag", "-a", "local-note", "-m", "a note never published", previous)
    ran = scratch.run(script, *(["A summary"] if script == "release.sh" else []))
    assert ran.returncode == 0, ran.stderr
    own = ("refs/heads/phone-builds" if script == "phone-builds.sh"
           else f"refs/tags/v{git(scratch.repo, 'show', 'main:VERSION')}")
    assert set(scratch.remote_refs()) == {"refs/heads/main", "refs/tags/v2026.11.10", own}


def test_a_phone_build_fetches_no_tag(tmp_path, template):
    """A tag on history the run fetches stays on the remote: release.sh numbers a release from the local tags."""
    scratch = Scratch(tmp_path, template)
    assert scratch.run("phone-builds.sh").returncode == 0
    first = scratch.remote_refs()["refs/heads/phone-builds"]
    later = git(scratch.remote, "commit-tree", f"{first}^{{tree}}", "-p", first, "-m", "built elsewhere")
    git(scratch.remote, "update-ref", "refs/heads/phone-builds", later)
    git(scratch.remote, "tag", "-a", "v2099.1.1", "-m", "a tag on the branch", later)
    tags = git(scratch.repo, "for-each-ref", "refs/tags")
    ran = scratch.run("phone-builds.sh")
    assert ran.returncode == 0, ran.stderr
    assert git(scratch.repo, "for-each-ref", "refs/tags") == tags


def test_the_check_reads_a_blob_as_the_remote_will_get_it_not_as_a_replacement_shows_it(tmp_path, template):
    """A push sends the blob the tree names, never the replacement git shows locally in its place."""
    scratch = Scratch(tmp_path, template)
    scratch.commit_on_main({"README.md": f"write to {ADDRESS}\n"})
    clean = scratch.root / "clean.md"
    clean.write_text("an app\n")
    git(scratch.repo, "replace", git(scratch.repo, "rev-parse", "main:README.md"),
        git(scratch.repo, "hash-object", "-w", str(clean)))
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stderr) == (1, hits(f"README.md:1: {EMAIL}"))
    assert refs(scratch) == before


def replaced_by_a_root(scratch, seeded):
    git(scratch.repo, "replace", "--graft", seeded)
    return SHARES_HISTORY


def grafted_as_a_root(scratch, seeded):
    (scratch.repo / ".git" / "info").mkdir(exist_ok=True)
    (scratch.repo / ".git" / "info" / "grafts").write_text(f"{seeded}\n")
    return ("error: git reads grafts from .git/info/grafts, which change the history it shows; remove them and "
            "re-run\n")


@pytest.mark.parametrize("setup", [replaced_by_a_root, grafted_as_a_root], ids=["replacement", "grafts"])
def test_a_phone_build_judges_the_history_the_remote_holds(tmp_path, template, setup):
    """A tip seeded from the public main that a local replacement or graft shows as a root still shares its history."""
    scratch = Scratch(tmp_path, template)
    seeded = git(scratch.repo, "commit-tree", "public^{tree}", "-p", "public", "-m", "seeded from main")
    git(scratch.repo, "push", "-q", str(scratch.remote), f"{seeded}:refs/heads/phone-builds")
    error = setup(scratch, seeded)
    before = (own_refs(scratch.repo), scratch.remote_refs())
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stdout, ran.stderr) == (1, "", error)
    assert (own_refs(scratch.repo), scratch.remote_refs()) == before


def test_a_phone_build_refuses_a_shallow_repository(tmp_path, template):
    """A shallow history hides what a tip shares with the public main, so the comparison cannot be trusted."""
    scratch = Scratch(tmp_path, template)
    seeded = git(scratch.repo, "commit-tree", "public^{tree}", "-p", "public", "-m", "seeded from main")
    git(scratch.repo, "push", "-q", str(scratch.remote), f"{seeded}:refs/heads/phone-builds")
    (scratch.repo / ".git" / "shallow").write_text(f"{seeded}\n")
    before = (own_refs(scratch.repo), scratch.remote_refs())
    ran = scratch.run("phone-builds.sh")
    assert (ran.returncode, ran.stdout, ran.stderr) == (
        1, "", "error: this repository is shallow, so it cannot tell what phone-builds on github shares with github's "
               "main; run git fetch --unshallow and re-run\n")
    assert (own_refs(scratch.repo), scratch.remote_refs()) == before


def scrub_list_behind_a_folder_it_cannot_search(scratch):
    put(scratch.repo, {".cs/local/release-scrub": "zanzibar\n"})
    (scratch.repo / ".cs/local").chmod(0o600)
    return "error: cannot search .cs/local for .cs/local/release-scrub\n"


def scrub_list_linking_to_nothing(scratch):
    (scratch.repo / ".cs/local").mkdir(parents=True)
    (scratch.repo / ".cs/local/release-scrub").symlink_to("missing-list")
    return "error: .cs/local/release-scrub links to nothing\n"


@pytest.mark.parametrize("setup", [scrub_list_behind_a_folder_it_cannot_search, scrub_list_linking_to_nothing],
                         ids=["folder it cannot search", "link to nothing"])
def test_a_scrub_list_the_check_cannot_reach_stops_the_run(tmp_path, template, setup):
    """Only a list that is not there is skipped: one the run cannot reach may hold a word the tree carries."""
    scratch = Scratch(tmp_path, template)
    scratch.commit_on_main({"README.md": "built by zanzibar\n"})
    error = setup(scratch)
    try:
        before = refs(scratch)
        ran = scratch.run("phone-builds.sh")
        assert (ran.returncode, ran.stderr) == (1, error)
        assert refs(scratch) == before
    finally:
        (scratch.repo / ".cs/local").chmod(0o755)


def test_a_search_whose_formatting_step_fails_silently_stops_the_run(tmp_path, template):
    """grep finds the address; the step after it exits 1 and says nothing, which only grep may do for no match."""
    scratch = Scratch(tmp_path, template).on_github()
    standin(scratch, "awk", "#!/bin/sh\n"
            'if [ -n "${label:-}" ]; then input="$(cat)"; if [ -n "$input" ]; then exit 1; fi; fi\n'
            'exec /usr/bin/awk "$@"\n')
    notes = tmp_path / "notes.md"
    notes.write_text(f"- thanks to {ADDRESS}\n")
    before = refs(scratch)
    ran = scratch.run("release.sh", "A summary", str(notes))
    assert (ran.returncode, ran.stderr) == (1, "error: could not scan the release page:\n  awk exited 1\n")
    assert refs(scratch) == before


def test_the_check_reads_link_targets_without_following_them(tmp_path, template):
    scratch = Scratch(tmp_path, template)
    (scratch.repo / "assets").symlink_to("/Users/zanzibar/assets")
    git(scratch.repo, "add", "assets")
    git(scratch.repo, "commit", "-q", "-m", "a link")
    before = refs(scratch)
    ran = scratch.run("phone-builds.sh", RELEASE_SCRUB="zanzibar")
    assert (ran.returncode, ran.stderr) == (1, hits(f"assets:1: {SCRUB}"))
    assert refs(scratch) == before


def bare_at(scratch, path):
    git(scratch.root, "init", "-q", "--bare", str(scratch.root / path))
    return str(scratch.root / path)


@pytest.mark.parametrize("url", [
    lambda scratch: str(scratch.remote),
    lambda scratch: bare_at(scratch, "github.com/owner/project.git"),
    lambda scratch: "https://github.com.example.net/owner/project",
    lambda scratch: "git@example.org:owner/project.git",
], ids=["local path", "local path through github.com", "github.com as a prefix", "another host"])
def test_a_release_refuses_a_repository_not_on_github_com(tmp_path, template, url):
    """gh makes the page on github.com, so the tag goes nowhere else; the refusal comes before the bump."""
    scratch = Scratch(tmp_path, template)
    git(scratch.repo, "remote", "set-url", "github", url(scratch))
    before = refs(scratch)
    ran = scratch.run("release.sh", "A summary")
    assert (ran.returncode, ran.stderr) == (1, "error: github must be a repository on github.com: "
                                               "https://github.com/<owner>/<name>, or git@github.com:<owner>/<name> "
                                               "with or without ssh://\n")
    assert refs(scratch) == before
