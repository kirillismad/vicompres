# Vicompres

Vicompres is a CLI tool to efficiently compress video files using ffmpeg. It
provides a simple interface for batch-compressing videos with configurable
quality levels.

## Installation

```bash
uv tool install vicompres
```

Or run it without installing:

```bash
uvx vicompres 'videos/*.mp4'
```

With pip: `pip install vicompres`.

**Prerequisite:** [ffmpeg](https://ffmpeg.org/) (with ffprobe) must be
installed and available in your PATH.

## Usage

```bash
vicompres [OPTIONS] PATTERNS...
```

Each pattern is a file, a directory (all videos directly inside it) or a glob
pattern. Quote a pattern to let vicompres expand it itself; `**` matches nested
directories. Hidden files and files with other extensions are left out.

```bash
vicompres clip.mp4 other.mkv        # files
vicompres trip/                     # every video in trip/
vicompres *.mov                     # expanded by the shell
vicompres -c 7 'videos/**/*.mp4'    # expanded by vicompres, recursively
vicompres -r -o small/ 'trip/*'     # write to small/, delete originals
```

Options:

- `-c`, `--compression`: compression level 1-10 (default 5). Higher levels
  produce smaller files at lower quality. Each level maps to a quality setting
  (CRF for H.264, `-q:v` for MPEG-4 in `.avi`) and an audio bitrate.
- `-p`, `--preset`: libx264 speed preset, from `ultrafast` to `veryslow`
  (default `medium`). At the same level a slower preset gives a smaller file of
  about the same quality and takes more time. Not used for `.avi`, which is
  encoded with MPEG-4.
- `-o`, `--output`: directory for the compressed files. By default each copy is
  written next to its original.
- `-s`, `--suffix`: suffix of the output names, `clip.mp4` -> `clip.<suffix>.mp4`
  (default `compressed`).
- `-r`, `--remove-original`: delete each original after it is compressed. If the
  compressed copy is not smaller, the original is kept and the copy is removed.
- `--overwrite`: replace compressed copies that already exist. By default a file
  whose copy already exists is skipped.

Recognising compressed files:

Every file vicompres writes carries a tag in its metadata, for example
`encoded_by=vicompres 0.3.0; level 5`. Files with this tag are skipped, so
running vicompres again over the same files, or over a folder that mixes
originals and compressed copies, does not compress anything twice. The tag
stays with the file when it is renamed, moved or copied. To see it:

```bash
ffprobe -v error -show_entries format_tags=encoded_by clip.compressed.mp4
```

If two files would be written to the same output path (for example
`a/clip.mp4` and `b/clip.mp4` with `-o out`), vicompres stops before
compressing anything.

Supported file extensions:

| Extension | Video codec | Audio codec | Other streams                                 |
| --------- | ----------- | ----------- | --------------------------------------------- |
| `.mp4`    | H.264       | AAC         | first video and audio stream                  |
| `.mov`    | H.264       | AAC         | first video and audio stream                  |
| `.mkv`    | H.264       | AAC         | all audio tracks, subtitles and attachments   |
| `.avi`    | MPEG-4      | MP3         | first video and audio stream                  |

Metadata of the original, including the location and camera tags of iPhone
videos, is copied to the compressed file.

Graceful shutdown:

Press Ctrl+C once to finish the current file and stop before the next one.
Press it again to stop immediately: the file in progress is discarded. A file is
written under its final name only after ffmpeg succeeds, so an interrupted or
failed run never leaves partial output.

Exit codes:

- `0`: all files were compressed or skipped as already compressed.
- `1`: a file failed to compress, no video matched the patterns, output files
  conflict, or ffmpeg is missing.
- `2`: invalid command-line arguments or a path that does not exist.
- `130`: interrupted with Ctrl+C (`143` for SIGTERM, `129` for SIGHUP).

## Development

```bash
uv sync                  # create .venv and install the project in editable mode
uv run vicompres --help  # run the CLI from the source tree
uvx ruff check           # lint (rules are in pyproject.toml)
uvx ruff format          # format
uv build                 # build sdist and wheel into dist/
uv publish               # upload to PyPI
```

The same commands, plus type-checking, smoke tests and releasing, are in
`Taskfile.yml` for [Task](https://taskfile.dev): run `task` to list them.

`python -m vicompres` runs the CLI too; `vicompres --version` prints the
version.

Package layout:

| Module          | Responsibility                                            |
| --------------- | --------------------------------------------------------- |
| `cli.py`        | click command: options, wiring, exit codes                |
| `compressor.py` | `BatchCompressor`: runs a batch, reports to a `Reporter`  |
| `console.py`    | `ConsoleReporter`: terminal output                        |
| `ffmpeg.py`     | `FFmpeg`: builds and runs ffmpeg commands                 |
| `files.py`      | `select_inputs` for patterns, `OutputNamer` for outputs   |
| `marker.py`     | `Marker`: the tag that identifies compressed files        |
| `profiles.py`   | compression levels and per-container codec settings       |
| `shutdown.py`   | `ShutdownController`: graceful and forced stop on signals |

The core does not print anything, so it can be used as a library:

```python
from vicompres import BatchCompressor, CompressionOptions, select_inputs

files = select_inputs(["videos/**/*.mp4"]).files
report = BatchCompressor(CompressionOptions(level=7)).run(files)
print(report.succeeded, report.bytes_saved)
```

## License

MIT
