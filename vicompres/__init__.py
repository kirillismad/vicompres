"""Vicompres - Efficiently compress video files using ffmpeg."""

from vicompres._version import __version__
from vicompres.compressor import (
    BatchCompressor,
    BatchReport,
    CompressionOptions,
    FileResult,
    Job,
    OutputConflictError,
    Reporter,
)
from vicompres.ffmpeg import (
    EncodeError,
    FFmpeg,
    FFmpegError,
    FFmpegNotFoundError,
    MediaInfo,
)
from vicompres.files import InputSelection, OutputNamer, select_inputs
from vicompres.marker import Marker
from vicompres.profiles import DEFAULT_PRESET, PRESETS, PROFILES, Container, Profile
from vicompres.shutdown import ForcedShutdown, ShutdownController

__all__ = [
    "DEFAULT_PRESET",
    "PRESETS",
    "PROFILES",
    "BatchCompressor",
    "BatchReport",
    "CompressionOptions",
    "Container",
    "EncodeError",
    "FFmpeg",
    "FFmpegError",
    "FFmpegNotFoundError",
    "FileResult",
    "ForcedShutdown",
    "InputSelection",
    "Job",
    "Marker",
    "MediaInfo",
    "OutputConflictError",
    "OutputNamer",
    "Profile",
    "Reporter",
    "ShutdownController",
    "__version__",
    "select_inputs",
]
