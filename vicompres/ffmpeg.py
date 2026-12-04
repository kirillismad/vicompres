"""Wrapper around the ffmpeg command-line tool."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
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

    def read_tags(self, path: Path) -> dict[str, str]:
        """Return the container-level tags of *path*, keys in lower case.

        An unreadable file has no tags: ffmpeg reports the real error when
        it tries to encode it.
        """
        result = subprocess.run(
            [
                self.probe_binary,
                "-v", "error",
                "-show_entries", "format_tags",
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
            return {}
        try:
            tags = json.loads(result.stdout).get("format", {}).get("tags", {})
        except (json.JSONDecodeError, AttributeError):
            return {}
        return {str(key).lower(): str(value) for key, value in tags.items()}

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
    ) -> None:
        """Encode *source* into *target*, raising EncodeError on failure.

        ffmpeg writes to a hidden temporary file that is renamed to *target*
        only after a successful run, so an error or a forced shutdown never
        leaves a partial file behind.
        """
        tmp = target.with_name(f".{target.name}.part")
        cmd = self.build_command(source, tmp, profile, container_for(target), tags)
        try:
            result = subprocess.run(
                cmd,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                # A session of its own keeps the terminal's Ctrl+C away from
                # ffmpeg, so the current file finishes after a graceful stop.
                start_new_session=True,
            )
        except BaseException:
            # Forced shutdown: subprocess.run has already killed ffmpeg.
            tmp.unlink(missing_ok=True)
            raise

        if result.returncode != 0:
            tmp.unlink(missing_ok=True)
            raise EncodeError(source, result.stderr.strip())
        tmp.replace(target)

    @staticmethod
    def _video_args(container: Container, profile: Profile) -> list[str]:
        if container.video_codec == "libx264":
            quality = ["-preset", profile.preset, "-crf", str(profile.crf)]
        else:
            quality = ["-q:v", str(profile.qscale)]
        return ["-c:v", container.video_codec, *quality]
