"""The tag vicompres writes into every file it compresses.

The tag lives in the container's metadata, so it survives renaming, moving and
copying to any disk. It is used to skip files that are already compressed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from vicompres._version import __version__

# A standard tag that every supported container (mp4, mov, mkv, avi) can store.
TAG = "encoded_by"

_VALUE = re.compile(r"vicompres (?P<version>\S+); level (?P<level>\d+)")


@dataclass(frozen=True)
class Marker:
    """Which vicompres version compressed a file, and at which level."""

    version: str
    level: int

    @classmethod
    def current(cls, level: int) -> Marker:
        """Marker for a file compressed now, by this version."""
        return cls(__version__, level)

    @classmethod
    def from_tags(cls, tags: Mapping[str, str]) -> Marker | None:
        """Find the marker among a file's tags (keys in lower case)."""
        match = _VALUE.fullmatch(tags.get(TAG, "").strip())
        if match is None:
            return None
        return cls(match["version"], int(match["level"]))

    def to_tags(self) -> dict[str, str]:
        return {TAG: str(self)}

    def __str__(self) -> str:
        return f"vicompres {self.version}; level {self.level}"
