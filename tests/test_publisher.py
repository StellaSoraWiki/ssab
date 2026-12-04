"""Tests for the plan publisher."""

import contextlib
import io
import unittest

from core.contracts import (
    CreateItem,
    EditItem,
    Plan,
    SeriesCreateItem,
    UploadItem,
)
from core.publisher import Publisher, SummaryError

SUMMARIES = {
    "banner_file_upload": "Upload banner cover",
    "banner_page_create": "Create banner page",
    "banner_series_create": "Create banner series page",
    "banner_page_add_next": "Add next banner link",
}
REQUIRED = tuple(SUMMARIES)


class FakePage:
    def __init__(self, log, title):
        self._log = log
        self.title = title
        self.text = None

    def save(self, summary=None):
        self._log.append(("save", self.title, self.text, summary))


class FakeFilePage:
    def __init__(self, log, name):
        self._log = log
        self.name = name

    def upload(self, path, comment=None, text=None, ignore_warnings=None):
        self._log.append(("upload", self.name, path, comment, text))


class FakeClient:
    def __init__(self, log):
        self._log = log

    def Site(self):
        return object()

    def Page(self, site, title):
        return FakePage(self._log, title)

    def FilePage(self, site, name):
        return FakeFilePage(self._log, name)


def sample_plan():
    return Plan(
        uploads=[
            UploadItem(
                file="Banner A.png",
                image_url="https://example.invalid/a.png",
                en_post_id=7,
            )
        ],
        creates=[
            CreateItem(title="A/2026-01-01", banner_key="a", text="page")
        ],
        series_creates=[
            SeriesCreateItem(title="A", text="series", runs=["A/2026-01-01"])
        ],
        link_edits=[
            EditItem(
                title="B/2025-12-01",
                field="next",
                value="A/2026-01-01",
                mode="set",
                summary_key="banner_page_add_next",
            )
        ],
        exceptions=["C/: incomplete"],
        notes=["a note"],
    )


def make_publisher(log, **overrides):
    texts = overrides.pop("texts", {"B/2025-12-01": "old text"})
    kwargs = {
        "file_exists": lambda name: False,
        "page_text": lambda title: texts.get(title),
        "apply_link_edit": lambda text, field, value, mode: "new text",
        "download": lambda url, name: f"/tmp/{name}",
        "verify_series": lambda title, runs: True,
        "client": lambda: FakeClient(log),
        "login": lambda site: log.append(("login",)),
        "sleep": lambda seconds: None,
    }
    kwargs.update(overrides)
    return Publisher(SUMMARIES, REQUIRED, **kwargs)


class PublisherSummaryTest(unittest.TestCase):
    def test_missing_required_key_refuses_to_construct(self):
        summaries = dict(SUMMARIES)
        del summaries["banner_page_create"]
        with self.assertRaises(SummaryError) as caught:
            Publisher(
                summaries,
                REQUIRED,
                file_exists=lambda name: False,
                apply_link_edit=lambda *args: None,
            )
        self.assertEqual(caught.exception.missing, ["banner_page_create"])

    def test_missing_plan_key_refuses_before_login(self):
        log = []
        plan = Plan(
            link_edits=[
                EditItem(
                    title="T",
                    field="prev",
                    value="V",
                    mode="set",
                    summary_key="banner_page_add_prev",
                )
            ]
        )
        publisher = make_publisher(log)
        with self.assertRaises(SummaryError) as caught:
            publisher.apply(plan, {})
        self.assertEqual(
            caught.exception.missing, ["banner_page_add_prev"]
        )
        self.assertEqual(log, [])


class PrintPlanTest(unittest.TestCase):
    def test_print_plan_lines(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            Publisher.print_plan(sample_plan())
        self.assertEqual(
            out.getvalue().splitlines(),
            [
                "plan: 1 upload(s), 1 page(s) to create, "
                "1 series page(s) to create, 1 link edit(s), "
                "1 exception(s)",
                "CREATE A/2026-01-01",
                "CREATE SERIES A",
                "UPLOAD Banner A.png <- https://example.invalid/a.png",
                "EDIT B/2025-12-01: next = [[A/2026-01-01]]",
                "EXCEPTION C/: incomplete",
                "NOTE a note",
            ],
        )


class ApplyTest(unittest.TestCase):
    def test_apply_writes_each_item_with_its_summary(self):
        log = []
        created = []
        publisher = make_publisher(
            log, on_page_created=lambda item: created.append(item.banner_key)
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            done = publisher.apply(sample_plan(), {7: "https://post/7"})
        self.assertEqual(
            done,
            {"uploads": 1, "creates": 1, "series_creates": 1, "link_edits": 1},
        )
        self.assertEqual(created, ["a"])
        self.assertIn(
            (
                "upload",
                "Banner A.png",
                "/tmp/Banner A.png",
                "Upload banner cover",
                "== Summary ==\nRetrieved from https://post/7",
            ),
            log,
        )
        self.assertIn(
            ("save", "A/2026-01-01", "page", "Create banner page"), log
        )
        self.assertIn(
            ("save", "A", "series", "Create banner series page"), log
        )
        self.assertIn(
            ("save", "B/2025-12-01", "new text", "Add next banner link"),
            log,
        )
        lines = out.getvalue().splitlines()
        self.assertIn("UPLOADED Banner A.png", lines)
        self.assertIn("CREATED A/2026-01-01", lines)
        self.assertIn("CREATED SERIES A", lines)
        self.assertIn("VERIFIED A: History lists 1 run(s)", lines)
        self.assertIn("EDITED B/2025-12-01: next = [[A/2026-01-01]]", lines)
        self.assertEqual(
            lines[-1],
            "apply: 1 upload(s), 1 page(s), 1 series page(s), "
            "1 link edit(s)",
        )

    def test_apply_skips_items_that_already_exist(self):
        log = []
        publisher = make_publisher(
            log,
            file_exists=lambda name: True,
            texts={
                "A/2026-01-01": "here",
                "A": "here",
                "B/2025-12-01": "old text",
            },
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            done = publisher.apply(sample_plan(), {7: "https://post/7"})
        self.assertEqual(done["uploads"], 0)
        self.assertEqual(done["creates"], 0)
        self.assertEqual(done["series_creates"], 0)
        self.assertEqual(done["link_edits"], 1)
        lines = out.getvalue().splitlines()
        self.assertIn("SKIP upload, file exists: Banner A.png", lines)
        self.assertIn("SKIP create, page exists: A/2026-01-01", lines)
        self.assertIn("SKIP series create, page exists: A", lines)
        self.assertFalse([entry for entry in log if entry[0] == "upload"])

    def test_apply_skips_missing_and_unchanged_edit_pages(self):
        log = []
        publisher = make_publisher(
            log,
            texts={"B/2025-12-01": "text"},
            apply_link_edit=lambda text, field, value, mode: None,
        )
        plan = Plan(
            link_edits=[
                EditItem(
                    title="Gone",
                    field="next",
                    value="V",
                    mode="set",
                    summary_key="banner_page_add_next",
                ),
                EditItem(
                    title="B/2025-12-01",
                    field="next",
                    value="V",
                    mode="set",
                    summary_key="banner_page_add_next",
                ),
            ]
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            done = publisher.apply(plan, {})
        self.assertEqual(done["link_edits"], 0)
        lines = out.getvalue().splitlines()
        self.assertIn("SKIP edit, page missing: Gone", lines)
        self.assertIn(
            "SKIP edit, nothing to change: B/2025-12-01 next", lines
        )


if __name__ == "__main__":
    unittest.main()
