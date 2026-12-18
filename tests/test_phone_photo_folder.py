# ABOUTME: Checks the photo folder on real folders under the test's own home: the walk that follows no link, the
# ABOUTME: modes, the Mac-made names, a write that never overwrites, the 7-day sweep, and the text typed for a photo.
import os
import stat
import time

import pytest

import phone_photo

BODY = bytes(range(256)) * 40


def folder_path():
    return phone_photo.photo_folder()


def test_a_photo_lands_byte_for_byte_as_a_0600_file_in_folders_of_0700():
    with phone_photo.PhotoFolder() as folder:
        name = phone_photo.write_photo(folder, BODY)
    assert phone_photo.NAME.fullmatch(name)
    written = folder_path() / name
    assert written.read_bytes() == BODY
    assert stat.S_IMODE(os.lstat(written).st_mode) == 0o600
    assert stat.S_IMODE(os.lstat(folder_path()).st_mode) == 0o700
    assert stat.S_IMODE(os.lstat(folder_path().parent).st_mode) == 0o700
    assert os.listdir(folder_path()) == [name]


def test_a_folder_of_mode_0755_is_refused_and_left_as_it_was():
    folder_path().mkdir(parents=True)
    os.chmod(folder_path().parent, 0o700)
    os.chmod(folder_path(), 0o755)
    with pytest.raises(phone_photo.FolderUnsafe) as refused:
        phone_photo.PhotoFolder().__enter__()
    assert str(refused.value) == f"{folder_path()} has mode 0755, not 0700"
    assert stat.S_IMODE(os.lstat(folder_path()).st_mode) == 0o755
    assert os.listdir(folder_path()) == []


@pytest.mark.parametrize("linked", ["phone-photos", "agents-sidebar"])
def test_a_link_in_place_of_a_folder_is_refused_and_nothing_is_written(phone_home, linked):
    elsewhere = phone_home / "elsewhere"
    elsewhere.mkdir(mode=0o700)
    os.chmod(elsewhere, 0o700)
    link = folder_path() if linked == "phone-photos" else folder_path().parent
    link.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(link.parent, 0o700)
    link.symlink_to(elsewhere)
    with pytest.raises(phone_photo.FolderUnsafe) as refused:
        with phone_photo.PhotoFolder() as folder:
            phone_photo.write_photo(folder, BODY)
    assert str(refused.value) == f"{link} is not a real directory"
    assert os.listdir(elsewhere) == []


@pytest.fixture
def phone_home():
    return phone_photo.HOME


def test_a_name_that_exists_fails_the_write_and_the_planted_file_stays(monkeypatch):
    with phone_photo.PhotoFolder() as folder:
        planted = phone_photo.write_photo(folder, b"planted")
        monkeypatch.setattr(phone_photo, "make_name", lambda: planted)
        with pytest.raises(FileExistsError):
            phone_photo.write_photo(folder, BODY)
    assert (folder_path() / planted).read_bytes() == b"planted"


def test_the_sweep_deletes_only_the_macs_photos_past_seven_days():
    day = 24 * 3600
    now = time.time()
    with phone_photo.PhotoFolder() as folder:
        old = phone_photo.write_photo(folder, b"old")
        young = phone_photo.write_photo(folder, b"young!")
        os.utime(folder_path() / old, (now - 8 * day, now - 8 * day))
        os.utime(folder_path() / young, (now - 6 * day, now - 6 * day))
        stranger = folder_path() / "notes.txt"
        stranger.write_bytes(b"x")
        os.utime(stranger, (now - 30 * day, now - 30 * day))
        link = folder_path() / ("b" * 20 + ".jpg")
        link.symlink_to(folder_path() / young)
        kept, photos, others = phone_photo.sweep(folder, now)
    assert sorted(os.listdir(folder_path())) == sorted([young, "notes.txt", link.name])
    assert kept == len(b"young!") and photos == 1
    assert others == sorted([link.name, "notes.txt"])


def test_a_photo_the_daemon_may_type_is_the_macs_own_regular_0600_file():
    with phone_photo.PhotoFolder() as folder:
        name = phone_photo.write_photo(folder, BODY)
        loose = phone_photo.write_photo(folder, BODY)
        os.chmod(folder_path() / loose, 0o644)
        link = "c" * 20 + ".jpg"
        os.symlink(folder_path() / name, folder_path() / link)
        assert phone_photo.is_photo(folder, name)
        assert not phone_photo.is_photo(folder, loose)
        assert not phone_photo.is_photo(folder, link)
        assert not phone_photo.is_photo(folder, "d" * 20 + ".jpg")
        assert not phone_photo.is_photo(folder, "../" + name)


def test_the_stroke_is_the_quoted_path_and_one_space():
    name = "e" * 20 + ".jpg"
    assert phone_photo.stroke(name) == f'@"{folder_path()}/{name}" '


@pytest.mark.parametrize("character, shown", [('"', "'\"'"), ("\n", "'\\n'"), ("\x7f", "'\\x7f'")])
def test_a_folder_path_the_stroke_cannot_carry_is_refused_with_its_position(monkeypatch, phone_home, character, shown):
    home = phone_home / f"a{character}b"
    monkeypatch.setattr(phone_photo, "HOME", home)
    with pytest.raises(phone_photo.Untypable) as refused:
        phone_photo.stroke("e" * 20 + ".jpg")
    assert str(refused.value) == f"the photo folder's path holds {shown} at position {len(str(phone_home)) + 2}"
