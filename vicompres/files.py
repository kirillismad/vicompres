"""Selecting input videos and naming the compressed copies."""

from __future__ import annotations

import glob
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from vicompres.profiles import SUPPORTED_EXTENSIONS

_GLOB_CHARS = frozenset("*?[")


def is_video(path: Path) -> bool:
    """Tell whether *path* has a supported video extension."""
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


@dataclass
class InputSelection:
    """Videos selected by command-line patterns, and the patterns that failed."""

    files: list[Path] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)  # matched no video
    unsupported: list[Path] = field(default_factory=list)  # named file, not a video
    missing: list[str] = field(default_factory=list)  # literal path that does not exist

    def add(self, path: Path) -> None:
        path = path.resolve()
        if path not in self.files:
            self.files.append(path)


def select_inputs(patterns: Iterable[str]) -> InputSelection:
    """Turn files, directories and glob patterns into a list of videos.

    - an existing path is taken literally, even if its name contains ``[``;
    - a directory means every video directly inside it;
    - anything else with ``*``, ``?`` or ``[`` is a glob pattern; ``**``
      matches nested directories.

    Hidden files are left out unless named explicitly. Each video is listed
    once, in the order the patterns give them.
    """
    selection = InputSelection()
    for pattern in patterns:
        path = Path(pattern).expanduser()
        if path.is_dir():
            _add_all(selection, pattern, _videos_in(path))
        elif path.is_file():
            if is_video(path):
                selection.add(path)
            else:
                selection.unsupported.append(path)
        elif _GLOB_CHARS & set(pattern):
            # Path.glob cannot take an absolute pattern such as /Volumes/*/x.mp4.
            matches = glob.glob(str(path), recursive=True)  # noqa: PTH207
            _add_all(selection, pattern, (Path(m) for m in sorted(matches)))
        else:
            selection.missing.append(pattern)
    return selection


def _videos_in(directory: Path) -> list[Path]:
    return [
        entry
        for entry in sorted(directory.iterdir())
        if not entry.name.startswith(".") and entry.is_file()
    ]


def _add_all(selection: InputSelection, pattern: str, paths: Iterable[Path]) -> None:
    videos = [path for path in paths if path.is_file() and is_video(path)]
    if not videos:
        selection.unmatched.append(pattern)
    for video in videos:
        selection.add(video)


@dataclass(frozen=True)
class OutputNamer:
    """Names compressed copies: ``clip.mp4`` -> ``clip.<suffix>.mp4``."""

    suffix: str = "compressed"

    def __post_init__(self) -> None:
        if not self.suffix or any(sep in self.suffix for sep in ("/", "\\")):
            raise ValueError("suffix must be non-empty and must not contain / or \\")

    def target_for(self, source: Path, output_dir: Path | None = None) -> Path:
        """Path of the compressed copy: in *output_dir*, or next to *source*."""
        directory = source.parent if output_dir is None else output_dir
        return directory / f"{source.stem}.{self.suffix}{source.suffix}"
