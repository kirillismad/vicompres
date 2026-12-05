"""Compression levels and per-container encoding settings."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MIN_LEVEL = 1
MAX_LEVEL = 10
DEFAULT_LEVEL = 5

# libx264 speed presets, fastest first. At the same CRF a slower preset gives
# a smaller file of about the same quality. ("placebo" is left out: it is
# much slower than veryslow for almost no gain.)
PRESETS = (
    "ultrafast",
    "superfast",
    "veryfast",
    "faster",
    "fast",
    "medium",
    "slow",
    "slower",
    "veryslow",
)
DEFAULT_PRESET = "medium"


@dataclass(frozen=True)
class Profile:
    """ffmpeg settings for one compression level."""

    crf: int  # libx264 constant rate factor: higher = smaller file, lower quality
    qscale: int  # mpeg4 quantizer (2-31): higher = smaller file, lower quality
    audio_bitrate: str
    # libx264 speed preset: slower presets compress better. It does not depend
    # on the level: CompressionOptions sets it.
    preset: str = DEFAULT_PRESET


# Higher level = smaller file, lower quality.
# Level 5 keeps the settings of earlier releases (CRF 23, 128k).
# fmt: off
PROFILES: dict[int, Profile] = {
    1:  Profile(18, 3,  "192k"),
    2:  Profile(19, 4,  "176k"),
    3:  Profile(21, 5,  "160k"),
    4:  Profile(22, 6,  "144k"),
    5:  Profile(23, 7,  "128k"),
    6:  Profile(25, 8,  "128k"),
    7:  Profile(27, 9,  "112k"),
    8:  Profile(29, 10, "96k"),
    9:  Profile(31, 12, "96k"),
    10: Profile(33, 14, "80k"),
}
# fmt: on


@dataclass(frozen=True)
class Container:
    """Output container: the ffmpeg muxer and the codecs written into it."""

    format: str
    video_codec: str
    audio_codec: str
    # Which input streams to keep and how to copy the ones that are not
    # re-encoded. Empty: ffmpeg's default, one video and one audio stream.
    stream_args: tuple[str, ...] = ()
    muxer_args: tuple[str, ...] = ()


# Matroska holds any number of audio tracks, subtitles of any format and
# attachments (fonts for styled subtitles), so all of them are kept:
# audio is re-encoded, subtitles and attachments are copied as they are.
# The "?" makes a stream type optional.
# fmt: off
_ALL_STREAMS = (
    "-map", "0:v",
    "-map", "0:a?",
    "-map", "0:s?",
    "-map", "0:t?",
    "-c:s", "copy",
    "-c:t", "copy",
)
# fmt: on

# MP4/MOV store custom and Apple tags (location, camera make, the vicompres
# marker) only with this flag; without it ffmpeg silently drops them.
_MOV_TAGS = ("-movflags", "use_metadata_tags")


# The muxer is passed to ffmpeg explicitly because it writes to a temporary
# ".part" file. AVI uses ffmpeg's built-in mpeg4 encoder: libxvid is missing
# from most builds.
CONTAINERS: dict[str, Container] = {
    ".mp4": Container("mp4", "libx264", "aac", muxer_args=_MOV_TAGS),
    ".mkv": Container("matroska", "libx264", "aac", stream_args=_ALL_STREAMS),
    ".mov": Container("mov", "libx264", "aac", muxer_args=_MOV_TAGS),
    ".avi": Container("avi", "mpeg4", "libmp3lame"),
}

SUPPORTED_EXTENSIONS = frozenset(CONTAINERS)


def container_for(path: Path) -> Container:
    """Return the container settings for *path* by its extension."""
    return CONTAINERS[path.suffix.lower()]
