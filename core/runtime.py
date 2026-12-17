# SPDX-License-Identifier: CC0-1.0

"""Drive the standard run for registry-defined sources.

The runtime loads source definitions, instantiates the connector
for each enabled source's kind, and polls it through a store sink
supplied by the caller. A connector receives only its source
definition and the poll arguments; it never sees the wiki or a
database handle. Records a connector emits are wrapped in
RawRecord values at this boundary, so an invalid record fails
here rather than inside the store.
"""

import datetime
from typing import Protocol

from core import registry
from core.config import load_flags
from core.contracts import RawRecord

_BATCH_SIZE = load_flags("core/common")["runtime_batch_size"]


class Sink(Protocol):
    """The storage surface the runtime is allowed to use."""

    def known_ids(self, source):
        """Return the external IDs already stored for one source."""
        ...

    def load_state(self, source):
        """Return the saved poll state for one source."""
        ...

    def save_state(self, source, state):
        """Save the poll state for one source."""
        ...

    def save_records(self, records):
        """Store one batch of RawRecord values."""
        ...


def _fetched_at():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class Runtime:
    """Poll registry sources through their connectors into a sink."""

    def __init__(self, connectors, sink):
        self._connectors = dict(connectors)
        self._sink = sink

    @staticmethod
    def run_stages(stages):
        """Run stage callables in order, stopping at the first failure."""
        for stage in stages:
            result = stage()
            if result:
                return result
        return 0

    def poll_area(self, area, *, backfill=False, pause_seconds=0.0,
                  page_size=100, max_pages=None, keys=None):
        """Poll every enabled source in one registry area.

        When keys is given, only those sources are polled, in
        registry order; a caller with ordered feed groups polls one
        group at a time. Returns 0, or 1 when any source failed.
        One failing source does not stop the others; its state is
        saved as far as it got, so a later run resumes it.
        """
        sources = registry.load_sources(area, enabled_only=True)
        if keys is not None:
            wanted = set(keys)
            sources = {
                key: definition
                for key, definition in sources.items()
                if key in wanted
            }
        total = 0
        failed = []
        for key, definition in sources.items():
            connector = self._connectors[definition["kind"]]
            state = self._sink.load_state(key)
            if not state:
                state = {"seen_ids": sorted(self._sink.known_ids(key))}
            known = set(state["seen_ids"])
            batch = []

            def on_record(record, _batch=batch, _key=key,
                          _kind=definition["kind"]):
                _batch.append(
                    RawRecord(
                        source=_key,
                        kind=_kind,
                        external_id=record["post_id"],
                        fetched_at=_fetched_at(),
                        payload=record,
                    )
                )
                if len(_batch) >= _BATCH_SIZE:
                    self._sink.save_records(_batch)
                    known.update(
                        item.payload["post_id"] for item in _batch
                    )
                    self._sink.save_state(
                        _key, {"seen_ids": sorted(known)}
                    )
                    _batch.clear()

            next_state = None
            try:
                _, next_state = connector.poll(
                    key,
                    definition,
                    state,
                    backfill=backfill,
                    pause_seconds=pause_seconds,
                    page_size=page_size,
                    max_pages=max_pages,
                    on_record=on_record,
                )
            except RuntimeError as exc:
                # One failing site must not stop the others; its state
                # is saved as far as it got, so a later run resumes it
                failed.append(key)
                print(f"{key}: FAILED: {exc}")
            finally:
                if batch:
                    self._sink.save_records(batch)
                    known.update(
                        item.payload["post_id"] for item in batch
                    )
                    batch.clear()
                self._sink.save_state(key, {"seen_ids": sorted(known)})
            if next_state is not None:
                self._sink.save_state(key, next_state)
            count = len(self._sink.known_ids(key))
            total += count
            print(f"{key}: {count} post(s) stored")
        print(f"dump: {total} post(s) stored across all sources")
        if failed:
            print(f"dump: source(s) failed: {', '.join(failed)}")
            return 1
        return 0
