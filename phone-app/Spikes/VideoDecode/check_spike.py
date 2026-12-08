# ABOUTME: Checks the spike's run scripts refuse what would spoil the iPhone run, and the app's size-change verdict.
# ABOUTME: Usage: python -m pytest -p no:cacheprovider check_spike.py; each script runs as a copy beside stub tools.
"""Each script runs as a copy in a scratch folder, with stubs for every tool it would hand work to (rm, swift,
xcodegen, xcodebuild, xcrun, make-streams.sh) first on PATH. A stub records its arguments and refuses, so a guard
that fails lets the script reach a stub instead of deleting, building or installing anything.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SPIKE = Path(__file__).resolve().parent
NINE = [f"{size}-{workload}" for size in ("pane", "pane-phone", "window") for workload in ("idle", "stream", "flood")]
TALL = ["pane-tall-idle", "pane-tall-stream", "pane-tall-flood"]
THIRTEEN = NINE + TALL + ["pane-switch-stream"]
STUB = """#!/bin/bash
echo "$(basename "$0") $*" >> "$CALLS"
if [ "$(basename "$0")" = swift ]; then
  case " $* " in *" --show-bin-path "*) echo "$STUB_BIN";; esac
  exit 0
fi
exit 1
"""


def scratch_spike(tmp_path, script):
    spike = tmp_path / "spike"
    (spike / "results").mkdir(parents=True)
    shutil.copy(SPIKE / script, spike / script)
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name in ("rm", "swift", "xcodegen", "xcodebuild", "xcrun", "ffmpeg"):
        (stubs / name).write_text(STUB)
        (stubs / name).chmod(0o755)
    (spike / "make-streams.sh").write_text(STUB)
    (spike / "make-streams.sh").chmod(0o755)
    return spike, stubs


def run(tmp_path, spike, stubs, script, *args, env=None):
    calls = tmp_path / "calls.log"
    calls.touch()
    environment = {"PATH": f"{stubs}:/usr/bin:/bin", "CALLS": str(calls), "STUB_BIN": str(tmp_path / "bin"),
                   "HOME": str(tmp_path)}
    environment.update(env or {})
    done = subprocess.run(["/bin/bash", str(spike / script), *args], cwd=spike, env=environment,
                          capture_output=True, text=True)
    return done, calls.read_text().splitlines()


def write_streams(spike, names, files=(), text=None):
    """Writes streams.json listing names, or holding text, and an empty .h264 or .json for each of files
    (\"pane-idle.h264\")."""
    folder = spike / "App" / "Streams"
    folder.mkdir(parents=True)
    (folder / "streams.json").write_text(json.dumps(names) if text is None else text)
    for name in files:
        (folder / name).write_bytes(b"")


def stream_files(names):
    return [f"{name}.{kind}" for name in names for kind in ("h264", "json")]


# run-on-device.sh: the iPhone run is the plan over the thirteen streams make-device-streams.sh makes, so it refuses
# streams.json listing any other set, and a listed stream whose files are missing, rather than run part of the plan.

DEVICE_REFUSAL = ("run-on-device.sh: App/Streams/streams.json must list the thirteen streams make-device-streams.sh "
                  "makes, and no others; make them with make-device-streams.sh\n")


@pytest.mark.parametrize("names", [None, NINE, NINE + TALL, NINE + ["pane-switch-stream"], TALL + ["pane-switch-stream"],
                                   THIRTEEN + ["pane-idle"], THIRTEEN + ["pane-wide-idle"]],
                         ids=["no streams", "the nine", "no size change", "no tall pane", "only the four",
                              "one listed twice", "one more"])
def test_run_on_device_refuses_streams_other_than_the_thirteen(tmp_path, names):
    spike, stubs = scratch_spike(tmp_path, "run-on-device.sh")
    if names is not None:
        write_streams(spike, names, stream_files(set(names)))
    done, calls = run(tmp_path, spike, stubs, "run-on-device.sh", "some-udid")
    assert (done.returncode, done.stderr, calls) == (2, DEVICE_REFUSAL, [])


# The app decodes streams.json as one JSON array of strings, so anything else in it stops the app after the install.
@pytest.mark.parametrize("text", [json.dumps(THIRTEEN + [None]), json.dumps(THIRTEEN + [5]),
                                  json.dumps(THIRTEEN[:-1] + [{THIRTEEN[-1]: 1}]), json.dumps(THIRTEEN) + " {}",
                                  json.dumps(["pane-idle\npane-stream"] + THIRTEEN[2:])],
                         ids=["a null", "a number", "an object keyed by one", "a second document", "two in one string"])
def test_run_on_device_refuses_streams_json_the_app_cannot_read(tmp_path, text):
    spike, stubs = scratch_spike(tmp_path, "run-on-device.sh")
    write_streams(spike, None, stream_files(THIRTEEN), text=text)
    done, calls = run(tmp_path, spike, stubs, "run-on-device.sh", "some-udid")
    assert (done.returncode, done.stderr, calls) == (2, DEVICE_REFUSAL, [])


@pytest.mark.parametrize("files, missing", [([], "pane-idle.h264"),
                                            (stream_files(THIRTEEN)[:-1], "pane-switch-stream.json")],
                         ids=["the index alone", "one file missing"])
def test_run_on_device_refuses_a_listed_stream_without_its_files(tmp_path, files, missing):
    spike, stubs = scratch_spike(tmp_path, "run-on-device.sh")
    write_streams(spike, THIRTEEN, files)
    done, calls = run(tmp_path, spike, stubs, "run-on-device.sh", "some-udid")
    refusal = f"run-on-device.sh: App/Streams/{missing} is missing; make the streams with make-device-streams.sh\n"
    assert (done.returncode, done.stderr, calls) == (2, refusal, [])


# STREAMS runs part of the plan on purpose, so it may name only streams the thirteen hold.
@pytest.mark.parametrize("streams, refused", [("pane-wide-idle", "pane-wide-idle"),
                                              ("pane-switch-stream,elsewhere", "elsewhere")],
                         ids=["a stream not made", "one of two not made"])
def test_run_on_device_refuses_streams_naming_one_not_among_the_thirteen(tmp_path, streams, refused):
    spike, stubs = scratch_spike(tmp_path, "run-on-device.sh")
    write_streams(spike, THIRTEEN, stream_files(THIRTEEN))
    done, calls = run(tmp_path, spike, stubs, "run-on-device.sh", "some-udid", env={"STREAMS": streams})
    refusal = (f"run-on-device.sh: STREAMS names '{refused}', not one of the thirteen streams make-device-streams.sh "
               "makes\n")
    assert (done.returncode, done.stderr, calls) == (2, refusal, [])


# The app splits -streams at each comma and reads every character between; the script splits at commas and blanks and
# expands any pattern, so it takes only names of lowercase letters, digits and dashes joined by single commas, which
# both read as the same list.
@pytest.mark.parametrize("streams", ["pane-idle, pane-stream", ",", "pane-idle,,pane-stream", "pane-*"],
                         ids=["a space after the comma", "no name", "an empty name", "a pattern"])
def test_run_on_device_refuses_streams_the_app_would_read_otherwise(tmp_path, streams):
    spike, stubs = scratch_spike(tmp_path, "run-on-device.sh")
    write_streams(spike, THIRTEEN, stream_files(THIRTEEN))
    done, calls = run(tmp_path, spike, stubs, "run-on-device.sh", "some-udid", env={"STREAMS": streams})
    refusal = (f"run-on-device.sh: STREAMS must be stream names of lowercase letters, digits and dashes joined by "
               f"single commas, not '{streams}'\n")
    assert (done.returncode, done.stderr, calls) == (2, refusal, [])


def test_run_on_device_goes_on_to_build_with_streams_naming_one_of_the_thirteen(tmp_path):
    spike, stubs = scratch_spike(tmp_path, "run-on-device.sh")
    write_streams(spike, THIRTEEN, stream_files(THIRTEEN))
    done, calls = run(tmp_path, spike, stubs, "run-on-device.sh", "some-udid", env={"STREAMS": "pane-switch-stream"})
    assert (done.returncode, calls) == (1, [f"xcodegen generate --spec {spike}/project.yml --project {spike} --quiet"])


def test_run_on_device_goes_on_to_build_with_the_thirteen_streams(tmp_path):
    spike, stubs = scratch_spike(tmp_path, "run-on-device.sh")
    write_streams(spike, THIRTEEN, stream_files(THIRTEEN))
    done, calls = run(tmp_path, spike, stubs, "run-on-device.sh", "some-udid")
    assert (done.returncode, calls) == (1, [f"xcodegen generate --spec {spike}/project.yml --project {spike} --quiet"])


# measure-encoder.sh deletes nothing: it takes a name and writes only into the folder of that name it makes, new, inside
# the spike's results folder, so it refuses any name already there, leaving that untouched, and a name of anything but
# letters, digits, dots, dashes and underscores, or . or .., which would name results itself, the spike, a folder
# outside, or, with a %, a pattern ffmpeg fills in with a number.

def measure_refusal(spike, name):
    return (f"measure-encoder.sh: the output folder must be a new name for a folder in {spike}/results, of letters, "
            f"digits, dots, dashes and underscores, not '{name}'\n")


@pytest.mark.parametrize("name", ["", ".", "..", "/", "results/run", "run/b", "../elsewhere", "run/..", "OUTSIDE",
                                  "run%d", "run 1", "run*"])
def test_measure_encoder_refuses_a_name_of_other_characters(tmp_path, name):
    spike, stubs = scratch_spike(tmp_path, "measure-encoder.sh")
    name = str(tmp_path / "outside") if name == "OUTSIDE" else name
    done, calls = run(tmp_path, spike, stubs, "measure-encoder.sh", name)
    assert (done.returncode, done.stderr, calls, sorted(p.name for p in (spike / "results").iterdir())) == \
        (2, measure_refusal(spike, name), [], [])


# A folder of results, a committed file and a link to a folder outside, each with something in it that must stay.
@pytest.mark.parametrize("name", ["encoder-run", "device-compile-2026-12-06.log", "link"])
def test_measure_encoder_refuses_a_name_already_in_results_and_leaves_it(tmp_path, name):
    spike, stubs = scratch_spike(tmp_path, "measure-encoder.sh")
    results = spike / "results"
    (results / "encoder-run").mkdir()
    (results / "encoder-run" / "streams.json").write_text("a committed manifest\n")
    (results / "device-compile-2026-12-06.log").write_text("a committed result\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "kept.txt").write_text("kept\n")
    (results / "link").symlink_to(outside)
    done, calls = run(tmp_path, spike, stubs, "measure-encoder.sh", name)
    exists = f"mkdir: {spike}/results/{name}: File exists\n"
    kept = ((results / "encoder-run" / "streams.json").read_text(), (results / "device-compile-2026-12-06.log").read_text(),
            (outside / "kept.txt").read_text(), sorted(p.name for p in results.iterdir()))
    assert (done.returncode, done.stderr, calls, kept) == \
        (2, exists + measure_refusal(spike, name), [],
         ("a committed manifest\n", "a committed result\n", "kept\n", ["device-compile-2026-12-06.log", "encoder-run", "link"]))


def test_measure_encoder_makes_a_new_folder_inside_results(tmp_path):
    spike, stubs = scratch_spike(tmp_path, "measure-encoder.sh")
    done, calls = run(tmp_path, spike, stubs, "measure-encoder.sh", "run-a")
    build = f"swift build -c release --package-path {spike}/Generator --scratch-path {spike}/Generator/.build"
    assert (calls, sorted(p.name for p in (spike / "results" / "run-a").iterdir())) == \
        ([build, build + " --show-bin-path"], ["frames"])


# make-device-streams.sh names no default Python, so the first python3 on PATH never runs the check.

@pytest.mark.parametrize("python", [None, ""], ids=["unset", "empty"])
def test_make_device_streams_refuses_without_python(tmp_path, python):
    spike, stubs = scratch_spike(tmp_path, "make-device-streams.sh")
    done, calls = run(tmp_path, spike, stubs, "make-device-streams.sh", env={} if python is None else {"PYTHON": python})
    refusal = "make-device-streams.sh: set PYTHON to the Python that runs check_size_change.py\n"
    assert (done.returncode, done.stderr, calls) == (2, refusal, [])


def test_make_device_streams_goes_on_to_build_with_python(tmp_path):
    spike, stubs = scratch_spike(tmp_path, "make-device-streams.sh")
    done, calls = run(tmp_path, spike, stubs, "make-device-streams.sh", env={"PYTHON": "/some/python"})
    assert calls[0] == f"swift build -c release --package-path {spike}/Generator --scratch-path {spike}/Generator/.build"


# The app's verdict on a stream whose size changes, compiled for the Mac from the app's own source.

def test_size_change_verdict(tmp_path):
    binary = tmp_path / "verdict"
    subprocess.run(["swiftc", "-module-cache-path", str(tmp_path / "modules"), "-o", str(binary),
                    str(SPIKE / "App" / "SizeChangeVerdict.swift"), str(SPIKE / "App" / "StreamFile.swift"),
                    str(SPIKE / "VerdictCheck" / "main.swift")], check=True)
    done = subprocess.run([str(binary)], capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "OK 19 cases\n")
