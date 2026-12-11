# SPDX-License-Identifier: CC0-1.0

"""Tests for the source runtime."""

import contextlib
import io
import unittest
from unittest import mock

from core import runtime
from core.contracts import RawRecord


class MemorySink:
    """In-memory Sink that records every call."""

    def __init__(self):
        self.posts = {}
        self.states = {}
        self.batches = []

    def known_ids(self, source):
        return set(self.posts.get(source, ()))

    def load_state(self, source):
        return dict(self.states.get(source, {}))

    def save_state(self, source, state):
        self.states[source] = dict(state)

    def save_records(self, records):
        self.batches.append(list(records))
        for record in records:
            self.posts.setdefault(record.source, set()).add(
                record.payload["post_id"]
            )


class FakeConnector:
    """Emit a fixed set of post records through on_record."""

    def __init__(self, post_ids):
        self._post_ids = post_ids

    def poll(self, key, definition, state, *, backfill=False,
             pause_seconds=0.0, page_size=100, max_pages=None,
             on_record=None):
        seen = set(state.get("seen_ids", []))
        for post_id in self._post_ids:
            on_record({"source": key, "post_id": post_id})
            seen.add(post_id)
        return [], {"seen_ids": sorted(seen)}


class FailingConnector:
    def poll(self, key, definition, state, **kwargs):
        raise RuntimeError("boom")


def definitions(*keys):
    return {key: {"kind": "fake", "enabled": True} for key in keys}


class PollAreaTest(unittest.TestCase):
    def run_poll(self, connectors, defs, sink):
        out = io.StringIO()
        with mock.patch.object(
            runtime.registry, "load_sources", return_value=defs
        ):
            with contextlib.redirect_stdout(out):
                result = runtime.Runtime(connectors, sink).poll_area("news")
        return result, out.getvalue().splitlines()

    def test_poll_stores_wrapped_records_and_state(self):
        sink = MemorySink()
        result, lines = self.run_poll(
            {"fake": FakeConnector([1, 2])}, definitions("src_a"), sink
        )
        self.assertEqual(result, 0)
        self.assertEqual(sink.posts, {"src_a": {1, 2}})
        self.assertEqual(sink.states["src_a"], {"seen_ids": [1, 2]})
        records = [item for batch in sink.batches for item in batch]
        self.assertTrue(all(isinstance(r, RawRecord) for r in records))
        self.assertEqual([r.external_id for r in records], [1, 2])
        self.assertEqual(records[0].payload["post_id"], 1)
        self.assertIn("src_a: 2 post(s) stored", lines)
        self.assertIn("dump: 2 post(s) stored across all sources", lines)

    def test_poll_flushes_in_batches(self):
        sink = MemorySink()
        result, _ = self.run_poll(
            {"fake": FakeConnector(range(30))}, definitions("src_a"), sink
        )
        self.assertEqual(result, 0)
        self.assertEqual([len(batch) for batch in sink.batches], [25, 5])

    def test_one_failing_source_does_not_stop_the_others(self):
        sink = MemorySink()
        connectors = {"fake": FakeConnector([1]), "bad": FailingConnector()}
        defs = definitions("src_a")
        defs["src_b"] = {"kind": "bad", "enabled": True}
        result, lines = self.run_poll(connectors, defs, sink)
        self.assertEqual(result, 1)
        self.assertEqual(sink.posts, {"src_a": {1}})
        self.assertIn("src_b: FAILED: boom", lines)
        self.assertIn("dump: source(s) failed: src_b", lines)

    def test_poll_keys_limits_the_sources_polled(self):
        sink = MemorySink()
        defs = definitions("src_a", "src_b")
        result, lines = self.run_poll(
            {"fake": FakeConnector([1])}, defs, sink
        )
        self.assertEqual(result, 0)
        self.assertEqual(set(sink.posts), {"src_a", "src_b"})
        sink = MemorySink()
        out = io.StringIO()
        with mock.patch.object(
            runtime.registry, "load_sources", return_value=defs
        ):
            with contextlib.redirect_stdout(out):
                result = runtime.Runtime(
                    {"fake": FakeConnector([1])}, sink
                ).poll_area("news", keys=["src_b"])
        self.assertEqual(result, 0)
        self.assertEqual(sink.posts, {"src_b": {1}})
        self.assertIn("src_b: 1 post(s) stored", out.getvalue().splitlines())

    def test_poll_resumes_from_stored_ids_without_saved_state(self):
        sink = MemorySink()
        sink.posts["src_a"] = {1, 2}
        seen_states = {}

        class CheckingConnector(FakeConnector):
            def poll(self, key, definition, state, **kwargs):
                seen_states[key] = state
                return super().poll(key, definition, state, **kwargs)

        result, _ = self.run_poll(
            {"fake": CheckingConnector([3])}, definitions("src_a"), sink
        )
        self.assertEqual(result, 0)
        self.assertEqual(seen_states["src_a"], {"seen_ids": [1, 2]})


class RunStagesTest(unittest.TestCase):
    def test_runs_in_order_and_stops_at_failure(self):
        calls = []

        def stage(name, result):
            def run():
                calls.append(name)
                return result

            return run

        result = runtime.Runtime.run_stages(
            [stage("a", 0), stage("b", 1), stage("c", 0)]
        )
        self.assertEqual(result, 1)
        self.assertEqual(calls, ["a", "b"])

    def test_all_stages_pass(self):
        result = runtime.Runtime.run_stages([lambda: 0, lambda: 0])
        self.assertEqual(result, 0)


if __name__ == "__main__":
    unittest.main()
