# ABOUTME: Checks what install.sh, which every update runs, does to Claude Code's settings.json under an isolated HOME:
# ABOUTME: an apiKeyHelper the panel put in comes out with the status files that went with it; another tool's stays.
import json

from test_uninstall import HELPER, installed_home, run, store_accounts


def test_private_state_on_install_leaves_symlinks_alone(tmp_path):
    home = tmp_path / "home"
    claude = home / ".claude"
    claude.mkdir(parents=True)
    folders = [claude / f"agents-sidebar-{name}" for name in ("status", "tasks", "subagents")]
    for folder in folders:
        folder.mkdir()
        folder.chmod(0o755)
    settings = claude / "agents-sidebar-settings.json"
    settings.write_text("{}")
    settings.chmod(0o644)
    result = run("install.sh", home)
    assert result.returncode == 0, result.stderr
    assert [folder.stat().st_mode & 0o777 for folder in folders] == [0o700] * 3
    assert settings.stat().st_mode & 0o777 == 0o600
    target = tmp_path / "elsewhere"
    folders[-1].rename(target)
    target.chmod(0o755)
    folders[-1].symlink_to(target)
    kept = tmp_path / "settings-elsewhere.json"
    settings.rename(kept)
    kept.chmod(0o644)
    settings.symlink_to(kept)
    result = run("install.sh", home)
    assert result.returncode == 0, result.stderr
    assert target.stat().st_mode & 0o777 == 0o755
    assert kept.stat().st_mode & 0o777 == 0o644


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
