import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "Tools"))

import patch_url  # noqa: E402

OLD = patch_url.ORIGINAL_URL


def test_patch_repatch_restore(tmp_path):
    original = b"\x00\x31" + OLD.encode() + b"\xff mid " + OLD.encode("utf-16-le") + b"end"
    target, other, empty = tmp_path / "a.assets", tmp_path / "b.dll", tmp_path / "c"
    target.write_bytes(original), other.write_bytes(b"other"), empty.write_bytes(b"")
    for url in ("https://one.example.com", "https://two.example.com/"):
        assert patch_url.patch(tmp_path, url) == [str(target)]
        new = patch_url.pad_url(url)
        assert target.read_bytes() == original.replace(OLD.encode(), new.encode()).replace(
            OLD.encode("utf-16-le"), new.encode("utf-16-le"))
    assert patch_url.restore(tmp_path) == 1
    assert target.read_bytes() == original
    assert len(list(tmp_path.iterdir())) == 3


def test_restore_keeps_files_steam_updated(tmp_path):
    target = tmp_path / "a"
    target.write_bytes(OLD.encode())
    patch_url.patch(tmp_path, "https://one.example.com")
    target.write_bytes(b"new version " + OLD.encode())
    assert patch_url.restore(tmp_path) == 0
    assert target.read_bytes().startswith(b"new version")


@pytest.mark.parametrize("url", ["example.com", "https://" + "a" * 50, "https://é.com"])
def test_bad_urls(url):
    with pytest.raises(ValueError):
        patch_url.pad_url(url)
