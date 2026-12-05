"""Batch compression of a list of videos."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from vicompres.ffmpeg import EncodeError, FFmpeg
from vicompres.files import OutputNamer
from vicompres.marker import Marker
from vicompres.profiles import (
    DEFAULT_LEVEL,
    DEFAULT_PRESET,
    MAX_LEVEL,
    MIN_LEVEL,
    PRESETS,
    PROFILES,
    Profile,
)
from vicompres.shutdown import ShutdownController


@dataclass(frozen=True)
class CompressionOptions:
    """How to compress and where to put the results."""

    level: int = DEFAULT_LEVEL
    preset: str = DEFAULT_PRESET  # libx264 speed preset
    output_dir: Path | None = None  # None: next to each original
    namer: OutputNamer = field(default_factory=OutputNamer)
    remove_original: bool = False
    overwrite: bool = False  # replace compressed copies that already exist

    def __post_init__(self) -> None:
        if self.level not in PROFILES:
            raise ValueError(f"compression level must be {MIN_LEVEL}-{MAX_LEVEL}, got {self.level}")
        if self.preset not in PRESETS:
            raise ValueError(f"preset must be one of {', '.join(PRESETS)}, got {self.preset!r}")

    @property
    def profile(self) -> Profile:
        return replace(PROFILES[self.level], preset=self.preset)


@dataclass(frozen=True)
class Job:
    """One file to compress."""

    source: Path
    target: Path
    duration: float | None = None  # seconds of video; None when unknown


@dataclass(frozen=True)
class FileResult:
    """Sizes of one successfully compressed file."""

    source: Path
    target: Path
    original_size: int
    compressed_size: int

    @property
    def saved(self) -> int:
        """Bytes saved; negative when the copy is larger."""
        return self.original_size - self.compressed_size

    @property
    def saved_percent(self) -> float:
        return self.saved / self.original_size * 100 if self.original_size else 0.0

    @property
    def is_smaller(self) -> bool:
        return self.compressed_size < self.original_size


@dataclass
class BatchReport:
    """Totals of one batch run."""

    succeeded: int = 0
    failed: int = 0
    skipped: int = 0
    removed: int = 0
    bytes_saved: int = 0
    interrupted: bool = False


class OutputConflictError(Exception):
    """Several files would be written to the same output path, or an output
    would overwrite another file of the batch."""

    def __init__(self, conflicts: dict[Path, list[Path]]) -> None:
        self.conflicts = conflicts
        lines = [
            f"{target} <- {', '.join(str(source) for source in sources)}"
            for target, sources in conflicts.items()
        ]
        super().__init__("conflicting output files:\n" + "\n".join(lines))


class Reporter:
    """Receives progress events from BatchCompressor. Every method is a no-op;
    override the ones you need."""

    def batch_started(self, files: Sequence[Path], options: CompressionOptions) -> None: ...
    def file_already_compressed(self, source: Path, marker: Marker) -> None: ...
    def file_output_exists(self, source: Path, target: Path) -> None: ...
    def file_started(self, job: Job) -> None: ...
    def file_progress(self, job: Job, seconds_done: float) -> None: ...
    def file_failed(self, error: EncodeError) -> None: ...
    def file_compressed(self, result: FileResult) -> None: ...
    def copy_discarded(self, result: FileResult) -> None: ...
    def original_removed(self, source: Path) -> None: ...
    def original_not_removed(self, source: Path, error: OSError) -> None: ...
    def batch_stopped(self) -> None: ...
    def batch_finished(self, report: BatchReport) -> None: ...


class BatchCompressor:
    """Compresses videos one at a time.

    Files that already carry the vicompres marker are skipped, and so are
    files whose compressed copy already exists, unless ``overwrite`` is set.
    """

    def __init__(
        self,
        options: CompressionOptions,
        *,
        encoder: FFmpeg | None = None,
        reporter: Reporter | None = None,
        shutdown: ShutdownController | None = None,
    ) -> None:
        self.options = options
        self.encoder = encoder or FFmpeg()
        self.reporter = reporter or Reporter()
        self.shutdown = shutdown

    @property
    def stop_requested(self) -> bool:
        return self.shutdown is not None and self.shutdown.requested

    def run(self, files: Sequence[Path]) -> BatchReport:
        """Compress *files*.

        Raises FFmpegNotFoundError if ffmpeg cannot be run and
        OutputConflictError, before anything is written, if two files would
        end up at the same output path.
        """
        self.encoder.ensure_available()
        report = BatchReport()
        self.reporter.batch_started(files, self.options)

        jobs = self.plan(files, report)
        if self.options.output_dir is not None and jobs:
            self.options.output_dir.mkdir(parents=True, exist_ok=True)

        for job in jobs:
            if self.stop_requested:
                self.reporter.batch_stopped()
                break
            self._compress(job, report)

        report.interrupted = self.stop_requested
        self.reporter.batch_finished(report)
        return report

    def plan(self, files: Sequence[Path], report: BatchReport) -> list[Job]:
        """Decide which files to compress; count and report the skipped ones."""
        jobs: list[Job] = []
        for source in files:
            info = self.encoder.probe(source)
            marker = Marker.from_tags(info.tags)
            if marker is not None:
                report.skipped += 1
                self.reporter.file_already_compressed(source, marker)
                continue

            target = self.options.namer.target_for(source, self.options.output_dir)
            if target.exists() and not self.options.overwrite:
                report.skipped += 1
                self.reporter.file_output_exists(source, target)
                continue

            jobs.append(Job(source, target, info.duration))

        self._check_conflicts(jobs)
        return jobs

    @staticmethod
    def _check_conflicts(jobs: list[Job]) -> None:
        sources_by_target: dict[Path, list[Path]] = defaultdict(list)
        for job in jobs:
            sources_by_target[job.target].append(job.source)
        all_sources = {job.source for job in jobs}
        conflicts = {
            target: sources
            for target, sources in sources_by_target.items()
            if len(sources) > 1 or target in all_sources
        }
        if conflicts:
            raise OutputConflictError(conflicts)

    def _compress(self, job: Job, report: BatchReport) -> None:
        self.reporter.file_started(job)
        try:
            self.encoder.encode(
                job.source,
                job.target,
                self.options.profile,
                tags=Marker.current(self.options.level).to_tags(),
                on_progress=lambda seconds: self.reporter.file_progress(job, seconds),
            )
        except EncodeError as error:
            report.failed += 1
            self.reporter.file_failed(error)
            return

        report.succeeded += 1
        result = FileResult(
            source=job.source,
            target=job.target,
            original_size=job.source.stat().st_size,
            compressed_size=job.target.stat().st_size,
        )

        if self.options.remove_original and not result.is_smaller:
            # Compression gave nothing: keep the original instead of the copy.
            job.target.unlink()
            self.reporter.copy_discarded(result)
            return

        report.bytes_saved += result.saved
        self.reporter.file_compressed(result)
        if self.options.remove_original:
            self._remove_original(job.source, report)

    def _remove_original(self, source: Path, report: BatchReport) -> None:
        try:
            source.unlink()
        except OSError as error:
            self.reporter.original_not_removed(source, error)
        else:
            report.removed += 1
            self.reporter.original_removed(source)
