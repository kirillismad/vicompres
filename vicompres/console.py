"""Console output for the command-line interface."""

from __future__ import annotations

import contextlib
import sys
import textwrap
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import click

from vicompres.compressor import BatchReport, CompressionOptions, FileResult, Job, Reporter
from vicompres.ffmpeg import EncodeError
from vicompres.files import InputSelection
from vicompres.marker import Marker

if TYPE_CHECKING:
    from click._termui_impl import ProgressBar

_UNIT_STEP = 1024


def format_size(size_bytes: float) -> str:
    """Return a human-readable file size string."""
    for unit in ("B", "KB", "MB", "GB"):
        if abs(size_bytes) < _UNIT_STEP:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= _UNIT_STEP
    return f"{size_bytes:.1f} TB"


def show_path(path: Path) -> str:
    """Path relative to the current directory when it is inside it."""
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def _sizes(result: FileResult) -> str:
    return f"{format_size(result.original_size)} -> {format_size(result.compressed_size)}"


class ConsoleReporter(Reporter):
    """Prints progress to the terminal: messages to stdout, errors to stderr.

    While a file is being compressed, a progress bar is drawn on stderr when
    it is a terminal and the length of the video is known.
    """

    def __init__(self) -> None:
        self._bar_stack = contextlib.ExitStack()
        self._bar: ProgressBar[int] | None = None
        self._bar_length = 0  # seconds of video

    def input_problems(self, selection: InputSelection) -> None:
        for pattern in selection.unmatched:
            click.echo(f"Warning: no video files match {pattern!r}", err=True)
        for path in selection.unsupported:
            click.echo(f"Warning: not a supported video, skipped: {show_path(path)}", err=True)

    def no_files(self) -> None:
        click.echo("No supported video files found.", err=True)

    def batch_started(self, files: Sequence[Path], options: CompressionOptions) -> None:
        output = show_path(options.output_dir) if options.output_dir else "next to originals"
        click.echo(f"Vicompres — compression level {options.level}, preset {options.preset}")
        click.echo(f"  Files:  {len(files)}")
        click.echo(f"  Output: {output}")
        click.echo()

    def file_already_compressed(self, source: Path, marker: Marker) -> None:
        click.echo(f"  Skipping (already compressed by {marker}): {show_path(source)}")

    def file_output_exists(self, source: Path, target: Path) -> None:
        click.echo(
            f"  Skipping (output exists, use --overwrite to replace): "
            f"{show_path(source)} -> {show_path(target)}"
        )

    def file_started(self, job: Job) -> None:
        click.echo(f"  Compressing: {show_path(job.source)} -> {show_path(job.target)}")
        if job.duration and sys.stderr.isatty():
            self._bar_length = max(1, round(job.duration))
            self._bar = self._bar_stack.enter_context(
                click.progressbar(
                    length=self._bar_length,
                    bar_template="    [%(bar)s]  %(info)s",
                )
            )

    def file_progress(self, job: Job, seconds_done: float) -> None:
        if self._bar is not None:
            self._advance_bar_to(int(seconds_done))

    def _advance_bar_to(self, position: int) -> None:
        assert self._bar is not None  # noqa: S101
        step = min(position, self._bar_length) - self._bar.pos
        if step > 0:
            self._bar.update(step)

    def _finish_bar(self, *, complete: bool = False) -> None:
        if self._bar is None:
            return
        if complete:
            self._advance_bar_to(self._bar_length)
        self._bar_stack.close()
        self._bar = None

    def file_failed(self, error: EncodeError) -> None:
        self._finish_bar()
        details = textwrap.indent(error.details, "    ")
        click.echo(f"  Error compressing {show_path(error.source)}:\n{details}", err=True)

    def file_compressed(self, result: FileResult) -> None:
        self._finish_bar(complete=True)
        click.echo(f"    {_sizes(result)}  ({result.saved_percent:.1f}% saved)")

    def copy_discarded(self, result: FileResult) -> None:
        self._finish_bar(complete=True)
        click.echo(f"    {_sizes(result)}  (no gain – kept original, removed compressed copy)")

    def original_removed(self, source: Path) -> None:
        click.echo(f"    Removed original: {show_path(source)}")

    def original_not_removed(self, source: Path, error: OSError) -> None:
        click.echo(f"    Failed to remove {show_path(source)}: {error}", err=True)

    def batch_stopped(self) -> None:
        click.echo("\n  Stopping – shutdown was requested.")

    def batch_finished(self, report: BatchReport) -> None:
        click.echo()
        click.echo(
            f"Done. {report.succeeded} succeeded, {report.failed} failed, {report.skipped} skipped."
        )
        if report.removed:
            click.echo(f"Removed {report.removed} original file(s).")
        if report.bytes_saved > 0:
            click.echo(f"Total space saved: {format_size(report.bytes_saved)}")
        elif report.bytes_saved < 0:
            click.echo(f"Total size increased by: {format_size(-report.bytes_saved)}")

    def shutdown_requested(self) -> None:
        click.echo("\nShutdown requested – finishing current file, then stopping…")

    def forced_shutdown(self) -> None:
        self._finish_bar()
        click.echo("\nForced shutdown.", err=True)
