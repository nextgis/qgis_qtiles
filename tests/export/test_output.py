from pathlib import Path

import pytest

from qtiles.features.export.infrastructure.output import staged_output


def test_archive_cannot_replace_directory(tmp_path):
    target = tmp_path / "existing.zip"
    target.mkdir()
    with pytest.raises(FileExistsError):
        with staged_output(target, directory=False):
            pytest.fail("Expected rejection before generation")
    assert target.is_dir()


def test_metadata_symlink_does_not_replace_another_file(tmp_path):
    target = tmp_path / "map.zip"
    target.write_bytes(b"old")
    metadata = tmp_path / "map.json"
    try:
        metadata.symlink_to(target)
    except OSError:
        pytest.skip("Symlinks not available")
    with pytest.raises(FileExistsError):
        with staged_output(target, directory=False) as path:
            path.write_bytes(b"new")
            path.with_suffix(".json").write_bytes(b"metadata")
    assert metadata.is_symlink()
    assert target.read_bytes() == b"old"


@pytest.mark.parametrize("directory", [False, True])
@pytest.mark.parametrize("fail", [False, True])
def test_replace_only_complete_output(tmp_path, directory, fail):
    target = tmp_path / "tiles"
    if directory:
        target.mkdir()
    content = target / "tile" if directory else target
    content.write_bytes(b"previous")

    def generate():
        with staged_output(target, directory=directory) as path:
            if directory:
                (path / target.name).mkdir()
                path = path / target.name / "tile"
            path.write_bytes(b"new")
            assert content.read_bytes() == b"previous"
            if fail:
                raise OSError("render failed")

    if fail:
        with pytest.raises(OSError, match="render failed"):
            generate()
    else:
        generate()
    assert content.read_bytes() == (b"previous" if fail else b"new")
    assert list(tmp_path.iterdir()) == [target]


def test_restore_tileset_and_metadata_after_failed_install(
    tmp_path, monkeypatch
):
    target = tmp_path / "map.zip"
    metadata = tmp_path / "map.json"
    target.write_bytes(b"archive")
    metadata.write_bytes(b"metadata")
    rename = Path.rename

    def fail_archive(source, destination):
        if destination == target and source.parent.name == "pending":
            raise PermissionError("locked")
        return rename(source, destination)

    monkeypatch.setattr(Path, "rename", fail_archive)
    with pytest.raises(PermissionError, match="locked"):
        with staged_output(target, directory=False) as path:
            path.write_bytes(b"new")
            path.with_suffix(".json").write_bytes(b"new metadata")
    assert target.read_bytes() == b"archive"
    assert metadata.read_bytes() == b"metadata"
    assert set(tmp_path.iterdir()) == {target, metadata}
