"""Smoke test for a built distribution: run it against an installed wheel or sdist.

Needs neither ffmpeg nor the source tree:

    uv run --isolated --no-project --with dist/*.whl tests/smoke_test.py
"""

import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import vicompres
from vicompres import CompressionOptions, Marker, OutputNamer

assert vicompres.__version__ == version("vicompres"), vicompres.__version__

marker = Marker.current(level=5)
assert Marker.from_tags(marker.to_tags()) == marker
assert CompressionOptions(level=10).profile.crf > CompressionOptions(level=1).profile.crf
assert OutputNamer("small").target_for(Path("a/clip.mp4")).name == "clip.small.mp4"

cli = subprocess.run(
    [sys.executable, "-m", "vicompres", "--version"], capture_output=True, text=True, check=True
)
assert cli.stdout.strip() == f"vicompres, version {vicompres.__version__}", cli.stdout

print(f"vicompres {vicompres.__version__}: smoke test passed")
