# ABOUTME: A settings save that fails changes nothing: the file keeps its bytes, the daemon's phone flag keeps its
# ABOUTME: value and the phone switch is never told, and the Mac hears 500 with the reason.
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from types import SimpleNamespace
import sidebar

#: A save in a child process whose file size limit is 64 bytes: the kernel stops the write part way with EFBIG,
#: as a full disk would, after the sheet's first 64 bytes. SIGXFSZ is ignored so the write raises instead.
CUT_SAVE = """
import errno, resource, signal, sys
sys.path.insert(0, sys.argv[1])
import sidebar
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (64, resource.RLIM_INFINITY))
try:
    sidebar.save_settings({"volume": 0.9}, sys.argv[2])
except OSError as error:
    print(errno.errorcode[error.errno])
else:
    print("saved")
"""

def test_a_failed_phone_access_save_answers_500_and_leaves_the_flag_and_the_switch_alone(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("x")
    folder = tmp_path / "read-only"
    folder.mkdir()
    folder.chmod(0o500)
    switched = []
    app = sidebar.Sidebar(token="t", page_path=page, snapshot_fn=lambda: {"groups": []},
                          action_fn=lambda *args: None, settings_path=folder / "settings.json")
    # What the route says to the gateway once a save landed, recorded where the proxy would say it.
    app.phone_proxy = SimpleNamespace(say=switched.append)
    try:
        status, content_type, body = app.route("POST", "/settings", b'{"phone_access": true}', sidebar.FROM_MAC)
    finally:
        folder.chmod(0o700)

    assert (status, content_type) == (500, "application/json")
    assert json.loads(body) == {"error": f"could not save settings to {folder / 'settings.json'}: Permission denied"}
    assert app.phone_on.value is False
    assert switched == []
    assert list(folder.iterdir()) == []


def test_a_save_cut_off_part_way_leaves_the_previous_sheet_byte_for_byte(tmp_path):
    sheet = tmp_path / "settings.json"
    previous = json.dumps({"volume": 0.2, "order": "name"}, indent=1).encode()
    sheet.write_bytes(previous)

    cut = subprocess.run([sys.executable, "-c", CUT_SAVE, str(ROOT), str(sheet)],
                         capture_output=True, text=True, timeout=30, env={"PYTHONDONTWRITEBYTECODE": "1"})

    assert (cut.returncode, cut.stdout, cut.stderr) == (0, "EFBIG\n", "")
    assert sheet.read_bytes() == previous
    assert sorted(path.name for path in tmp_path.iterdir()) == ["settings.json"]
