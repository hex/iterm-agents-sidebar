# ABOUTME: Checks phone_photo.check_jpeg, the walk that admits a phone's photo only in the one JPEG shape the app sends,
# ABOUTME: on the fixture files the app's PhotoSegments tests read too, each with the exact words of its refusal.
import json
from pathlib import Path

import pytest

import phone_photo

PHOTOS = Path(__file__).resolve().parent.parent / "phone-app" / "Tests" / "Fixtures" / "photos"
EXPECTED = json.loads((PHOTOS / "expected.json").read_text())


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_each_fixture_is_admitted_or_refused_in_its_own_words(name):
    assert phone_photo.check_jpeg((PHOTOS / name).read_bytes()) == EXPECTED[name]


def baseline():
    return (PHOTOS / "baseline.jpg").read_bytes()


def test_a_second_jfif_header_counts_as_metadata():
    body = baseline()
    app0 = body[2:20]
    assert phone_photo.check_jpeg(body[:20] + app0 + body[20:]) == "the photo carries metadata (APP0)"


def test_an_unknown_marker_inside_the_scan_names_its_byte():
    body = baseline()
    at = len(body) - 40
    broken = body[:at] + b"\xff\xc4" + body[at + 2:]
    assert phone_photo.check_jpeg(broken) == f"the photo's structure is broken at byte {at}"


def test_a_scan_before_any_frame_names_its_byte():
    body = baseline()
    sof = body.index(b"\xff\xc0")
    length = int.from_bytes(body[sof + 2:sof + 4], "big")
    without_frame = body[:sof] + body[sof + 2 + length:]
    assert phone_photo.check_jpeg(without_frame) == (
        f"the photo's structure is broken at byte {without_frame.index(b'\xff\xda')}")


def test_a_segment_longer_than_the_body_is_cut_short():
    body = baseline()
    assert phone_photo.check_jpeg(body[:30]) == "the photo is cut short"
