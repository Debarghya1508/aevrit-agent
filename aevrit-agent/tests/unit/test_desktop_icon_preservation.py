from desktop.icon import ensure_icon_files


def test_existing_desktop_icons_are_not_overwritten(tmp_path):
    png = tmp_path / "aevrit.png"
    ico = tmp_path / "aevrit.ico"
    png.write_bytes(b"existing-png")
    ico.write_bytes(b"existing-ico")
    assert ensure_icon_files(tmp_path) == ico
    assert png.read_bytes() == b"existing-png"
    assert ico.read_bytes() == b"existing-ico"


def test_only_missing_icon_is_created(tmp_path):
    png = tmp_path / "aevrit.png"
    png.write_bytes(b"existing-png")
    assert ensure_icon_files(tmp_path).is_file()
    assert png.read_bytes() == b"existing-png"
