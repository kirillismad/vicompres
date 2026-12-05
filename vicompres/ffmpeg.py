"""Wrapper around the ffmpeg command-line tool."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from vicompres.profiles import Container, Profile, container_for


class FFmpegError(Exception):
    """Base class for ffmpeg failures."""


class FFmpegNotFoundError(FFmpegError):
    """ffmpeg is not installed or cannot be run."""


class EncodeError(FFmpegError):
    """ffmpeg failed to encode a file."""

    def __init__(self, source: Path, details: str) -> None:
        super().__init__(f"{source.name}: {details}")
        self.source = source
        self.details = details


@dataclass(frozen=True)
class MediaInfo:
    """What ffprobe tells about a file."""

    tags: dict[str, str] = field(default_factory=dict)  # keys in lower case
    duration: float | None = None  # seconds; None when unknown


class FFmpeg:
    """Re-encodes video files with ffmpeg and reads their tags with ffprobe."""

    def __init__(self, binary: str = "ffmpeg", probe_binary: str = "ffprobe") -> None:
        self.binary = binary
        self.probe_binary = probe_binary

    def ensure_available(self) -> None:
        """Raise FFmpegNotFoundError unless ffmpeg and ffprobe can be run."""
        for binary in (self.binary, self.probe_binary):
            self._ensure_runs(binary)

    @staticmethod
    def _ensure_runs(binary: str) -> None:
        try:
            subprocess.run(
                [binary, "-version"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise FFmpegNotFoundError(f"{binary} is not installed or not found in PATH.") from exc

    def probe(self, path: Path) -> MediaInfo:
        """Return the container-level tags and the duration of *path*.

        An unreadable file has no tags and no duration: ffmpeg reports the
        real error when it tries to encode it.
        """
        result = subprocess.run(
            [
                self.probe_binary,
                "-v", "error",
                "-show_entries", "format=duration:format_tags",
                "-of", "json",
                str(path),
            ],
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            start_new_session=True,  # see encode()
        )  # fmt: skip
        if result.returncode != 0:
            return MediaInfo()
        try:
            fmt = json.loads(result.stdout).get("format", {})
            tags = fmt.get("tags", {})
            tags = {str(key).lower(): str(value) for key, value in tags.items()}
        except (json.JSONDecodeError, AttributeError):
            return MediaInfo()
        return MediaInfo(tags=tags, duration=_parse_duration(fmt.get("duration")))

    def read_tags(self, path: Path) -> dict[str, str]:
        """Return the container-level tags of *path*, keys in lower case."""
        return self.probe(path).tags

    def build_command(
        self,
        source: Path,
        target: Path,
        profile: Profile,
        container: Container,
        tags: Mapping[str, str] | None = None,
    ) -> list[str]:
        """Return the ffmpeg command that encodes *source* into *target*.

        *tags* are written into the output on top of the tags copied from
        *source*.
        """
        metadata = [
            arg for key, value in (tags or {}).items() for arg in ("-metadata", f"{key}={value}")
        ]
        # fmt: off
        return [
            self.binary,
            "-hide_banner",
            "-loglevel", "error",
            "-nostdin",
            # Machine-readable progress on stdout, see encode().
            "-progress", "pipe:1",
            "-nostats",
            "-i", str(source),
            *container.stream_args,
            *self._video_args(container, profile),
            "-c:a", container.audio_codec, "-b:a", profile.audio_bitrate,
            *metadata,
            *container.muxer_args,
            "-f", container.format,
            "-y",
            str(target),
        ]
        # fmt: on

    def encode(
        self,
        source: Path,
        target: Path,
        profile: Profile,
        tags: Mapping[str, str] | None = None,
        on_progress: Callable[[float], None] | None = None,
    ) -> None:
        """Encode *source* into *target*, raising EncodeError on failure.

        *on_progress* is called with the number of seconds of video encoded
        so far, a few times a second.

        ffmpeg writes to a hidden temporary file that is renamed to *target*
        only after a successful run, so an error or a forced shutdown never
        leaves a partial file behind.
        """
        tmp = target.with_name(f".{target.name}.part")
        cmd = self.build_command(source, tmp, profile, container_for(target), tags)
        # stderr goes to a file: reading it through a second pipe while
        # reading stdout could deadlock once its pipe buffer fills up.
        with tempfile.TemporaryFile("w+", errors="replace") as stderr:
            try:
                with subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=stderr,
                    text=True,
                    errors="replace",
                    # A session of its own keeps the terminal's Ctrl+C away from
                    # ffmpeg, so the current file finishes after a graceful stop.
                    start_new_session=True,
                ) as process:
                    try:
                        _read_progress(process, on_progress)
                    except BaseException:
                        # Forced shutdown: unlike subprocess.run, Popen does not
                        # kill ffmpeg by itself.
                        process.kill()
                        raise
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise

            if process.returncode != 0:
                tmp.unlink(missing_ok=True)
                stderr.seek(0)
                raise EncodeError(source, stderr.read().strip())
        tmp.replace(target)

    @staticmethod
    def _video_args(container: Container, profile: Profile) -> list[str]:
        if container.video_codec == "libx264":
            quality = ["-preset", profile.preset, "-crf", str(profile.crf)]
        else:
            quality = ["-q:v", str(profile.qscale)]
        return ["-c:v", container.video_codec, *quality]


def _read_progress(
    process: subprocess.Popen[str], on_progress: Callable[[float], None] | None
) -> None:
    """Read ffmpeg's ``-progress`` output until it exits.

    The output is blocks of ``key=value`` lines; ``out_time_us`` is the
    position reached in the output, in microseconds ("N/A" at first).
    """
    assert process.stdout is not None  # noqa: S101 - stdout=PIPE
    for line in process.stdout:
        key, _, value = line.strip().partition("=")
        if key == "out_time_us" and value.isdigit() and on_progress is not None:
            on_progress(int(value) / 1_000_000)


def _parse_duration(value: object) -> float | None:
    try:
        duration = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return duration if math.isfinite(duration) and duration > 0 else None
