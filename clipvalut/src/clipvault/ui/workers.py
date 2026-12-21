"""Background work without freezing the UI.

run_task     : I/O or C-extension work in a pool thread, with progress and cancel.
run_process  : CPU-bound pure-Python work in a separate process (the GIL blocks threads).
BatchBuffer  : coalesce high-rate worker output into periodic UI-thread batches.

Callbacks always run on the UI thread. Pass owner=<widget> so a callback is skipped
if that widget was destroyed before the result arrived.
"""

from __future__ import annotations

import logging
import multiprocessing
import os
import threading
import traceback
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any, Callable

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTimer, pyqtSignal

log = logging.getLogger(__name__)


class Cancelled(Exception):
    """Raised inside a task by ctx.check() once cancellation was requested."""


class TaskContext:
    """Passed to the task function: report progress, poll for cancellation."""

    def __init__(self, handle: "TaskHandle"):
        self._handle = handle

    @property
    def cancelled(self) -> bool:
        return self._handle._event.is_set()

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled()

    def progress(self, fraction: float, message: str = "") -> None:
        self._handle.progress.emit(float(fraction), message)


class TaskHandle(QObject):
    """Returned by run_task. Signals are delivered on the UI thread."""

    progress = pyqtSignal(float, str)
    result = pyqtSignal(object)
    error = pyqtSignal(str)
    done = pyqtSignal()  # always last, success, error or cancel

    def __init__(self) -> None:
        super().__init__()
        self._event = threading.Event()
        self._runnable: QRunnable | None = None

    def cancel(self) -> None:
        """Cooperative: the task stops at its next ctx.check()."""
        self._event.set()


class _Runnable(QRunnable):
    def __init__(self, fn: Callable[[TaskContext], Any], handle: TaskHandle):
        super().__init__()
        self.setAutoDelete(False)
        self._fn = fn
        self._handle = handle

    def run(self) -> None:
        ctx = TaskContext(self._handle)
        try:
            value = self._fn(ctx)
        except Cancelled:
            pass
        except Exception as exc:  # noqa: BLE001 - boundary between worker and UI
            log.error("task failed:\n%s", traceback.format_exc())
            self._handle.error.emit(f"{type(exc).__name__}: {exc}")
        else:
            if not ctx.cancelled:
                self._handle.result.emit(value)
        finally:
            self._handle.done.emit()


_pool: QThreadPool | None = None
_active: set[TaskHandle] = set()
_process_pool: ProcessPoolExecutor | None = None


def _guard(owner: QObject | None, callback: Callable | None):
    if callback is None:
        return None
    if owner is None:
        return callback

    def wrapper(*args):
        if not sip.isdeleted(owner):
            callback(*args)

    return wrapper


def run_task(fn: Callable[[TaskContext], Any], *, on_result=None, on_error=None, on_progress=None,
             on_done=None, owner: QObject | None = None) -> TaskHandle:
    """Run fn(ctx) on a pool thread. Returns a handle with cancel()."""
    global _pool
    if _pool is None:
        _pool = QThreadPool()
    handle = TaskHandle()
    for signal, cb in ((handle.result, on_result), (handle.error, on_error),
                       (handle.progress, on_progress), (handle.done, on_done)):
        wrapped = _guard(owner, cb)
        if wrapped is not None:
            signal.connect(wrapped)
    handle.done.connect(lambda h=handle: _active.discard(h))
    _active.add(handle)
    handle._runnable = _Runnable(fn, handle)
    _pool.start(handle._runnable)
    return handle


def run_process(fn: Callable, *args, on_result=None, on_error=None, on_done=None,
                owner: QObject | None = None) -> TaskHandle:
    """Run a top-level, picklable fn(*args) in another process. No progress reporting.
    Cancel only prevents work that has not started. Guard main.py with __main__ on Windows."""

    def waiter(ctx: TaskContext):
        global _process_pool
        if _process_pool is None:
            _process_pool = ProcessPoolExecutor(
                max_workers=max(1, (os.cpu_count() or 2) - 1),
                mp_context=multiprocessing.get_context("spawn"),  # never fork a process that runs Qt threads
            )
        future = _process_pool.submit(fn, *args)
        while True:
            try:
                return future.result(timeout=0.1)
            except FutureTimeout:
                if ctx.cancelled:
                    future.cancel()
                    raise Cancelled()

    return run_task(waiter, on_result=on_result, on_error=on_error, on_done=on_done, owner=owner)


def cancel_all() -> None:
    for handle in list(_active):
        handle.cancel()


def shutdown(timeout_ms: int = 3000) -> None:
    """Cancel everything and wait briefly. Connect to QApplication.aboutToQuit via install()."""
    global _process_pool
    cancel_all()
    if _pool is not None:
        _pool.waitForDone(timeout_ms)
    if _process_pool is not None:
        _process_pool.shutdown(wait=False, cancel_futures=True)
        _process_pool = None


def install(app) -> None:
    """Make sure tasks are cancelled and joined when the application quits."""
    app.aboutToQuit.connect(shutdown)


class BatchBuffer(QObject):
    """Thread-safe collector. Workers call push() at any rate; the UI receives `flushed`
    with a list every interval_ms. Keeps a 10k events/s stream from flooding the event loop."""

    flushed = pyqtSignal(list)

    def __init__(self, interval_ms: int = 100, parent: QObject | None = None):
        super().__init__(parent)
        self._items: list[Any] = []
        self._lock = threading.Lock()
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.flush)
        self._timer.start()

    def push(self, item: Any) -> None:
        with self._lock:
            self._items.append(item)

    def flush(self) -> None:
        with self._lock:
            items, self._items = self._items, []
        if items:
            self.flushed.emit(items)
