"""Let a slow answer say what it is doing, so the website can show it live.

The website runs the answer on a separate thread and listens with
``reporting(callback)``. Code that answers questions calls ``report("...")`` at
each step. When nobody is listening (tests, the API, scripts) ``report`` does
nothing, so answers behave exactly as before.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

_listener = threading.local()


def report(step: str) -> None:
    callback = getattr(_listener, "callback", None)
    if callback is None:
        return
    try:
        callback(step)
    except Exception:  # Showing progress must never break an answer.
        pass


@contextmanager
def reporting(callback: Callable[[str], None]) -> Iterator[None]:
    previous = getattr(_listener, "callback", None)
    _listener.callback = callback
    try:
        yield
    finally:
        _listener.callback = previous
