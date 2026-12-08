# ABOUTME: Tests phone-app/ci_scripts/ci_post_clone.sh, which Xcode Cloud runs after its clone, from a copy in a
# ABOUTME: scratch phone-app folder with a logging stand-in for defaults, which ignores HOME and would change this Mac's Xcode.
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "phone-app" / "ci_scripts" / "ci_post_clone.sh"
MISSING_TEAM = "ci_post_clone.sh: DEVELOPMENT_TEAM_ID is not set; add it to the workflow's environment in App Store Connect\n"
PLUGIN_DEFAULT = "write com.apple.dt.Xcode IDESkipPackagePluginFingerprintValidatation -bool YES\n"


@pytest.fixture
def phone_app(tmp_path):
    folder = tmp_path / "phone-app"
    (folder / "ci_scripts").mkdir(parents=True)
    (tmp_path / "VERSION").write_text("2026.11.10\n")
    shutil.copy2(SCRIPT, folder / "ci_scripts" / "ci_post_clone.sh")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "defaults").write_text(f'#!/bin/sh\necho "$*" >> {tmp_path / "defaults.log"}\n')
    (bin_dir / "defaults").chmod(0o755)
    return folder


def run(phone_app, **env):
    """Run as Xcode Cloud does: from ci_scripts, through the file's own shebang."""
    base = {name: value for name, value in os.environ.items() if not name.startswith("CI") and name != "DEVELOPMENT_TEAM_ID"}
    return subprocess.run(["./ci_post_clone.sh"], cwd=phone_app / "ci_scripts", capture_output=True, text=True,
                          env={**base, "PATH": f"{phone_app.parent / 'bin'}:{os.environ['PATH']}", **env})


def defaults_calls(phone_app):
    log = phone_app.parent / "defaults.log"
    return log.read_text() if log.exists() else ""


def test_the_script_is_committed_executable():
    """Xcode Cloud runs a script that is not executable with zsh, ignoring its shebang."""
    mode = subprocess.run(["git", "ls-files", "-s", str(SCRIPT)], cwd=SCRIPT.parent, capture_output=True,
                          text=True, check=True).stdout.split(" ")[0]
    assert mode == "100755"


def test_on_xcode_cloud_it_trusts_the_plugin_and_names_the_team(phone_app):
    ran = run(phone_app, CI_XCODE_CLOUD="TRUE", DEVELOPMENT_TEAM_ID="ABCDE12345")
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")
    assert (phone_app / "Local.xcconfig").read_text() == "DEVELOPMENT_TEAM = ABCDE12345\nMARKETING_VERSION = 2026.11.10\n"
    assert defaults_calls(phone_app) == PLUGIN_DEFAULT


@pytest.mark.parametrize("version, error", [
    (None, "ci_post_clone.sh: the repository has no VERSION file\n"),
    ("v2026.11.10\n", "ci_post_clone.sh: VERSION is not a sidebar version (year.month.number): v2026.11.10\n"),
    ("2026.11.10\nCODE_SIGN_STYLE = Manual\n",
     "ci_post_clone.sh: VERSION is not a sidebar version (year.month.number): 2026.11.10 CODE_SIGN_STYLE = Manual\n"),
], ids=["no VERSION", "a tag name", "a version carrying another setting"])
def test_it_refuses_a_version_that_is_not_the_sidebars(phone_app, version, error):
    version_file = phone_app.parent / "VERSION"
    if version is None:
        version_file.unlink()
    else:
        version_file.write_text(version)
    ran = run(phone_app, CI_XCODE_CLOUD="TRUE", DEVELOPMENT_TEAM_ID="ABCDE12345")
    assert (ran.returncode, ran.stderr) == (1, error)
    assert not (phone_app / "Local.xcconfig").exists()
    assert defaults_calls(phone_app) == ""


@pytest.mark.parametrize("env, error", [
    ({"DEVELOPMENT_TEAM_ID": "ABCDE12345"}, "ci_post_clone.sh: runs only on Xcode Cloud, where CI_XCODE_CLOUD is TRUE\n"),
    ({"CI_XCODE_CLOUD": "TRUE"}, MISSING_TEAM),
    ({"CI_XCODE_CLOUD": "TRUE", "DEVELOPMENT_TEAM_ID": ""}, MISSING_TEAM),
    ({"CI_XCODE_CLOUD": "TRUE", "DEVELOPMENT_TEAM_ID": "ABCDE12345\nCODE_SIGN_STYLE = Manual"},
     "ci_post_clone.sh: DEVELOPMENT_TEAM_ID is not a team id (10 capital letters and digits); its 35 characters are"
     " 24 capital letters or digits, 5 lowercase letters, 3 spaces or line ends and 3 others\n"),
    ({"CI_XCODE_CLOUD": "TRUE", "DEVELOPMENT_TEAM_ID": "abcde12345"},
     "ci_post_clone.sh: DEVELOPMENT_TEAM_ID is not a team id (10 capital letters and digits); its 10 characters are"
     " 5 capital letters or digits, 5 lowercase letters, 0 spaces or line ends and 0 others\n"),
    ({"CI_XCODE_CLOUD": "TRUE", "DEVELOPMENT_TEAM_ID": "0a1b2c3d-4e5f-6a7b-8c9d-0e1f2a3b4c5d"},
     "ci_post_clone.sh: DEVELOPMENT_TEAM_ID is not a team id (10 capital letters and digits); its 36 characters are"
     " 16 capital letters or digits, 16 lowercase letters, 0 spaces or line ends and 4 others\n"),
    ({"CI_XCODE_CLOUD": "TRUE", "CI_TEAM_ID": "ABCDE12345"}, MISSING_TEAM),
], ids=["not on Xcode Cloud", "no team", "empty team", "a team carrying another setting", "a team in lowercase",
        "Xcode Cloud's own team UUID", "only CI_TEAM_ID"])
def test_it_refuses_before_changing_anything(phone_app, env, error):
    ran = run(phone_app, **env)
    assert (ran.returncode, ran.stderr) == (1, error)
    assert not (phone_app / "Local.xcconfig").exists()
    assert defaults_calls(phone_app) == ""
