# SPDX-License-Identifier: CC0-1.0

"""Tests for the plan publisher."""

import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from core.contracts import (
    CreateItem,
    EditItem,
    FileUploadItem,
    MoveItem,
    PageCreateItem,
    PageEditItem,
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


POSTS_SUMMARIES = {
    "post_upload": "Upload post",
    "post_add_template_and_source": "Add template, source",
    "page_add_post": "Add post",
    "page_add_links": "Add missing links",
}


class PostsFakeRequest:
    def __init__(self, log, kwargs):
        self._log = log
        self._kwargs = kwargs

    def submit(self):
        self._log.append(("purge", self._kwargs["titles"]))


class PostsFakeSite:
    def __init__(self, log):
        self._log = log

    def simple_request(self, **kwargs):
        return PostsFakeRequest(self._log, kwargs)


class PostsFakePage:
    def __init__(self, log, title, text=""):
        self._log = log
        self.title = title
        self.text = text

    def save(self, summary=None):
        self._log.append(("save", self.title, self.text, summary))


class PostsFakeFilePage(PostsFakePage):
    upload_error = None

    def upload(self, path, comment=None, text=None, ignore_warnings=None):
        if self.upload_error is not None:
            raise self.upload_error
        self._log.append(("upload", self.title, path, comment, text))


class PostsFakeClient:
    def __init__(self, log, page_texts=None, upload_error=None):
        self._log = log
        self._site = PostsFakeSite(log)
        self._page_texts = page_texts or {}
        self._upload_error = upload_error

    def Site(self):
        return self._site

    def Page(self, site, title):
        return PostsFakePage(
            self._log, title, self._page_texts.get(title, "")
        )

    def FilePage(self, site, name):
        page = PostsFakeFilePage(self._log, name)
        page.upload_error = self._upload_error
        return page


def upload_item(name="A EN.png", **overrides):
    values = {
        "file": name,
        "source_url": "https://example.invalid/a.png",
        "text": "{{Sticker}}\n\n== Summary ==\nRetrieved from x",
    }
    values.update(overrides)
    return FileUploadItem(**values)


def edit_item(**overrides):
    values = {
        "title": "Social Media Posts",
        "text": "new text",
        "base_text": "old text",
        "summary_key": "page_add_post",
        "tag": "add 1 row(s)",
    }
    values.update(overrides)
    return PageEditItem(**values)


class PostsPublisherTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = str(Path(self._tmp.name) / "download")
        Path(self.path).write_bytes(b"image bytes")

    def make_publisher(self, log, exceptions, **overrides):
        summaries = overrides.pop("summaries", POSTS_SUMMARIES)
        kwargs = {
            "file_exists": lambda name: False,
            "apply_link_edit": lambda *args: None,
            "page_text": lambda title: None,
            "download": lambda url, name: self.path,
            "client": lambda: PostsFakeClient(log),
            "login": lambda site: None,
            "on_exception": lambda kind, detail: exceptions.append(
                (kind, detail)
            ),
            "log": lambda message: None,
        }
        kwargs.update(overrides)
        return Publisher(summaries, (), **kwargs)

    def test_upload_success(self):
        log, exceptions = [], []
        publisher = self.make_publisher(log, exceptions)
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "uploaded"})
        self.assertEqual(
            log,
            [
                (
                    "upload",
                    "A EN.png",
                    self.path,
                    "Upload post",
                    upload_item().text,
                )
            ],
        )
        self.assertEqual(publisher.touched, ["File:A EN.png"])
        self.assertEqual(exceptions, [])

    def test_upload_already_done(self):
        log, exceptions = [], []
        publisher = self.make_publisher(
            log,
            exceptions,
            page_text=lambda title: upload_item().text,
        )
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "already"})
        self.assertEqual(log, [])

    def test_upload_conflict_is_not_touched(self):
        log, exceptions = [], []
        publisher = self.make_publisher(
            log, exceptions, page_text=lambda title: "other text"
        )
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "problem"})
        self.assertEqual([kind for kind, _ in exceptions], ["upload_conflict"])
        self.assertEqual(log, [])

    def test_existing_file_gets_its_text_written(self):
        log, exceptions = [], []
        publisher = self.make_publisher(
            log, exceptions, file_exists=lambda name: True
        )
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "standardized"})
        self.assertEqual(
            log,
            [("save", "A EN.png", upload_item().text, "Add template, source")],
        )
        self.assertEqual(publisher.touched, ["File:A EN.png"])

    def test_upload_race_falls_back_to_writing_the_text(self):
        log, exceptions = [], []
        exists = iter([False, True])
        publisher = self.make_publisher(
            log,
            exceptions,
            file_exists=lambda name: next(exists),
            client=lambda: PostsFakeClient(
                log, upload_error=Exception("fileexists-no-change: dup")
            ),
        )
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "standardized"})
        self.assertEqual(exceptions, [])

    def test_dry_run_uploads_write_nothing(self):
        log, exceptions = [], []

        def no_client():
            raise AssertionError("client built in dry-run mode")

        publisher = self.make_publisher(
            log, exceptions, dry_run=True, client=no_client
        )
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "dry-run"})
        publisher = self.make_publisher(
            log,
            exceptions,
            dry_run=True,
            client=no_client,
            file_exists=lambda name: True,
        )
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "dry-run"})
        self.assertEqual(log, [])

    def test_missing_upload_summary_stops_only_that_item(self):
        log, exceptions = [], []
        summaries = dict(POSTS_SUMMARIES)
        del summaries["post_upload"]
        publisher = self.make_publisher(log, exceptions, summaries=summaries)
        statuses = publisher.apply_file_uploads([upload_item()])
        self.assertEqual(statuses, {"A EN.png": "problem"})
        self.assertEqual(
            exceptions,
            [
                (
                    "missing_summary",
                    "post_upload missing; upload of A EN.png stopped",
                )
            ],
        )
        self.assertEqual(log, [])

    def test_page_edit_success(self):
        log, exceptions = [], []
        publisher = self.make_publisher(
            log,
            exceptions,
            client=lambda: PostsFakeClient(
                log, page_texts={"Social Media Posts": "old text"}
            ),
        )
        results = publisher.apply_page_edits([edit_item()])
        self.assertEqual(results, [True])
        self.assertEqual(
            log,
            [("save", "Social Media Posts", "new text", "Add post")],
        )
        self.assertEqual(publisher.touched, ["Social Media Posts"])

    def test_page_edit_aborts_when_the_page_changed(self):
        log, exceptions = [], []
        publisher = self.make_publisher(
            log,
            exceptions,
            client=lambda: PostsFakeClient(
                log, page_texts={"Social Media Posts": "someone else"}
            ),
        )
        results = publisher.apply_page_edits([edit_item()])
        self.assertEqual(results, [False])
        self.assertEqual([kind for kind, _ in exceptions], ["page_changed"])
        self.assertEqual(log, [])

    def test_page_edit_missing_summary_stops_even_in_dry_run(self):
        log, exceptions = [], []
        summaries = {
            k: v for k, v in POSTS_SUMMARIES.items() if k != "page_add_links"
        }
        publisher = self.make_publisher(
            log, exceptions, dry_run=True, summaries=summaries
        )
        item = edit_item(summary_key="page_add_links")
        results = publisher.apply_page_edits([item])
        self.assertEqual(results, [False])
        self.assertEqual(
            exceptions,
            [
                (
                    "missing_summary",
                    "page_add_links missing or unfilled; "
                    "add 1 row(s) stopped",
                )
            ],
        )

    def test_page_edit_templated_summary_renders_from_args(self):
        log, exceptions = [], []
        summaries = dict(POSTS_SUMMARIES)
        summaries["page_add_post"] = "Add {name} post to {category}"
        publisher = self.make_publisher(
            log,
            exceptions,
            summaries=summaries,
            client=lambda: PostsFakeClient(
                log, page_texts={"Social Media Posts": "old text"}
            ),
        )
        item = edit_item(
            summary_args=(
                ("name", "Trekkers' House"),
                ("category", "Nova Expedition Files"),
            )
        )
        results = publisher.apply_page_edits([item])
        self.assertEqual(results, [True])
        self.assertEqual(
            log,
            [
                (
                    "save",
                    "Social Media Posts",
                    "new text",
                    "Add Trekkers' House post to Nova Expedition Files",
                )
            ],
        )
        self.assertEqual(exceptions, [])

    def test_page_edit_unfilled_template_stops(self):
        log, exceptions = [], []
        summaries = dict(POSTS_SUMMARIES)
        summaries["page_add_post"] = "Add {name} post to {category}"
        publisher = self.make_publisher(
            log, exceptions, dry_run=True, summaries=summaries
        )
        results = publisher.apply_page_edits([edit_item()])
        self.assertEqual(results, [False])
        self.assertEqual(
            [kind for kind, _ in exceptions], ["missing_summary"]
        )
        self.assertEqual(log, [])

    def test_page_edit_dry_run(self):
        log, exceptions = [], []

        def no_client():
            raise AssertionError("client built in dry-run mode")

        publisher = self.make_publisher(
            log, exceptions, dry_run=True, client=no_client
        )
        self.assertEqual(publisher.apply_page_edits([edit_item()]), [True])
        self.assertEqual(log, [])

    def test_purge_covers_touched_titles_once(self):
        log, exceptions = [], []
        publisher = self.make_publisher(
            log,
            exceptions,
            client=lambda: PostsFakeClient(
                log, page_texts={"Social Media Posts": "old text"}
            ),
        )
        publisher.apply_file_uploads([upload_item()])
        publisher.apply_page_edits([edit_item()])
        log.clear()
        publisher.purge()
        self.assertEqual(
            log, [("purge", "File:A EN.png|Social Media Posts")]
        )

    def test_purge_is_a_no_op_in_dry_run(self):
        log, exceptions = [], []
        publisher = self.make_publisher(log, exceptions, dry_run=True)
        publisher.apply_file_uploads([upload_item()])
        publisher.purge()
        self.assertEqual(log, [])


CREATE_SUMMARIES = {
    "category_create_pack": "Create missing sticker pack category page",
}


def create_item(**overrides):
    values = {
        "title": "Category:Pack 17 stickers",
        "text": "{{Catnav|Stickers}}\n[[Category:Stickers]]",
        "summary_key": "category_create_pack",
        "tag": "create Category:Pack 17 stickers",
    }
    values.update(overrides)
    return PageCreateItem(**values)


class PageCreatePublisherTest(unittest.TestCase):
    def make_publisher(self, log, exceptions, **overrides):
        summaries = overrides.pop("summaries", CREATE_SUMMARIES)
        kwargs = {
            "file_exists": lambda name: False,
            "apply_link_edit": lambda *args: None,
            "page_text": lambda title: None,
            "download": lambda url, name: "/tmp/x",
            "client": lambda: PostsFakeClient(log),
            "login": lambda site: None,
            "on_exception": lambda kind, detail: exceptions.append(
                (kind, detail)
            ),
            "log": lambda message: None,
        }
        kwargs.update(overrides)
        return Publisher(summaries, (), **kwargs)

    def test_create_success(self):
        log, exceptions = [], []
        publisher = self.make_publisher(log, exceptions)
        results = publisher.apply_page_creates([create_item()])
        self.assertEqual(results, [True])
        self.assertEqual(
            log,
            [
                (
                    "save",
                    "Category:Pack 17 stickers",
                    create_item().text,
                    "Create missing sticker pack category page",
                )
            ],
        )
        self.assertEqual(publisher.touched, ["Category:Pack 17 stickers"])
        self.assertEqual(exceptions, [])

    def test_create_missing_summary_stops_even_in_dry_run(self):
        log, exceptions = [], []
        publisher = self.make_publisher(
            log, exceptions, dry_run=True, summaries={}
        )
        results = publisher.apply_page_creates([create_item()])
        self.assertEqual(results, [False])
        self.assertEqual(
            exceptions,
            [
                (
                    "missing_summary",
                    "category_create_pack missing; "
                    "create Category:Pack 17 stickers stopped",
                )
            ],
        )
        self.assertEqual(log, [])

    def test_create_dry_run_writes_nothing(self):
        log, exceptions = [], []

        def no_client():
            raise AssertionError("client built in dry-run mode")

        publisher = self.make_publisher(
            log, exceptions, dry_run=True, client=no_client
        )
        self.assertEqual(publisher.apply_page_creates([create_item()]), [True])
        self.assertEqual(log, [])

    def test_purge_titles_purges_the_given_titles_once(self):
        log, exceptions = [], []
        publisher = self.make_publisher(log, exceptions)
        publisher.purge_titles(["A", "B", "A"])
        self.assertEqual(log, [("purge", "A|B")])
        self.assertEqual(exceptions, [])


MOVE_SUMMARIES = {"file_move_series": "Add series to file name"}


class MoveFakeFilePage:
    def __init__(self, log, existing, name):
        self._log = log
        self._existing = existing
        self.name = name

    def exists(self):
        return self.name in self._existing

    def move(self, target, reason=None, noredirect=None):
        self._log.append(("move", self.name, target, reason, noredirect))
        self._existing.discard(self.name)
        self._existing.add(target.removeprefix("File:"))


class MoveFakeClient:
    def __init__(self, log, existing):
        self._log = log
        self._existing = existing

    def Site(self):
        return object()

    def FilePage(self, site, name):
        return MoveFakeFilePage(self._log, self._existing, name)


class MovePublisherTest(unittest.TestCase):
    def make_publisher(self, log, exceptions, texts, existing, **overrides):
        kwargs = {
            "file_exists": lambda name: name in existing,
            "apply_link_edit": lambda *args: None,
            "page_text": lambda title: texts.get(title),
            "download": lambda url, name: "/tmp/x",
            "client": lambda: MoveFakeClient(log, existing),
            "login": lambda site: None,
            "sleep": lambda seconds: log.append(("sleep", seconds)),
            "on_exception": lambda kind, detail: exceptions.append(
                (kind, detail)
            ),
            "log": lambda message: None,
        }
        kwargs.update(overrides)
        return Publisher(MOVE_SUMMARIES, (), **kwargs)

    def test_move_success_paces_after_the_first_attempt(self):
        log, exceptions = [], []
        texts = {"File:A EN.png": "text", "File:B EN.png": "text"}
        existing = {"A EN.png", "B EN.png"}
        publisher = self.make_publisher(log, exceptions, texts, existing)
        items = [
            MoveItem(from_file="A EN.png", to_file="A2 EN.png"),
            MoveItem(from_file="B EN.png", to_file="B2 EN.png"),
        ]
        statuses = publisher.apply_file_moves(items, pace_seconds=8.0)
        self.assertEqual(statuses, ["moved", "moved"])
        self.assertEqual(
            log,
            [
                ("move", "A EN.png", "File:A2 EN.png",
                 "Add series to file name", False),
                ("sleep", 8.0),
                ("move", "B EN.png", "File:B2 EN.png",
                 "Add series to file name", False),
            ],
        )
        self.assertEqual(
            publisher.touched,
            ["File:A EN.png", "File:A2 EN.png",
             "File:B EN.png", "File:B2 EN.png"],
        )
        self.assertEqual(exceptions, [])

    def test_move_already_done_from_redirect_text(self):
        log, exceptions = [], []
        texts = {
            "File:A EN.png": "#REDIRECT [[File:A2 EN.png]]",
            "File:A2 EN.png": "text",
        }
        publisher = self.make_publisher(log, exceptions, texts, set())
        statuses = publisher.apply_file_moves(
            [MoveItem(from_file="A EN.png", to_file="A2 EN.png")]
        )
        self.assertEqual(statuses, ["already"])
        self.assertEqual(log, [])
        self.assertEqual(exceptions, [])

    def test_move_dry_run_states(self):
        log, exceptions = [], []

        def no_client():
            raise AssertionError("client built in dry-run mode")

        texts = {"File:A EN.png": "text"}
        publisher = self.make_publisher(
            log, exceptions, texts, set(), dry_run=True, client=no_client
        )
        items = [
            MoveItem(from_file="A EN.png", to_file="A2 EN.png"),
            MoveItem(from_file="C EN.png", to_file="C2 EN.png"),
        ]
        statuses = publisher.apply_file_moves(items)
        self.assertEqual(statuses, ["would-move", "problem"])
        self.assertEqual([kind for kind, _ in exceptions], ["move_state"])
        self.assertIn("src=False dst=False", exceptions[0][1])

    def test_move_unexpected_exists_state_is_a_problem(self):
        log, exceptions = [], []
        texts = {"File:A EN.png": "text", "File:A2 EN.png": "other"}
        existing = {"A EN.png", "A2 EN.png"}
        publisher = self.make_publisher(log, exceptions, texts, existing)
        statuses = publisher.apply_file_moves(
            [MoveItem(from_file="A EN.png", to_file="A2 EN.png")]
        )
        self.assertEqual(statuses, ["problem"])
        self.assertEqual([kind for kind, _ in exceptions], ["move_state"])
        self.assertEqual(log, [])


if __name__ == "__main__":
    unittest.main()
