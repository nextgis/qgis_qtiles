# NextGIS Connect
# Copyright (C) 2026  NextGIS
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or any
# later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, see <https://www.gnu.org/licenses/>.

import shutil
import subprocess  # nosec B404
import sys
import time
from pathlib import Path
from typing import Callable, List, TypeVar, Union

from .errors import FilesystemError, PlatformArgumentError

PathLike = Union[str, Path]
T = TypeVar("T")

DEFAULT_MAX_TRIES = 5


def rm(path: PathLike, *, max_tries: int = DEFAULT_MAX_TRIES) -> None:
    """Remove a file or directory.

    :param path: File or directory path to remove.
    :param max_tries: Maximum number of attempts after permission errors.
    :raises PlatformArgumentError: If the number of attempts is invalid.
    :raises FilesystemError: If the path cannot be removed.
    """
    target_path = Path(path)
    _validate_path(target_path)

    def action() -> None:
        if target_path.is_dir():
            shutil.rmtree(str(target_path))
        else:
            target_path.unlink(missing_ok=True)

    try:
        _retry_on_permission_error(action, max_tries=max_tries)
    except OSError as error:
        raise FilesystemError(f"Could not remove {path}") from error


def mv(
    from_path: PathLike,
    to_path: PathLike,
    *,
    max_tries: int = DEFAULT_MAX_TRIES,
) -> None:
    """Move a file or directory.

    :param from_path: Source path to move.
    :param to_path: Destination path.
    :param max_tries: Maximum number of attempts after permission errors.
    :raises PlatformArgumentError: If the number of attempts is invalid.
    :raises FilesystemError: If the path cannot be moved.
    """
    _validate_path(from_path)
    _validate_path(to_path)
    try:
        _retry_on_permission_error(
            lambda: shutil.move(str(from_path), str(to_path)),
            max_tries=max_tries,
        )
    except OSError as error:
        raise FilesystemError(
            f"Could not move {from_path} to {to_path}"
        ) from error


def cp(
    from_path: PathLike,
    to_path: PathLike,
    *,
    max_tries: int = DEFAULT_MAX_TRIES,
) -> None:
    """Copy a file or directory.

    :param from_path: Source path to copy.
    :param to_path: Destination path.
    :param max_tries: Maximum number of attempts after permission errors.
    :raises PlatformArgumentError: If the number of attempts is invalid.
    :raises FilesystemError: If the path cannot be copied.
    """
    source_path = Path(from_path)
    target_path = Path(to_path)
    _validate_path(source_path)
    _validate_path(target_path)

    def action() -> None:
        if source_path.is_dir():
            shutil.copytree(
                str(source_path),
                str(target_path),
                dirs_exist_ok=True,
            )
        else:
            shutil.copy(str(source_path), str(target_path))

    try:
        _retry_on_permission_error(action, max_tries=max_tries)
    except OSError as error:
        raise FilesystemError(
            f"Could not copy {from_path} to {to_path}"
        ) from error


def reveal_in_file_manager(file_path: Path) -> None:
    """Reveal a file or directory in the system file manager.

    :param file_path: File or directory path to reveal.
    :raises FilesystemError: If the file manager cannot be launched.
    """
    try:
        path = file_path.resolve()
        if sys.platform.startswith("win"):
            _reveal_in_windows(path)
        elif sys.platform == "darwin":
            _reveal_in_macos(path)
        else:
            _reveal_in_linux(path)
    except (OSError, RuntimeError, ValueError) as error:
        raise FilesystemError(
            f"Could not reveal {file_path} in the file manager"
        ) from error


def _validate_path(path: PathLike) -> None:
    if "\0" in str(path):
        raise PlatformArgumentError("A filesystem path cannot contain NUL")


def _retry_on_permission_error(
    action: Callable[[], T],
    *,
    max_tries: int = DEFAULT_MAX_TRIES,
) -> T:
    if not isinstance(max_tries, int) or max_tries < 1:
        raise PlatformArgumentError("max_tries must be a positive integer")

    for attempt in range(max_tries - 1):
        try:
            return action()
        except PermissionError:
            time.sleep(0.1 * 2**attempt)

    return action()


def _launch_file_manager(command: List[str]) -> None:
    """Launch a known system file manager command without a shell."""
    subprocess.Popen(command, close_fds=True)  # nosec B603


def _reveal_in_windows(path: Path) -> None:
    # Use Windows Explorer. '/select,' highlights the file in its folder.
    if path.is_dir():
        _launch_file_manager(["explorer", str(path)])
        return

    _launch_file_manager(["explorer", "/select,", str(path)])


def _reveal_in_macos(path: Path) -> None:
    # Use Finder. '-R' reveals the file.
    if path.is_dir():
        _launch_file_manager(["/usr/bin/open", str(path)])
        return

    _launch_file_manager(["/usr/bin/open", "-R", str(path)])


def _reveal_in_linux(path: Path) -> None:
    # TODO: dbus
    _open_base_directory_with_xdg(path)


def _open_base_directory_with_xdg(path: Path) -> None:
    directory = path if path.is_dir() else path.parent
    _launch_file_manager(["xdg-open", str(directory)])
