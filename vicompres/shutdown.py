"""Graceful and forced shutdown on signals."""

from __future__ import annotations

import signal
from collections.abc import Callable
from types import FrameType


class ForcedShutdown(BaseException):
    """Raised from a signal handler to stop the run at once.

    It derives from BaseException, like KeyboardInterrupt, so that
    ``except Exception`` blocks do not swallow it. While it propagates,
    subprocess.run kills the running ffmpeg.
    """

    def __init__(self, signum: int) -> None:
        super().__init__(signal.Signals(signum).name)
        self.signum = signum

    @property
    def exit_code(self) -> int:
        """Exit status a shell reports for a process killed by the signal."""
        return 128 + self.signum


class ShutdownController:
    """Turns signals into stop requests.

    The first Ctrl+C asks to stop after the current file; a second one, or
    SIGTERM/SIGHUP (kill, closed terminal), raises ForcedShutdown.
    """

    def __init__(self, on_request: Callable[[], None] | None = None) -> None:
        self._requested = False
        self._on_request = on_request

    @property
    def requested(self) -> bool:
        """True once a graceful stop has been requested."""
        return self._requested

    def install(self) -> None:
        """Register the signal handlers for this process."""
        signal.signal(signal.SIGINT, self._handle_interrupt)
        signal.signal(signal.SIGTERM, self._handle_terminate)
        if hasattr(signal, "SIGHUP"):  # not available on Windows
            signal.signal(signal.SIGHUP, self._handle_terminate)

    def _handle_interrupt(self, signum: int, frame: FrameType | None) -> None:
        if self._requested:
            raise ForcedShutdown(signum)
        self._requested = True
        if self._on_request is not None:
            self._on_request()

    def _handle_terminate(self, signum: int, frame: FrameType | None) -> None:
        raise ForcedShutdown(signum)
