# ABOUTME: Checks which disk paths the local panel can reveal.
# ABOUTME: Records the command at the process boundary without launching it.
import json

import pytest

import sidebar


@pytest.mark.parametrize("name", ["unlisted", "plain", ".git"])
def test_show_path_accepts_only_the_named_cards_displayed_paths(tmp_path, monkeypatch, name):
    opened = []
    monkeypatch.setattr(sidebar.subprocess, "run", lambda argv, **kwargs: opened.append(argv))
    monkeypatch.setattr(sidebar, "STATUS_DIR", tmp_path)
    path = tmp_path / name
    path.mkdir()
    bridge = sidebar.Bridge(None, None)
    shown = [] if name == "unlisted" else [{"path": str(path)}]
    bridge.latest = {"groups": [{"rows": [{"session_id": "s", "usage": {"disk": {"paths": shown}}}]}]}
    panel = sidebar.Sidebar("token", tmp_path / "page", bridge.frame, None, show_path_fn=bridge.show_path)
    status, _, body = panel.handle("POST", "/show-path?token=token",
                                   json.dumps({"session_id": "s", "path": str(path)}).encode())
    if name == "unlisted":
        assert (status, json.loads(body), opened) == (409, {"error": "path not in the last reading"}, [])
    else:
        command = ["/usr/bin/open", "-a", "Finder"] if name == ".git" else ["/usr/bin/open", "-R"]
        assert (status, json.loads(body), opened) == (200, {"ok": True}, [command + [str(path)]])


def test_a_listed_path_that_has_gone_is_refused_in_words(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(sidebar.subprocess, "run", lambda argv, **kwargs: opened.append(argv))
    monkeypatch.setattr(sidebar, "STATUS_DIR", tmp_path)
    path = str(tmp_path / "stage")
    bridge = sidebar.Bridge(None, None)
    bridge.latest = {"groups": [{"rows": [{"session_id": "s", "usage": {"disk": {"paths": [{"path": path}]}}}]}]}
    with pytest.raises(ValueError, match="^no longer there$"):
        bridge.show_path("s", path, sidebar.FROM_MAC)
    assert opened == []
