import logging
from contextlib import contextmanager
from pathlib import Path
from shutil import rmtree
from tempfile import mkdtemp
from typing import Iterator

logger = logging.getLogger(__name__)


@contextmanager
def staged_output(target: Path, *, directory: bool) -> Iterator[Path]:
    """Publish the tileset and its siblings only after successful generation."""
    if target.name in ("", ".", "..") or target.is_symlink():
        raise ValueError(f"Invalid output target: {target}")
    if target.exists() and target.is_dir() != directory:
        raise FileExistsError(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix=".qtiles-", dir=str(target.parent)))
    pending = root / "pending"
    previous = root / "previous"
    try:
        pending.mkdir()
        previous.mkdir()
        yield pending if directory else pending / target.name
        primary = pending / target.name
        if not (primary.is_dir() if directory else primary.is_file()):
            raise OSError(f"Missing generated tileset: {primary}")
        installed = []
        try:
            for source in sorted(pending.iterdir()):
                destination = target.parent / source.name
                if (
                    source.is_symlink()
                    or destination.is_symlink()
                    or (
                        destination.exists()
                        and destination.is_dir() != source.is_dir()
                    )
                ):
                    raise FileExistsError(destination)
                if destination.exists():
                    destination.rename(previous / source.name)
                source.rename(destination)
                installed.append(destination)
        except BaseException:
            # Keep the backup on disk if recovery itself fails.
            for path in reversed(installed):
                path.rename(pending / path.name)
            for backup in list(previous.iterdir()):
                backup.rename(target.parent / backup.name)
            raise
    except BaseException:
        if previous.exists() and any(previous.iterdir()):
            logger.exception("Recover previous export from %s", previous)
            raise
        rmtree(root, ignore_errors=True)
        raise
    else:
        try:
            rmtree(root)
        except OSError:
            logger.warning(
                "Could not remove export backup %s", root, exc_info=True
            )
