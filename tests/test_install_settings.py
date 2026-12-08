# ABOUTME: Checks what install.sh, which every update runs, does to Claude Code's settings.json under an isolated HOME:
# ABOUTME: an apiKeyHelper the panel put in comes out with the status files that went with it; another tool's stays.
import json

from test_uninstall import HELPER, installed_home, run, store_accounts


def with_helper(home, command):
    settings = home / ".claude" / "settings.json"
    settings.write_text(json.dumps(dict(json.loads(settings.read_text()), apiKeyHelper=command)))
    return settings


def test_an_install_takes_out_the_key_helper_this_checkout_ran_and_its_status_files(tmp_path):
    home = installed_home(tmp_path)
    store_accounts(home, ["acct-1", "acct-2"])
    settings = with_helper(home, f"{HELPER} acct-2")
    status = home / ".claude" / "agents-sidebar-status"
    (status / "api-fallback.json").write_text(json.dumps({"phase": "on", "command": f"{HELPER} acct-2"}))
    (status / "api-fallback-orphaned").write_text("")
    (status / "api-key-fetches").mkdir()
    (status / "api-key-fetches" / "4242").write_text("1700000000 acct-2\n")
    result = run("install.sh", home)
    assert result.returncode == 0, result.stderr
    assert json.loads(settings.read_text())["theme"] == "dark"
    assert "apiKeyHelper" not in json.loads(settings.read_text())
    assert [name for name in ("api-fallback.json", "api-fallback-orphaned", "api-key-fetches")
            if (status / name).exists()] == []
    assert "  ✓ api key     apiKeyHelper taken out of ~/.claude/settings.json\n" in result.stdout


def test_an_install_takes_out_the_command_the_record_says_was_written(tmp_path):
    """A checkout that moved left this command behind; the record says it is the panel's."""
    home = installed_home(tmp_path)
    moved = "/elsewhere/agents-sidebar/api-key-helper.sh acct-1"
    settings = with_helper(home, moved)
    (home / ".claude" / "agents-sidebar-status" / "api-fallback.json").write_text(json.dumps({"command": moved}))
    result = run("install.sh", home)
    assert result.returncode == 0, result.stderr
    assert "apiKeyHelper" not in json.loads(settings.read_text())


def test_an_install_leaves_another_tools_key_helper_and_says_nothing_of_it(tmp_path):
    home = installed_home(tmp_path)
    store_accounts(home, ["acct-1"])
    settings = with_helper(home, "/opt/acme/api-key-helper.sh acct-1")
    result = run("install.sh", home)
    assert result.returncode == 0, result.stderr
    assert json.loads(settings.read_text())["apiKeyHelper"] == "/opt/acme/api-key-helper.sh acct-1"
    assert "apiKeyHelper" not in result.stdout + result.stderr
