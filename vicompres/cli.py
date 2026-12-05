"""Command-line interface."""

from __future__ import annotations

from pathlib import Path

import click

from vicompres.compressor import BatchCompressor, CompressionOptions, OutputConflictError
from vicompres.console import ConsoleReporter
from vicompres.ffmpeg import FFmpegNotFoundError
from vicompres.files import OutputNamer, select_inputs
from vicompres.profiles import DEFAULT_LEVEL, DEFAULT_PRESET, MAX_LEVEL, MIN_LEVEL, PRESETS
from vicompres.shutdown import ForcedShutdown, ShutdownController

EXIT_FAILED = 1
# Status a shell reports for a run stopped by Ctrl+C: 128 + SIGINT.
EXIT_INTERRUPTED = 130


def _to_namer(_ctx: click.Context, _param: click.Parameter, value: str) -> OutputNamer:
    try:
        return OutputNamer(value)
    except ValueError as exc:
        raise click.BadParameter(str(exc)) from exc


@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name="vicompres", prog_name="vicompres")
@click.argument("patterns", nargs=-1, required=True)
@click.option(
    "-c",
    "--compression",
    type=click.IntRange(MIN_LEVEL, MAX_LEVEL),
    default=DEFAULT_LEVEL,
    show_default=True,
    help="Compression level. Higher = smaller files, lower quality.",
)
@click.option(
    "-p",
    "--preset",
    type=click.Choice(PRESETS),
    default=DEFAULT_PRESET,
    show_default=True,
    help="x264 speed preset. Slower = smaller files at about the same quality, "
    "more time. Not used for .avi.",
)
@click.option(
    "-o",
    "--output",
    "output_dir",
    type=click.Path(file_okay=False, resolve_path=True, path_type=Path),
    default=None,
    help="Output directory for compressed files (default: next to each original).",
)
@click.option(
    "-s",
    "--suffix",
    "namer",
    default="compressed",
    show_default=True,
    callback=_to_namer,
    help="Suffix of output file names: clip.mp4 -> clip.<suffix>.mp4.",
)
@click.option(
    "-r",
    "--remove-original",
    is_flag=True,
    help="Delete originals after successful compression (kept if the copy is not smaller).",
)
@click.option(
    "--overwrite",
    is_flag=True,
    help="Replace compressed copies that already exist (default: skip those files).",
)
def main(
    patterns: tuple[str, ...],
    compression: int,
    preset: str,
    output_dir: Path | None,
    namer: OutputNamer,
    remove_original: bool,
    overwrite: bool,
) -> None:
    """Compress the videos in PATTERNS with ffmpeg.

    PATTERNS are files, directories (all videos directly inside) or glob
    patterns. Quote a pattern to let vicompres expand it; ** matches nested
    directories:

    \b
        vicompres clip.mp4 trip/
        vicompres -c 7 'videos/**/*.mov'
        vicompres -c 7 -p veryslow clip.mp4

    Every compressed file is tagged, so running vicompres again skips it.
    """
    selection = select_inputs(patterns)
    if selection.missing:
        raise click.BadParameter(
            "No such file or directory: " + ", ".join(selection.missing),
            param_hint="'PATTERNS...'",
        )

    reporter = ConsoleReporter()
    reporter.input_problems(selection)
    if not selection.files:
        reporter.no_files()
        raise SystemExit(EXIT_FAILED)

    shutdown = ShutdownController(on_request=reporter.shutdown_requested)
    compressor = BatchCompressor(
        CompressionOptions(
            level=compression,
            preset=preset,
            output_dir=output_dir,
            namer=namer,
            remove_original=remove_original,
            overwrite=overwrite,
        ),
        reporter=reporter,
        shutdown=shutdown,
    )

    try:
        shutdown.install()
        report = compressor.run(selection.files)
    except (FFmpegNotFoundError, OutputConflictError) as exc:
        raise click.ClickException(str(exc)) from exc
    except ForcedShutdown as exc:
        reporter.forced_shutdown()
        raise SystemExit(exc.exit_code) from None

    if report.interrupted:
        raise SystemExit(EXIT_INTERRUPTED)
    if report.failed:
        raise SystemExit(EXIT_FAILED)
