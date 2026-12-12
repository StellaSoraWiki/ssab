# SPDX-License-Identifier: CC0-1.0

"""Offline tests for the sticker audit apply step.

The step classifies a fixture plan against a fake live wiki and
hands the writes to the real publisher, whose client is a fake
that records every write. The recorded writes, their order, and
the step's summary line are asserted exactly. The gates are
covered too: with the audit switch off the step is silent, and
in dry-run mode it prints its line and builds no publisher.
"""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from core.publisher import Publisher
from pipelines.stickers.audit_fix import step3_apply as apply

SUMMARIES = {
    "category_create_pack": "Create missing sticker pack category page",
    "file_move_rename": "Add Pack to file name",
    "file_add_template": "Add [[Template:Sticker]]",
    "file_add_categories": "Add missing categories",
    "file_add_template_and_categories": (
        "Add [[Template:Sticker]], missing categories"
    ),
}
CAT_TEXT = "{{Catnav|Stickers}}\n[[Category:Stickers]]"
PLAN = {
    "category_creates": [
        {"title": "Category:Pack 99 stickers", "text": CAT_TEXT},
        {"title": "Category:Pack 98 stickers", "text": CAT_TEXT},
    ],
    "moves": [
        {
            "from": "File:Sticker EN Pack 9 A 1.png",
            "to": "File:Sticker EN Pack 9 A 1 Renamed.png",
        },
        {
            "from": "File:Sticker EN Pack 9 B 2.png",
            "to": "File:Sticker EN Pack 9 B 2 Renamed.png",
        },
        {
            "from": "File:Sticker EN Pack 9 C 3.png",
            "to": "File:Sticker EN Pack 9 C 3 Renamed.png",
        },
    ],
    "edits": [
        {
            "file": "File:Sticker EN Pack 9 D 4.png",
            "kind": "both",
            "old": "old D",
            "new": "new D",
            "post_move_title": "File:Sticker EN Pack 9 D 4.png",
        },
        {
            "file": "File:Sticker EN Pack 9 E 5.png",
            "kind": "categories",
            "old": "old E",
            "new": "new E",
            "post_move_title": "File:Sticker EN Pack 9 E 5.png",
        },
        {
            "file": "File:Sticker EN Pack 9 F 6.png",
            "kind": "template",
            "old": "old F",
            "new": "new F",
            "post_move_title": "File:Sticker EN Pack 9 F 6.png",
        },
        {
            "file": "File:Sticker EN Pack 9 A 1.png",
            "kind": "template",
            "old": "old A",
            "new": "new A",
            "post_move_title": "File:Sticker EN Pack 9 A 1 Renamed.png",
        },
    ],
    "report_only": [],
}


class FakePage:
    def __init__(self, wiki, title):
        self._wiki = wiki
        self.title = title
        self._text = wiki.pages.get(title, "")

    @property
    def text(self):
        return self._text

    @text.setter
    def text(self, value):
        self._text = value

    def save(self, summary=None):
        self._wiki.pages[self.title] = self._text
        self._wiki.records.add(self.title)
        self._wiki.writes.append(
            ("save", self.title, self._text, summary)
        )


class FakeFilePage(FakePage):
    def __init__(self, wiki, name):
        super().__init__(wiki, "File:" + name)
        self.name = name

    def exists(self):
        return (
            self.name in self._wiki.files
            or self.title in self._wiki.records
        )

    def move(self, target, reason=None, noredirect=None):
        wiki = self._wiki
        wiki.writes.append(("move", self.name, target, reason, noredirect))
        wiki.files.discard(self.name)
        wiki.files.add(target.split(":", 1)[1])
        if self.title in wiki.pages:
            wiki.pages[target] = wiki.pages.pop(self.title)
        wiki.pages[self.title] = f"#REDIRECT [[{target}]]"
        wiki.records.add(target)


class FakeClient:
    def __init__(self, wiki):
        self._wiki = wiki

    def Site(self):
        return object()

    def Page(self, site, title):
        return FakePage(self._wiki, title)

    def FilePage(self, site, name):
        return FakeFilePage(self._wiki, name)


class FakeWiki:
    """Page texts, page records, and files, plus the write log."""

    def __init__(self):
        self.pages = {
            "Category:Pack 98 stickers": CAT_TEXT,
            "File:Sticker EN Pack 9 A 1.png": "moved A text",
            "File:Sticker EN Pack 9 D 4.png": "old D",
            "File:Sticker EN Pack 9 E 5.png": "new E",
            "File:Sticker EN Pack 9 F 6.png": "changed F",
        }
        self.records = set(self.pages) | {
            "File:Sticker EN Pack 9 B 2.png",
            "File:Sticker EN Pack 9 B 2 Renamed.png",
        }
        self.files = {
            "Sticker EN Pack 9 A 1.png",
            "Sticker EN Pack 9 B 2.png",
        }
        self.writes = []

    def live_text(self, title):
        return self.pages.get(title)

    def api_get(self, params):
        title = params["titles"]
        page = {"title": title}
        if params.get("prop") == "imageinfo":
            if title.split(":", 1)[1] in self.files:
                page["imageinfo"] = [{"size": 1}]
        elif title not in self.records:
            page["missing"] = ""
        return {"query": {"pages": [page]}}

    def client(self):
        return FakeClient(self)


def _flags(audit_apply=True, wiki_writes=True):
    def load_flags(area):
        if area == "sources/stickers":
            return {"switches": {"audit_apply": audit_apply}}
        return {"switches": {"wiki_writes": wiki_writes}}

    return load_flags


class AuditApplyTest(unittest.TestCase):
    def run_step(self, wiki, **flag_kwargs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        plan_path = Path(tmp.name) / "plan.json"
        plan_path.write_text(json.dumps(PLAN), encoding="utf-8")

        def make_publisher(summaries, required, **kwargs):
            kwargs.update(
                client=wiki.client,
                login=lambda site: None,
                sleep=lambda seconds: None,
            )
            return Publisher(summaries, required, **kwargs)

        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for patcher in (
                mock.patch.object(apply, "load_flags", _flags(**flag_kwargs)),
                mock.patch.object(apply, "load_summaries", lambda: SUMMARIES),
                mock.patch.object(apply, "ROOT", Path(tmp.name)),
                mock.patch.object(apply, "live_text", wiki.live_text),
                mock.patch.object(apply, "api_get", wiki.api_get),
                mock.patch.object(apply, "Publisher", make_publisher),
                mock.patch.object(apply.sys, "argv", ["step3_apply.py", "--apply"]),
            ):
                stack.enter_context(patcher)
            with contextlib.redirect_stdout(out):
                apply.main()
        return out.getvalue()

    def test_apply_writes_in_order_and_counts(self):
        wiki = FakeWiki()
        output = self.run_step(wiki)
        self.assertEqual(
            output,
            "step3: {'creates': 1, 'moves': 1, 'edits': 2, "
            "'skipped': 5}\n",
        )
        self.assertEqual(
            wiki.writes,
            [
                (
                    "save",
                    "Category:Pack 99 stickers",
                    CAT_TEXT,
                    "Create missing sticker pack category page",
                ),
                (
                    "move",
                    "Sticker EN Pack 9 A 1.png",
                    "File:Sticker EN Pack 9 A 1 Renamed.png",
                    "Add Pack to file name",
                    False,
                ),
                (
                    "save",
                    "File:Sticker EN Pack 9 D 4.png",
                    "new D",
                    "Add [[Template:Sticker]], missing categories",
                ),
                (
                    "save",
                    "File:Sticker EN Pack 9 A 1 Renamed.png",
                    "new A",
                    "Add [[Template:Sticker]]",
                ),
            ],
        )

    def test_dry_run_gate_prints_and_builds_no_publisher(self):
        wiki = FakeWiki()
        with mock.patch.object(apply, "Publisher") as publisher:
            output = self.run_step(wiki, wiki_writes=False)
        self.assertEqual(
            output,
            "step3: plan only, nothing applied (pass --apply to write)\n",
        )
        publisher.assert_not_called()
        self.assertEqual(wiki.writes, [])

    def test_audit_switch_off_is_silent(self):
        wiki = FakeWiki()
        output = self.run_step(wiki, audit_apply=False)
        self.assertEqual(output, "")
        self.assertEqual(wiki.writes, [])


if __name__ == "__main__":
    unittest.main()
