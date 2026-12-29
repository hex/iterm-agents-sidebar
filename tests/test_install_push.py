# ABOUTME: Exercises the push sender's lifetime across install and uninstall in a spare HOME.
# ABOUTME: A failed build leaves a working sender in place until the gateway stops.
from test_uninstall import run


def test_uninstall_removes_the_sender_an_unsuccessful_build_kept(tmp_path):
    home = tmp_path / "home"
    share = home / ".local/share/agents-sidebar"
    share.mkdir(parents=True)
    sender = share / "agents-push"
    stamp = share / "agents-push.sha256"
    sender.write_text("installed sender")
    sender.chmod(0o755)
    stamp.write_text("installed digest")
    result = run("install.sh", home, "--no-statusline", "--no-codex", "--no-omp")
    assert result.returncode == 0, result.stderr
    assert "  ! agents-push did not compile; keeping what is installed\n" in result.stderr
    assert (sender.read_text(), stamp.read_text()) == ("installed sender", "installed digest")
    result = run("uninstall.sh", home)
    assert (result.returncode, result.stderr) == (0, "")
    assert not sender.exists()
    assert not stamp.exists()
