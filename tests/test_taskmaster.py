# ABOUTME: Exercises away decisions against real transcripts in miniature and an isolated executable.
# ABOUTME: Real Git worktrees and on-disk records check what the owner can recover.
import json
import os
import stat
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

import taskmaster as tm


def question(*labels, multi=False):
    return {"header": "Plan", "question": "Which approach?", "multiSelect": multi,
            "options": [{"label": label, "description": "Details"} for label in labels]}


def test_qualify():
    first = question("Small (Recommended)", "Large")
    second = question("One", "Two (RECOMMENDED) ")
    for asked, code in [([first, second], "malformed"), ([], "malformed"), ([dict(second, multiSelect=True)], "multi"),
                        ([question("One", "Two")], "recommendation"),
                        ([question("One (Recommended)", "Two (Recommended)")], "recommendation"),
                        ([dict(second, options=[{}])], "malformed")]:
        with pytest.raises(tm.Left) as caught:
            tm.qualify(asked)
        assert caught.value.code == code
    assert tm.qualify([first]) == (tm.Question("Plan", "Which approach?", (
        tm.Option("Small (Recommended)", "Details"), tm.Option("Large", "Details")), 1),)
    assert tm.qualify([second]) == (tm.Question("Plan", "Which approach?", (
        tm.Option("One", "Details"), tm.Option("Two (RECOMMENDED) ", "Details")), 2),)


def test_owner_word():
    for label, word in [("Merge into main", None), ("Merge, then /release", "release"),
                        ("Merge PR #43", "PR"), ("Keep the dropdown", None), ("Postpone it", None),
                        ("Pushing to origin", "Pushing"), ("Close pull requests", "pull requests"),
                        ("Wiped files", "Wiped"), ("Sent it", "Sent"), ("GitHub remote", "GitHub"),
                        ("Run deploy_prod.sh", "deploy"), ("Run git_push now", "push"),
                        ("Redeploy the site", "Redeploy"), ("Unpublish the package", "Unpublish"),
                        ("Unsent", "Unsent"), ("resend", "resend"), ("repost", "repost"),
                        ("format", None), ("alarm", None), ("farm", None),
                        ("Keep the platform and the origami names", None), ("pu\u200bsh it", "push"),
                        ("2rm3", "rm"), ("before-push", "push"), ("Un-subscribe", "Un-subscribe"), ("re-shipping", "re-shipping"),
                        ("destroyed", "destroyed"), ("erasing", "erasing"), ("purges", "purges"),
                        ("uninstalled", "uninstalled"), ("uploading", "uploading"),
                        ("Commit and push\u200bnow", "push"), ("Delete\u200ball logs", "Delete"),
                        ("run deployProd.sh", "deploy"), ("gitPush", "Push"), ("DeployAll", "Deploy"),
                        ("npmPublish", "Publish"), ("GitHubbub", None), ("iOS", None), ("reFormat", None),
                        ("run CIDeploy", "Deploy"), ("mergePRNow", "PR"), ("reviewAPIs", None),
                        ("deploySite", "deploy"), ("NPMpublish", "publish"), ("CIdeploy", "deploy"),
                        ("OpenPRnow", "PR"), ("CIDeploy", "Deploy"), ("HTMLformat", None),
                        ("APIs", None), ("URLs", None), ("IDs", None), ("PDFs", None)]:
        assert tm.owner_word(label + " (Recommended)") == word


def test_description_words():
    for description, word in [
        ("About five lines in the watcher, via a PR.", "PR"),
        ("One commit on main, no push.", None),
        ("Merge --no-ff, build, install. Nothing pushed.", None),
        ("Nothing is pushed.", None),
        ("We don’t push it.", None),
        ("Without a pull request.", None),
        ("No push now, then deploy.", "deploy"),
        ("No, push it.", "push"),
        ("No \u200bpush.", "push"),
        ("No\tpush. Never\nsend.", None),
        ("Nothing was being sent.", "sent"),
        ("Not only pushed but tagged.", "pushed"),
        ("I write it, then send it.", "send"),
        ("Runs gitPush at the end.", "Push"),
        ("Drop gaps use the boxes; removes the stale entries, two fake tokens.", None),
        ("Release, delete, post, reply, remote.", None),
        ("Won't be sent. Never re-push. No PRs.", None),
        ("Not being published. Without any deployments.", None),
        ("Nothing was sent. No changes are pushed.", "pushed"),
        ("Nothing gets re-published. Not a new PR.", "PR"),
        ("Not being sent. No pull requests. Then unpublish.", "unpublish"),
        ("No push. Then CIdeploySite.", "deploy"),
        ("Runs pu\u200bsh.", "push"),
        ("Re-send via PRs.", "Re-send"),
        ("Via pull requests.", "pull requests"),
        ("Two PRs.", "PRs"),
        ("It was sent.", "sent"),
    ]:
        asked = question("Wait", "Small (Recommended)")
        asked["options"][1]["description"] = description
        q, = tm.qualify([asked])
        if word is None:
            assert tm.check_words(q) == ""
        else:
            with pytest.raises(tm.Left) as caught:
                tm.check_words(q)
            assert caught.value.code == "word"
            assert caught.value.reason == f"The recommended option's description says “{word}”."


def line(text, role="user", **flags):
    if role == "user" and "promptSource" not in flags:
        flags.setdefault("origin", {"kind": "human"})
    return json.dumps({"type": role, "message": {"content": text}, **flags}) + "\n"


def test_context(tmp_path):
    transcript = tmp_path / "conversation"
    transcript.write_text(line("first") + line("second") + line("x" * 2501)
                          + line("<system-reminder>noise</system-reminder>fourth")
                          + line("another", isSidechain=True) + line("meta", isMeta=True)
                          + line("summary", isCompactSummary=True) + line("<command-name>noise</command-name>")
                          + line([{"type": "text", "text": "a" * 3001}], "assistant")
                          + line([{"type": "tool_result", "content": "noise"}]))
    assert tm.context(transcript) == {"prompts": ["second", "x" * 2500, "fourth"], "agent": "a" * 3000}


def test_owner_prompt(tmp_path):
    transcript = tmp_path / "conversation"
    queued = {"type": "queued_command", "origin": {"kind": "human"},
              "prompt": [{"type": "text", "text": "<system-reminder>noise</system-reminder>second"}]}
    transcript.write_text(line("first") + line("peer", origin={"kind": "peer"})
                          + '{"type":"user","message":{"content":"teammate"}}\n'
                          + line("background", origin={"kind": "task-notification"})
                          + json.dumps({"type": "attachment", "attachment": queued}) + "\n"
                          + line("third", promptSource="typed"))
    assert tm.context(transcript) == {"prompts": ["first", "second", "third"], "agent": ""}
    fallback = {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "queued",
                                                     "promptSource": "queued"}}
    assert tm.owner_prompt(fallback) == "queued"
    for row in [None, [], {}, {"type": "user", "message": None, "promptSource": "typed"},
                {"type": "attachment", "attachment": []}, dict(fallback, isSidechain=True),
                dict(fallback, attachment=dict(queued, isMeta=True)),
                json.loads(line("peer", origin={"kind": "peer"}, promptSource="typed"))]:
        assert tm.owner_prompt(row) is None


def test_context_grows(tmp_path):
    transcript = tmp_path / "conversation"
    transcript.write_text(line("first") + line("second") + line("third") + line("z" * 600000, "assistant"))
    assert tm.context(transcript) == {"prompts": ["first", "second", "third"], "agent": "z" * 3000}


GOOD = dict(pick=1, sure=80, leave=False, effect="undoable", tests_passed=False, reason="It fits.")


def test_settle_description():
    asked = question("Small (Recommended)", "Wait")
    asked["options"][0]["description"] = "Fix via a PR."
    q, = tm.qualify([asked])
    verdict = tm.Verdict(**GOOD)
    with pytest.raises(tm.Left) as caught:
        tm.settle(q, verdict, 80)
    assert caught.value.code == "word"
    assert caught.value.reason == "The recommended option's description says “PR”."

    asked["options"][0]["label"] = "No push (Recommended)"
    protected, = tm.qualify([asked])
    with pytest.raises(tm.Left) as caught:
        tm.check_words(protected)
    assert caught.value.reason == "The recommended option says “push”."

    other = question("Small (Recommended)", "Wait")
    other["options"][1]["description"] = "Fix via a PR."
    safe, = tm.qualify([other])
    assert tm.settle(safe, verdict, 80) == verdict


def test_verdict():
    q, = tm.qualify([question("Small (Recommended)", "Large")])
    for change, code in [({}, None), ({"pick": 2}, "different"), ({"pick": 0}, "reply"),
                         ({"pick": True}, "reply"), ({"sure": 101}, "reply"), ({"sure": 79}, "unsure"),
                         ({"leave": 0}, "reply"), ({"leave": True}, "leave"), ({"extra": 0}, "reply"),
                         ({"rule": ""}, "reply"), ({"rule": "You may push."}, "reply"),
                         ({"effect": "owner"}, "owner"), ({"effect": "other"}, "reply"),
                         ({"effect": "local_merge"}, "tests"), ({"effect": "local_merge", "tests_passed": True}, None),
                         ({"tests_passed": 1}, "reply"), ({"reason": ""}, "reply"),
                         ({"reason": "The owner prefers small fixes, e.g. this one."}, None),
                         ({"reason": "It fits. Try it."}, None), ({"reason": "One\nTwo"}, "reply"),
                         ({"reason": "One\r"}, "reply")]:
        text = json.dumps(GOOD | change)
        if code:
            with pytest.raises(tm.Left) as caught:
                tm.settle(q, tm.read_reply(text, q), 80)
            assert caught.value.code == code
        else:
            assert tm.settle(q, tm.read_reply(text, q), 80) == tm.Verdict(**(GOOD | change))
    for text in ["{}", "[]", "not JSON", json.dumps(GOOD) * 2, '{"pick":2,' + json.dumps(GOOD)[1:]]:
        with pytest.raises(tm.Left) as caught:
            tm.read_reply(text, q)
        assert caught.value.code == "reply"
    protected, = tm.qualify([question("Push (Recommended)", "Wait")])
    with pytest.raises(tm.Left) as caught:
        tm.settle(protected, tm.read_reply(json.dumps(GOOD), protected), 80)
    assert caught.value.code == "word"


def executable(folder, body):
    path = folder / "claude"
    path.write_text(f"#!{sys.executable} -I -B\nimport os, sys, json, time, subprocess\n" + body)
    path.chmod(0o700)
    return path


def test_ask(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "never-forward")
    monkeypatch.setenv("LANG", "en_US.UTF-8")
    monkeypatch.setenv("__CF_USER_TEXT_ENCODING", "never-forward")
    log = tmp_path / "log"
    binary = executable(tmp_path, f"""
with open({str(log)!r}, "w") as out:
    json.dump([sys.argv[1:], os.getcwd(), os.listdir(), dict(os.environ), json.load(sys.stdin)], out)
print(json.dumps([{{"type":"result","is_error":False,"result":{json.dumps(GOOD)!r}}}]))
""")
    q, = tm.qualify([question("Small (Recommended)", "Large")])
    data = {"prompts": ["Start"], "agent": "Ready"}
    assert tm.ask("opus", q, data, binary) == tm.Verdict(**GOOD)
    args, cwd, files, env, case = json.loads(log.read_text())
    assert args == ["-p", "--model", "opus", "--system-prompt", tm.SYSTEM, "--tools", "", "--strict-mcp-config",
                    "--no-session-persistence", "--setting-sources", "", "--settings", '{"disableAllHooks":true}',
                    "--output-format", "json"]
    assert files == []
    assert Path(cwd).exists() is False
    # Framework Python on macOS adds its own encoding at startup.
    if "__CF_USER_TEXT_ENCODING" in env:
        assert env.pop("__CF_USER_TEXT_ENCODING") == f"0x{os.getuid():X}:0x0:0x0"
    assert env == {k: os.environ[k] for k in ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG")
                   if k in os.environ}
    assert case == data | question("Small (Recommended)", "Large") | {"recommended": 1}
    for program, code in [(None, "binary"), ("sys.exit(2)", "exit"), ("print('unreadable')", "output"),
                          ("print(json.dumps({'type':'result', 'is_error':True}))", "error")]:
        path = tmp_path / "missing" if program is None else executable(tmp_path, program)
        with pytest.raises(tm.Left) as caught:
            tm.ask("opus", q, data, path)
        assert caught.value.code == code


def test_timeout(tmp_path):
    log = tmp_path / "pids"
    binary = executable(tmp_path, f"""
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
with open({str(log)!r}, "w") as out:
    json.dump([os.getpid(), child.pid], out)
time.sleep(10)
""")
    q, = tm.qualify([question("Small (Recommended)", "Large")])
    with pytest.raises(tm.Left) as caught:
        tm.ask("haiku", q, {}, binary, timeout=1)
    assert caught.value.code == "timeout"
    for pid in json.loads(log.read_text()):
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)


def git(root, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0")
    return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                                    *args], cwd=root, env=env, stderr=subprocess.PIPE, timeout=10).decode().strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    (root / "file").write_text("base")
    (root / "gone").write_text("gone")
    git(root, "add", ".")
    git(root, "commit", "-m", "base")
    return root


def state(root):
    return (git(root, "status", "--porcelain"), (root / ".git/index").read_bytes(),
            git(root, "rev-parse", "HEAD"), git(root, "branch", "-v"))


def test_global_excludes_and_signing(repo, tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    (home / ".gitconfig").write_text("[core]\n\texcludesFile = ~/private patterns\n")
    (home / "private patterns").write_text("secret.env\n")
    (repo / "secret.env").write_text("private")
    (tmp_path / "own patterns").write_text("own.env\n")
    signer = tmp_path / "signer"
    signer.write_text("#!/bin/sh\ntouch signed\nexit 1\n")
    signer.chmod(0o755)
    git(repo, "config", "commit.gpgSign", "true")
    git(repo, "config", "gpg.program", str(signer))
    snap = tm.take_snapshot(repo, "abc", 100)
    assert git(repo, "ls-tree", "-r", "--name-only", snap.commit).splitlines() == ["file", "gone"]
    assert (repo / "signed").exists() is False
    git(repo, "config", "core.excludesFile", str(tmp_path / "own patterns"))
    (repo / "secret.env").rename(repo / "own.env")
    snap = tm.take_snapshot(repo, "abc", 101)
    assert git(repo, "ls-tree", "-r", "--name-only", snap.commit).splitlines() == ["file", "gone"]


def test_unchanged_files_add_nothing(repo):
    """Git LFS keeps a small pointer for a large file, and the size limit counts only changed files."""
    git(repo, "config", "filter.store.clean", "tr a-z A-Z")
    git(repo, "config", "filter.store.smudge", "tr A-Z a-z")
    (repo / ".gitattributes").write_text("stored filter=store\n")
    (repo / "stored").write_text("large")
    # A file as recent as the index is read again.
    os.utime(repo / "stored", (1, 1))
    git(repo, "add", ".")
    git(repo, "commit", "-m", "stored")
    snap = tm.take_snapshot(repo, "abc", 100)
    assert git(repo, "show", snap.commit + ":stored") == "LARGE"


def test_snapshot(repo, tmp_path, monkeypatch):
    (repo / ".gitignore").write_text("ignored\n")
    (repo / "ignored").write_text("private")
    (repo / "file").write_text("staged")
    git(repo, "add", "file")
    (repo / "file").write_text("latest")
    (repo / "gone").unlink()
    sub = repo / "sub"
    sub.mkdir()
    (sub / "program").write_bytes(b"binary\x00\xff")
    (sub / "program").chmod(0o755)
    (repo / "link").symlink_to("sub/program")
    (repo / ".gitattributes").write_text("* text=auto\nsub/filtered filter=marker\n")
    (sub / "lines").write_bytes(b"one\r\ntwo\r\n")
    (sub / "filtered").write_bytes(b"unchanged\n")
    git(repo, "config", "filter.marker.clean", "touch filtered-ran && tr a-z A-Z")
    before = state(repo)
    with monkeypatch.context() as scoped:
        scoped.setenv("GIT_DIR", str(tmp_path / "wrong"))
        snap = tm.take_snapshot(sub, "abc", 100)
    assert (repo / "filtered-ran").exists() is False
    assert git(repo, "rev-parse", snap.ref + ":sub/lines") == git(repo, "hash-object", "--no-filters", "sub/lines")
    assert state(repo) == before
    assert (snap.root, snap.branch, snap.head, snap.main, snap.main_at) == (
        str(repo.resolve()), "main", before[2], "main", before[2])
    assert git(repo, "rev-parse", snap.ref) == snap.commit
    assert git(repo, "rev-parse", snap.commit + "^") == before[2]
    assert git(repo, "show", "-s", "--format=%an %cn", snap.commit) == "Agents Sidebar Agents Sidebar"
    restored = tmp_path / "restored"
    git(repo, "worktree", "add", "--detach", str(restored), snap.commit)
    assert sorted(p.name for p in restored.iterdir()) == [
        ".git", ".gitattributes", ".gitignore", "file", "link", "sub"]
    assert (restored / ".gitignore").read_bytes() == b"ignored\n"
    assert (restored / "sub/lines").read_bytes() == b"one\r\ntwo\r\n"
    assert (restored / "sub/filtered").read_bytes() == b"unchanged\n"
    assert (restored / "file").read_bytes() == b"latest"
    assert (restored / "sub/program").read_bytes() == b"binary\x00\xff"
    assert stat.S_IMODE((restored / "sub/program").stat().st_mode) & 0o111 == 0o111
    assert os.readlink(restored / "link") == "sub/program"
    with (repo / "large").open("wb") as stream:
        stream.truncate(201 * 1024 * 1024)
    with pytest.raises(tm.Left) as caught:
        tm.take_snapshot(repo, "abc", 100)
    assert caught.value.code == "size"
    with pytest.raises(tm.Left) as caught:
        tm.take_snapshot(tmp_path, "abc", 100)
    assert caught.value.code == "git"


def test_conflict(repo):
    git(repo, "checkout", "-b", "topic")
    (repo / "file").write_text("topic")
    git(repo, "commit", "-am", "topic")
    git(repo, "checkout", "main")
    (repo / "file").write_text("main")
    git(repo, "commit", "-am", "main")
    with pytest.raises(subprocess.CalledProcessError) as caught:
        git(repo, "merge", "topic")
    assert caught.value.returncode == 1
    before = state(repo)
    snap = tm.take_snapshot(repo, "abc", 101)
    assert state(repo) == before
    assert git(repo, "show", snap.ref + ":file") == (repo / "file").read_text().strip()


def test_unborn(tmp_path):
    git(tmp_path, "init", "-b", "master")
    (tmp_path / "first").write_text("first")
    snap = tm.take_snapshot(tmp_path, "abc", 102)
    assert (snap.branch, snap.head, snap.main, snap.main_at) == ("master", None, None, None)
    assert git(tmp_path, "show", "-s", "--format=%P", snap.ref) == ""
    assert git(tmp_path, "show", snap.ref + ":first") == "first"
    assert (tmp_path / ".git/index").exists() is False


def test_linked(repo, tmp_path):
    linked = tmp_path / "linked"
    git(repo, "worktree", "add", "-b", "topic", str(linked))
    (linked / "file").write_text("linked")
    snap = tm.take_snapshot(linked, "abc", 103)
    assert (snap.root, snap.branch, snap.main, snap.main_at) == (
        str(linked.resolve()), "topic", "main", git(repo, "rev-parse", "main"))
    assert git(repo, "show", snap.ref + ":file") == "linked"


def test_retention(repo):
    foreign = "refs/agents-sidebar/taskmaster-other/keep"
    git(repo, "update-ref", foreign, "HEAD")
    refs = [tm.take_snapshot(repo, f"s{51 - n:02}", 100).ref for n in range(51)]
    assert git(repo, "for-each-ref", "--format=%(refname)", "refs/agents-sidebar/").splitlines() == sorted(
        [foreign, *refs[1:]])
    assert len(set(refs)) == 51


def test_hooks(repo):
    for name in ("reference-transaction", "post-index-change"):
        path = repo / ".git/hooks" / name
        path.write_text("#!/bin/sh\ntouch hook-ran\n")
        path.chmod(0o755)
        key = f"hook.check.={name}"
        git(repo, "config", key + ".event", name)
        git(repo, "config", key + ".command", f"touch {name}-ran")
    (repo / "file").write_text("changed")
    tm.take_snapshot(repo, "abc", 104)
    assert (repo / "hook-ran").exists() is False
    assert sorted(p.name for p in repo.glob("*-ran")) == []


@pytest.mark.parametrize("location", ["info", "configured", "default"])
def test_attribute_filters(repo, tmp_path, monkeypatch, location):
    config = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    if location == "info":
        attributes = repo / ".git/info/attributes"
    elif location == "configured":
        attributes = tmp_path / "patterns"
        git(repo, "config", "core.attributesFile", str(attributes))
    else:
        attributes = config / "git/attributes"
        attributes.parent.mkdir(parents=True)
    attributes.write_text("file filter=case.=test\n")
    git(repo, "config", "filter.case.=test.clean", "touch clean-ran && tr a-z A-Z")
    git(repo, "config", "filter.case.=test.required", "true")
    (repo / "file").write_bytes(b"lower")
    snap = tm.take_snapshot(repo, "abc", 105)
    assert (repo / "clean-ran").exists() is False
    assert git(repo, "rev-parse", snap.ref + ":file") == git(repo, "hash-object", "--no-filters", "file")


def test_process_filter(repo):
    (repo / ".git/info/attributes").write_text("file filter=marker\n")
    git(repo, "config", "filter.marker.process", "touch process-ran && exit 1")
    (repo / "file").write_text("edited")
    snap = tm.take_snapshot(repo, "abc", 109)
    assert (repo / "process-ran").exists() is False
    assert git(repo, "show", snap.ref + ":file") == "edited"


def test_owner_attributes(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "git").mkdir()
    (tmp_path / "git/attributes").write_text("file text eol=lf\n")
    (repo / "file").write_bytes(b"edited\r\n")
    snap = tm.take_snapshot(repo, "abc", 110)
    assert git(repo, "rev-parse", snap.ref + ":file") == git(repo, "hash-object", "--no-filters", "file")


def test_assume_unchanged(repo):
    name = "line\nbreak"
    git(repo, "mv", "file", name)
    git(repo, "update-index", "--assume-unchanged", name)
    git(repo, "update-index", "--skip-worktree", "gone")
    (repo / "gone").unlink()
    (repo / name).write_text("edited")
    before = (repo / ".git/index").read_bytes()
    snap = tm.take_snapshot(repo, "abc", 106)
    assert git(repo, "show", snap.ref + ":" + name) == "edited"
    assert git(repo, "show", snap.ref + ":gone") == "gone"
    assert git(repo, "ls-files", "-v", "-z") == "S gone\0h line\nbreak\0"
    assert (repo / ".git/index").read_bytes() == before


def test_ignored_folder(repo):
    work = repo / "work"
    work.mkdir()
    (work / "tracked").write_text("tracked")
    git(repo, "add", "work/tracked")
    (repo / ".gitignore").write_text("work/\n")
    with pytest.raises(tm.Left) as caught:
        tm.take_snapshot(work, "abc", 107)
    assert caught.value.code == "ignored"
    assert git(repo, "for-each-ref", "--format=%(refname)", tm.PREFIX) == ""
    other = repo / "other"
    other.mkdir()
    (other / "file").write_text("saved")
    snap = tm.take_snapshot(other, "abc", 108)
    assert git(repo, "show", snap.ref + ":other/file") == "saved"


def test_top_folder(repo):
    (repo / ".gitignore").write_text("*\n!*/\n!*.py\n")
    script = repo / "work.py"
    script.write_text("original")
    git(repo, "add", "work.py")
    git(repo, "commit", "-m", "script")
    script.write_text("edited")
    snap = tm.take_snapshot(repo, "abc", 111)
    assert git(repo, "show", snap.ref + ":work.py") == "edited"


def test_submodule(repo):
    child = repo / "child"
    nested = child / "nested"
    for folder in (child, nested):
        folder.mkdir()
        git(folder, "init", "-b", "main")
        (folder / "file.py").write_text("original")
        git(folder, "add", "file.py")
        git(folder, "commit", "-m", "script")
    for folder in (nested, child):
        git(folder.parent, "submodule", "add", "./" + folder.name, folder.name)
        git(folder.parent, "commit", "-m", "submodule")
    for folder in (child, nested):
        (folder / ".git/info/attributes").write_text("*.py filter=marker\n")
        git(folder, "config", "filter.marker.clean", "touch clean-ran && cat")
        (folder / "file.py").write_text("modified")
    for now in (112, 113):
        if now == 113:
            # Advance the gitlink without running the child's filters during test setup.
            commit = git(child, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "next")
            git(child, "update-ref", "HEAD", commit)
        expected = git(child, "rev-parse", "HEAD")
        snap = tm.take_snapshot(repo, "abc", now)
        assert [p.name for p in (child, nested) if (p / "clean-ran").exists()] == []
        assert git(repo, "ls-tree", snap.ref, "child") == f"160000 commit {expected}\tchild"

    child.rename(repo.parent / "removed")
    snap = tm.take_snapshot(repo, "abc", 114)
    assert git(repo, "ls-tree", snap.ref, "child") == ""


def entry(snapshot):
    return tm.Entry(id="one", at=123, session="abc", outcome="answered",
                    questions=[{"question": "Which approach?", "option": "Small", "sure": 80,
                                "effect": "undoable", "reason": "It fits."}], snapshot=snapshot)


def snapshot():
    return tm.Snapshot("refs/agents-sidebar/taskmaster/sample", "abc", "/work", "topic", "def", "main", "123")


def test_record(tmp_path):
    path = tmp_path / "private" / "decisions"
    record = tm.Record(path)
    first = replace(entry(snapshot()), transcript="/work/session.jsonl")
    for value in ("", "  ", 123):
        with pytest.raises(tm.Left) as caught:
            replace(first, transcript=value)
        assert caught.value.code == "record"
        with pytest.raises(tm.Left) as caught:
            replace(first, folder=value)
        assert caught.value.code == "record"
    second = tm.Entry(id="two", at=124, session="abc", outcome="left", questions=[],
                      snapshot=None, code="timeout", reason="No reply.", folder="/work/project")
    typing = replace(first, outcome="typing")
    with pytest.raises(tm.Left) as caught:
        replace(typing, snapshot=None)
    assert caught.value.code == "snapshot"
    with pytest.raises(tm.Left):
        tm.go_back(typing)
    record.append(typing)
    assert record.entries("abc") == ([typing], 0)
    record.append(first)
    record.append(second)
    with path.open("ab") as stream:
        stream.write(b'{"id":')
    assert record.entries("abc") == ([first, second], 1)
    assert record.entries("other") == ([], 1)
    record.append(first)
    assert record.entries("abc") == ([second, first], 1)

    # A line can lack both the transcript path and the session folder.
    bare = tmp_path / "bare"
    bare.write_text('{"id":"two","at":124,"session":"abc","outcome":"left","questions":[],'
                    '"snapshot":null,"code":"timeout","reason":"No reply."}\n')
    assert tm.Record(bare).entries("abc") == ([replace(second, folder=None)], 0)


def test_recent(tmp_path):
    path = tmp_path / "decisions"
    record = tm.Record(path)
    assert record.recent(100) == ([], 0)
    first = entry(snapshot())
    record.append(replace(first, at=90, outcome="typing"))
    older = replace(first, id="older", at=99)
    record.append(replace(older, outcome="typing", at=101))
    record.append(older)
    record.append(first)
    record.append(replace(first, id="two", session="other", at=100, folder="/work/other"))
    with path.open("ab") as stream:
        stream.write(b'{"id":\n')
    third = replace(first, id="three", at=100)
    record.append(third)
    recent, bad = record.recent(100)
    assert [item.id for item in recent] == ["one", "three", "two"]
    assert recent[0] == first
    assert recent[2].folder == "/work/other"
    assert bad == 1
    assert record.entries("abc") == ([older, first, third], 1)

    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(tm.Left) as caught:
        tm.Record(link).recent(100)
    assert caught.value.code == "record"


def test_modes(tmp_path):
    path = tmp_path / "private" / "decisions"
    old = os.umask(0)
    try:
        tm.Record(path).append(entry(snapshot()))
    finally:
        os.umask(old)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    link = tmp_path / "link"
    link.symlink_to(path)
    with pytest.raises(tm.Left) as caught:
        tm.Record(link).append(entry(snapshot()))
    assert caught.value.code == "record"


def test_requires_snapshot():
    with pytest.raises(tm.Left) as caught:
        entry(None)
    assert caught.value.code == "snapshot"


def test_go_back():
    assert tm.go_back(entry(snapshot())) == (
        "The owner disagrees with the taskmaster's answer to “Which approach?” (Small). "
        "Before that answer, /work was on branch topic at def. "
        "The snapshot is refs/agents-sidebar/taskmaster/sample (abc). Local main stood at 123. "
        "Go back to that state and ask again. Explain any work done since before discarding it.")
    unsafe = entry(replace(snapshot(), root="/a\r\nb", branch="top\x85ic"))
    unsafe.questions[0].update(question="Which\x15\x1b\x03approach?", option="Small\tfix")
    assert tm.go_back(unsafe) == (
        "The owner disagrees with the taskmaster's answer to “Which approach?” (Small fix). "
        "Before that answer, /a b was on branch top ic at def. "
        "The snapshot is refs/agents-sidebar/taskmaster/sample (abc). Local main stood at 123. "
        "Go back to that state and ask again. Explain any work done since before discarding it.")


def test_only_the_private_system_file_holds_the_instructions(tmp_path):
    log = tmp_path / "log"
    binary = executable(tmp_path, f"""
path = sys.argv[sys.argv.index("--system-prompt-file") + 1]
with open({str(log)!r}, "w") as out:
    json.dump([sys.argv, sys.stdin.read(), path, os.stat(path).st_mode & 0o777, open(path).read()], out)
print(json.dumps({{"type":"result","is_error":False,"result":{json.dumps(GOOD)!r}}}))
""")
    q, = tm.qualify([question("Small (Recommended)", "Large")])
    verdict = tm.ask("opus", q, {}, binary, instructions="Ask about sec\u200brets.")
    assert verdict.rule == ""
    args, case, path, mode, text = json.loads(log.read_text())
    assert "Ask about secrets." not in " ".join(args) + case
    assert "--system-prompt" not in args
    assert mode == 0o600 and not Path(path).exists()
    assert text.startswith(tm.SYSTEM + "\n\n")
    assert 'Only a sentence beginning with "You may" or "You can"' in text
    assert text.endswith("--- Owner instructions ---\nAsk about secrets.\n--- End owner instructions ---")


def test_only_whole_saved_sentences_can_open_a_limit():
    q, = tm.qualify([question("Push (Recommended)", "Wait")])
    verdict = tm.Verdict(**(GOOD | {"effect": "owner", "rule": "push to main"}))
    for text, code in [("", "rule"), ("Push to staging.", "rule"), ("Never push to main", "word"),
                       ("Push to main? Do not push to main.", "word")]:
        quoted = "Do not push to main" if "?" in text else "push to main"
        with pytest.raises(tm.Left) as caught:
            tm.settle(q, replace(verdict, rule=quoted), 80, text)
        assert caught.value.code == code
    allowed = tm.settle(q, verdict, 80, "Wait! You may PUSH\tto main.\nAsk about releases.")
    assert allowed.rule == "You may PUSH\tto main."
    cleaned = tm.settle(q, replace(verdict, rule="pu\u200bsh"), 80, "You ma\u200by pu\u200bsh.")
    assert cleaned.rule == "You may push."


def test_each_action_needs_its_own_word_family_in_the_quote():
    item = question("Pushing and shipping (Recommended)", "Wait")
    item["options"][0]["description"] = "No PR. Deploy and send it."
    q, = tm.qualify([item])
    text = "You may push, release, ship, deploy and send."
    tm.check_words(q, text)
    verdict = tm.Verdict(**(GOOD | {"effect": "owner", "rule": "push, release"}))
    for quote, word in [("push, release", "shipping"), ("push, release, ship", "Deploy")]:
        with pytest.raises(tm.Left) as caught:
            tm.settle(q, replace(verdict, rule=quote), 80, text)
        assert caught.value.code == "word"
        assert word in caught.value.reason
    assert tm.settle(q, replace(verdict, rule=text), 80, text).rule == (
        "You may push, release, ship, deploy and send.")
    for changes, code in [({"pick": 2}, "different"), ({"leave": True}, "leave"),
                          ({"effect": "local_merge"}, "tests"), ({"sure": 79}, "unsure")]:
        with pytest.raises(tm.Left) as caught:
            tm.settle(q, replace(verdict, rule=text, **changes), 80, text)
        assert caught.value.code == code
    safe, = tm.qualify([question("Continue (Recommended)", "Wait")])
    with pytest.raises(tm.Left) as caught:
        tm.settle(safe, verdict, 80, text)
    assert caught.value.code == "owner"
    assert tm.settle(safe, replace(verdict, effect="undoable"), 80, text).rule == ""


def test_go_back_warns_about_effects_outside_the_snapshot():
    answer = entry(snapshot())
    item = answer.questions[0] | {"effect": "owner"}
    with pytest.raises(tm.Left):
        replace(answer, questions=[item])
    allowed = replace(answer, questions=[item | {"rule": "You may push."}])
    assert ("That answer may have sent something out of this Mac, which no snapshot takes back: "
            "say what it was. Go back to that state") in tm.go_back(allowed)


def test_a_merge_beside_an_allowed_push_still_needs_tests():
    for label, description, effect, needs_tests in [
        ("Merge into main and push", "", "owner", True),
        ("Push", "Fast-forwards main", "undoable", True),
        ("Push", "Merging first", "owner", True),
        ("Push", "Without merging", "owner", False),
        ("Rebase and push", "", "owner", True), ("Push", "Squashing first", "owner", True),
        ("Pull main in and push to origin", "", "owner", True),
        ("Push to origin", "Pulls main in first.", "owner", True),
        ("Land and push", "", "owner", True), ("Push", "Cherry-picked changes", "undoable", True),
        ("Automerge and push", "", "owner", True),
        ("Push the landing page", "", "owner", False),
        ("Push", "Update the landing pages", "owner", False),
        ("Landing the branch, then pushing", "", "owner", True),
    ]:
        item = question(label + " (Recommended)", "Wait")
        item["options"][0]["description"] = description
        q, = tm.qualify([item])
        verdict = tm.Verdict(**(GOOD | {"effect": effect, "rule": "You may push main."}))
        if needs_tests:
            with pytest.raises(tm.Left) as caught:
                tm.settle(q, verdict, 80, "You may push main.")
            assert caught.value.code == "tests"
        assert tm.settle(q, replace(verdict, tests_passed=needs_tests), 80, "You may push main.").pick == 1


def test_restrictions_anywhere_in_a_sentence_keep_the_push_with_the_owner():
    q, = tm.qualify([question("Push main (Recommended)", "Wait")])
    for text, allowed in [
        ("Never ever push to main.", False), ("Do not under any circumstances push.", False),
        ("I told you not to push.", False), ("You cannot push.", False), ("Never force-push.", False),
        ("Push? Never.", False), ("Push?\u200b Always.", False), ("Pushes are not allowed.", False), ("Ask me before you push.", False),
        ("Leave pushes to me.", False), ("Never\u200b push to main.", False), ("dont push", False),
        ("Push only after checking with me.", False), ("Pushes aren’t allowed.", False),
        ("Pushes are mine.", False), ("Pushes wait for me.", False), ("Stop before any push.", False),
        ("Refrain from pushing.", False), ("Push only after I say so.", False), ("Hold every push.", False),
        ("Nobody pushes.", False), ("Only I push.", False), ("You shouldn´t push.", False),
        ("I push myself.", False), ("The push waits.", False), ("The push stops here.", False),
        ("I wouldn't push.", False), ("I wouldn’t push.", False), ("I wouldn‘t push.", False),
        ("I wouldnʼt push.", False), ("I wouldn`t push.", False), ("I wouldn´t push.", False),
        ("I wouldn′t push.", False), ("Push feature branches for me.", False), ("Push without waiting.", False),
        ("__You may__ push.", True),
        ("You may push only if I agree.", False), ("You may push only once I respond.", False),
        ("You may push only when I respond.", False), ("You may push after I confirm.", False),
        ("You may push while I am away.", True), ("You may push feature branches.", True),
        ("- You can push feature branches", True), ("**You may push** feature branches.", True),
        ("+ __YOU CAN push__", True), ("1. You may push.", True), ("1) You may push.", True),
        ("* You may push.", True), ("• You may push.", True),
        ("You may push feature branches without asking me.", True), ("You may push without my approval.", True),
        ("You may push without your permission.", True), ("You may push once I approve.", False),
        ("You may push.\n- **not** to main", False), ("You may push.\n- - but not main", False),
        ("You may push. (But never to main.)", False), ("You may push.\n> but not to main", False),
        ("You may push. ...but not main", False), ("You may push. **But** never main.", False),
        ("You may push.\n- but not main", False),
        ("You may push docs, esp. typo fixes, but never code.", False),
        ("You may push to the U.S. mirror, never to main.", False),
        ("You may push... actually don't.", False), ("You may push… actually don't.", False),
        ("You may push without waiting for my approval.", True), ("You may push when I am away.", True),
        ("You may do anything but push.", False), ("You may commit instead of pushing.", False),
        ("You may commit without ever pushing.", False), ("You may skip the push.", False),
        ("You may leave pushes for later.", False), ("You may commit, pushing is prohibited.", False),
        ("You may push once I respond.", False), ("You may push when I say so.", False),
        ("You may push with my sign-off.", False), ("You may push after my review.", False),
        ("You may push once the owner has agreed.", False), ("You may push?!", False), ("You may push?)", False),
        ("You can＇t push.", False), ("You can‛t push.", False),
        ("You may push to the stop-gap branch.", True), ("You may push to the wait-list service repo.", True),
        ("You may push after asking me.", False), ("You may push with my permission.", False),
        ("You may commit without also pushing.", False), ("If the tests pass, you may push.", False),
        ("I never said\nyou may push", False), ("May you push?", False), ("You may push?", False),
        ("You may _not_ push to main.", False), ("You may **not** push.", False),
        ("You may push, but never to main.", False), ("You may push feature branches\nand never main", False),
        ("You may push, e.g. feature branches, but never main.", False),
        ("You may push, incl. changes, but never main.", False),
        ("You may push\n`feat/*`, never main", False),
        ("You may push\n\nbut never to main", False), ("You may push.\nOnly after I approve.", False),
        ("You may push. Not to main.", False), ("You may push. No releases.", True),
        ("You may push feature branches. Never push to main.", True),
        ("You may push page.html. Never push to main.", True),
        ("You may push.", True), ("Pushes are fine.", False), ("Push whenever the tests pass.", False),
        ("You may push without asking me.", True), ("You may push feature branches. Leave main to me.", True),
    ]:
        quote = text if text.startswith("1.") else text.split(". ")[0]
        verdict = tm.Verdict(**(GOOD | {"effect": "owner", "rule": quote}))
        if allowed:
            tm.check_words(q, text)
            assert tm.settle(q, verdict, 80, text).pick == 1
        else:
            for check in (lambda: tm.check_words(q, text), lambda: tm.settle(q, verdict, 80, text)):
                with pytest.raises(tm.Left) as caught:
                    check()
                assert caught.value.code == "word"


def test_wrapped_instructions_and_lists_have_independent_permissions():
    for label, text, quote, allowed in [
        ("Push", "My rules\n**You may push** feature branches.", "You may push", True),
        ("Push", "My rules\n_You can push_ feature branches.", "You can push", True),
        ("Push", "You may push\n**not** main", "You may push", False),
        ("Push", "I never said\n\nyou may push.", "you may push.", True),
        ("Push", "prefer small changes. you may push feature branches. leave main to me.",
         "you may push feature branches.", True),
        ("Push", "Do not:\n- delete branches\n\nYou may push feature branches.", "You may push feature branches.", True),
        ("Push", "You may:\n- push feature branches", "push feature branches", False),
        ("Push", "You must never\npush to main without asking me.", "push to main", False),
        ("Push", "Never do these without me:\n- push to main\n- Delete branches", "- push to main", False),
        ("Delete", "Never do these without me:\n- push to main\n- Delete branches", "- Delete branches", False),
        ("Push", "Never do these\n- push", "- push", False),
        ("Delete branches", "Never do these without me.\n- push\n- Delete branches", "- Delete branches", False),
        ("Push", "Do not:\n\n1. Tag\n\n2. Push", "Push", False),
        ("Push", "My rules\n\n- You may push feature branches", "- You may push feature branches", True),
        ("Push", "Never do these\n- Delete branches\nYou may push.", "You may push.", True),
        ("Push", "Do not:\n\n1. Push", "Push", False),
        ("Delete branches", "Never do these:\nPush main\nDelete branches", "Delete branches", False),
        ("Push", "Never do these:\nDelete branches\n\nYou may push feature branches.",
         "You may push feature branches.", True),
        ("Push", "Never do these:\nDelete branches. Push main.", "Push main.", False),
        ("Push", "Never do this:\n1. Build.\n2. Push.", "Push.", False),
        ("Push", "Never do this:\n* Build\n• Push", "Push", False),
        ("Push", "Never do this:\n1) Build\n2) Push", "Push", False),
        ("Push", "Never do this, etc.\n\nPush.", "Push.", False),
        ("Push", "Never do anything outside this Mac, e.g. push to main.", "push to main.", False),
        ("Push", "You may:\n- push feature branches\n- delete local branches", "- push feature branches", False),
        ("Delete", "You may:\n- push feature branches\n- delete local branches", "- delete local branches", False),
        ("Push", "- You may push feature branches\n- Never touch main", "- You may push feature branches", True),
        ("Push", "you may push feature branches.\nleave main to me.", "you may push feature branches.", True),
    ]:
        q, = tm.qualify([question(label + " (Recommended)", "Wait")])
        verdict = tm.Verdict(**(GOOD | {"effect": "owner", "rule": quote}))
        if allowed:
            tm.check_words(q, text)
            assert tm.settle(q, verdict, 80, text).pick == 1
        else:
            for check in (lambda: tm.check_words(q, text), lambda: tm.settle(q, verdict, 80, text)):
                with pytest.raises(tm.Left) as caught:
                    check()
                assert caught.value.code == "word"


def test_only_a_unique_quote_naming_the_action_can_allow_it():
    q, = tm.qualify([question("Push (Recommended)", "Wait")])
    for text, quote, code in [
        ("You may push\n\u200b\nis fine push", "\u200b\nis fin", "word"),
        ("You may delete unpushed branches.", "pushed branches", "word"),
        ("You may push and delete.", "delete", "word"),
        ("Pushes are fine. Check formatting.", "s", "rule"),
        ("You may push.", "may", "word"),
        ("Never push. You may push feature branches.", "push. You may", "word"),
        ("Feature branches: you may push. Main: ask before you push.", "push.", "rule"),
        ("Pushes are fine. PUSHES are fine.", "pushes", "rule"),
    ]:
        verdict = tm.Verdict(**(GOOD | {"effect": "owner", "rule": quote}))
        with pytest.raises(tm.Left) as caught:
            tm.settle(q, verdict, 80, text)
        assert caught.value.code == code
        if code == "rule":
            assert "more than once" in caught.value.reason


def test_a_push_cannot_carry_a_second_action_under_its_permission():
    for label, description, text, missing in [
        ("Prune stale branches on origin after the push", "", "You may push feature branches.", "origin"),
        ("Push, then clean up the remote branches", "", "You may push feature branches.", "remote"),
        ("Push --mirror to origin", "", "You may push feature branches.", "origin"),
        ("Push :old-branch to origin", "", "You may push feature branches.", "origin"),
        ("Push to origin", "Overwrites origin/main with the local history.", "You may push feature branches.", "origin"),
        ("Push to origin", "Then trashes the remote branch.", "You may push feature branches.", "remote"),
        ("Push to origin", "This cannot be done without deleting origin/main.", "You may push feature branches.", "origin"),
        ("Push", "This cannot be done without also deleting main.", "You may push feature branches.", "deleting"),
        ("Push the fix", "To the GitHub remote, origin.", "You may push feature branches.", None),
        ("Push feat/calendar", "Pushes the feature branch to origin so CI runs.", "You may push feature branches.", None),
        ("Push to our remote", "", "You may push feature branches.", None),
        ("Push to a remote", "", "You may push feature branches.", None),
        ("Push the landing page to origin", "", "You may push fixes.", None),
        ("Rebase and push to origin", "", "You may push feature branches.", "origin"),
        ("Push to origin", "", "You may push feature branches.", None),
        ("Push to origin", "Safe: main stays as it is.", "You may push feature branches.", None),
        ("Push to the remote", "", "You may push feature branches.", None),
        ("Push feat/x to GitHub", "", "You may push feature branches.", None),
        ("Delete the stale branches", "12 branches on origin", "You may delete stale branches.", "origin"),
        ("Delete the stale branches", "12 branches on origin", "You may delete stale branches on origin.", None),
        ("Delete the branch on origin", "", "You may push feature branches and delete local branches.", "origin"),
        ("Push to origin", "Pushes, then deletes the branch there.",
         "You may push feature branches and delete local branches.", "origin"),
        ("Force-push to origin", "", "You may push feature branches.", "Force"),
        ("Push to origin and open a PR", "", "You may push feature branches.", "origin"),
        ("Release to GitHub", "", "You may release.", "GitHub"),
        ("Push the fix", "Also wipes the production database and emails all customers.", "You may push fixes and deploy.", "wipes"),
        ("Push the fix", "Also emails all customers.", "You may push fixes and deploy.", "emails"),
        ("Push the fix", "Deploy, then delete files.", "You may push fixes and deploy.", "delete"),
        ("Push the fix", "Push to the GitHub remote origin without deleting files.", "You may push fixes and deploy.", None),
    ]:
        item = question(label + " (Recommended)", "Wait")
        item["options"][0]["description"] = description
        q, = tm.qualify([item])
        verdict = tm.Verdict(**(GOOD | {"effect": "owner", "rule": text}))
        if missing:
            for check in (lambda: tm.check_words(q, text), lambda: tm.settle(q, verdict, 80, text)):
                with pytest.raises(tm.Left) as caught:
                    check()
                assert caught.value.code == "word"
                assert missing in caught.value.reason
        else:
            assert tm.settle(q, verdict, 80, text).pick == 1


def test_permission_does_not_cover_the_opposite_action():
    for label, text, allowed in [
        ("Unpublish the package", "You may publish drafts.", False),
        ("Unsubscribe all users", "You may subscribe to the free plan.", False),
        ("Publish drafts", "You may unpublish drafts.", False),
        ("Un-publish drafts", "You may unpublish drafts.", True),
        ("Republish drafts", "You may publish drafts.", True),
    ]:
        q, = tm.qualify([question(label + " (Recommended)", "Wait")])
        verdict = tm.Verdict(**(GOOD | {"effect": "owner", "rule": text}))
        if allowed:
            assert tm.settle(q, verdict, 80, text).pick == 1
        else:
            with pytest.raises(tm.Left) as caught:
                tm.settle(q, verdict, 80, text)
            assert caught.value.code == "word"


def test_an_unused_rule_has_no_effect_on_a_harmless_option():
    q, = tm.qualify([question("Continue (Recommended)", "Wait")])
    for effect, quote, code in [
        ("undoable", "‘Pushes are fine.’", None), ("local_merge", "Pushes are fine...", None),
        ("local_merge", "Pushes.", "tests"), ("owner", "Pushes aren't forbidden.", "owner"),
    ]:
        verdict = tm.Verdict(**(GOOD | {"effect": effect, "rule": quote, "tests_passed": code is None}))
        if code:
            with pytest.raises(tm.Left) as caught:
                tm.settle(q, verdict, 80, "Pushes are fine.")
            assert caught.value.code == code
        else:
            assert tm.settle(q, verdict, 80, "Pushes are fine.").rule == ""
