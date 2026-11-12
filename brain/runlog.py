"""Timed run log: every step of handling one message, with how long it took. The portfolio page shows it."""

import time
from contextlib import contextmanager

from brain.store import Store


class RunLog:
    def __init__(self, store: Store):
        self.store = store

    def start(self, conversation_id: int | None = None) -> int:
        return self.store.new_run(conversation_id)

    @contextmanager
    def step(self, run_id: int, name: str, detail: str = ""):
        """Times the block. A failing block is recorded with ok=False and the error, then re-raised."""
        started = time.perf_counter()
        try:
            yield
        except Exception as exc:
            ms = round((time.perf_counter() - started) * 1000)
            self.store.add_step(run_id, name, f"{detail} — failed: {exc}".strip(" —"), ms, False)
            raise
        ms = round((time.perf_counter() - started) * 1000)
        self.store.add_step(run_id, name, detail, ms, True)
