# SPDX-License-Identifier: CC0-1.0

"""Offline tests for the sticker upload pipeline.

The module builds its plan from a fixture pack tree on disk and
classifies each file against a fake live wiki; the writes go to
the real publisher with a fake client that records them. The
printed plan lines, the skip and upload lines, and the final
purge line are asserted exactly, in dry-run and apply modes.
"""

import contextlib
import io
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

from core.publisher import Publisher
from pipelines.stickers.uploads import upload_main as upload

SUMMARIES = {
    "file_upload": "Upload sticker",
    "category_create_pack": "Create missing sticker pack category page",
}
DATA = types.SimpleNamespace(
    PACK=17,
    ROWS=[
        ("Aria", 1, 1, None, "kr1.png"),
        ("Bryn", 2, 2, None, None),
    ],
)
ARIA_EN = "Sticker EN Pack 17 Aria 1.png"
ARIA_KR = "Sticker KR Pack 17 Aria 1.png"
BRYN_EN = "Sticker EN Pack 17 Bryn 2.png"
MEMBER_TITLES = ["File:" + ARIA_EN, "File:" + ARIA_KR, "File:" + BRYN_EN]


def _text(region_category, char):
    return (
        "{{Sticker}}\n[[Category:Stickers]]\n"
        f"[[Category:{region_category}]]\n"
        "[[Category:Pack 17 stickers]]"
        f"\n[[Category:{char} images]]"
    )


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

    def upload(self, path, comment=None, text=None, ignore_warnings=None):
        self._wiki.files.add(self.name)
        self._wiki.records.add(self.title)
        self._wiki.pages[self.title] = text
        self._wiki.writes.append(
            ("upload", self.name, path, comment, text)
        )


class FakeRequest:
    def __init__(self, wiki, kwargs):
        self._wiki = wiki
        self._kwargs = kwargs

    def submit(self):
        self._wiki.writes.append(("purge", self._kwargs["titles"]))


class FakeSite:
    def __init__(self, wiki):
        self._wiki = wiki

    def simple_request(self, **kwargs):
        return FakeRequest(self._wiki, kwargs)


class FakeClient:
    def __init__(self, wiki):
        self._wiki = wiki
        self._site = FakeSite(wiki)

    def Site(self):
        return self._site

    def Page(self, site, title):
        return FakePage(self._wiki, title)

    def FilePage(self, site, name):
        return FakeFilePage(self._wiki, name)


class FakeWiki:
    """Page records and files, plus the write log.

    The Aria EN file is already on the wiki; the pack category
    page is missing; every other planned file is new.
    """

    def __init__(self):
        self.pages = {}
        self.records = {"File:" + ARIA_EN}
        self.files = {ARIA_EN}
        self.writes = []

    def live_text(self, title):
        return self.pages.get(title)

    def api_get(self, params):
        if params.get("list") == "categorymembers":
            return {
                "query": {
                    "categorymembers": [
                        {"title": title} for title in MEMBER_TITLES
                    ]
                }
            }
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


class UploadMainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.en1 = base / "pack17" / "en" / "a" / "01.png"
        self.en2 = base / "pack17" / "en" / "b" / "02.png"
        self.kr1 = base / "pack17" / "kr" / "kr1.png"
        for path in (self.en1, self.en2, self.kr1):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"sticker bytes")
        self.base = str(base)

    def run_main(self, wiki, argv, wiki_writes=True):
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
                mock.patch.object(upload, "BASE", self.base),
                mock.patch.object(
                    upload,
                    "load_flags",
                    lambda area: {
                        "switches": {"wiki_writes": wiki_writes}
                    },
                ),
                mock.patch.object(
                    upload, "load_summaries", lambda: SUMMARIES
                ),
                mock.patch.object(upload, "live_text", wiki.live_text),
                mock.patch.object(upload, "api_get", wiki.api_get),
                mock.patch.object(upload, "Publisher", make_publisher),
                mock.patch.object(
                    upload.importlib, "import_module", lambda name: DATA
                ),
                mock.patch.object(upload.sys, "argv", argv),
            ):
                stack.enter_context(patcher)
            with contextlib.redirect_stdout(out):
                upload.main()
        return out.getvalue()

    def test_apply_uploads_new_files_and_purges(self):
        wiki = FakeWiki()
        output = self.run_main(wiki, ["upload_main.py", "17"])
        self.assertEqual(
            output,
            "\n".join(
                [
                    f"{ARIA_EN} <- 01.png",
                    f"{ARIA_KR} <- kr1.png",
                    f"{BRYN_EN} <- 02.png",
                    f"skip (exists): {ARIA_EN}",
                    f"uploaded: {ARIA_KR}",
                    f"uploaded: {BRYN_EN}",
                    "purged 3 pages in Category:Pack 17 stickers "
                    "(batched)",
                    "",
                ]
            ),
        )
        self.assertEqual(
            wiki.writes,
            [
                (
                    "save",
                    "Category:Pack 17 stickers",
                    "{{Catnav|Stickers}}\n[[Category:Stickers]]",
                    "Create missing sticker pack category page",
                ),
                (
                    "upload",
                    ARIA_KR,
                    str(self.kr1),
                    "Upload sticker",
                    _text("Korean stickers", "Aria"),
                ),
                (
                    "upload",
                    BRYN_EN,
                    str(self.en2),
                    "Upload sticker",
                    _text("English stickers", "Bryn"),
                ),
                ("purge", "|".join(MEMBER_TITLES)),
            ],
        )

    def test_dry_run_prints_plan_and_builds_no_publisher(self):
        wiki = FakeWiki()
        with mock.patch.object(upload, "Publisher") as publisher:
            output = self.run_main(
                wiki, ["upload_main.py", "17", "--dry-run"]
            )
        self.assertEqual(
            output,
            "\n".join(
                [
                    f"DRY {ARIA_EN} <- 01.png",
                    f"DRY {ARIA_KR} <- kr1.png",
                    f"DRY {BRYN_EN} <- 02.png",
                    "",
                ]
            ),
        )
        publisher.assert_not_called()
        self.assertEqual(wiki.writes, [])

    def test_upload_switch_off_is_silent(self):
        flags = {
            **upload._FLAGS,
            "switches": {**upload._FLAGS["switches"], "upload": False},
        }
        out = io.StringIO()
        with mock.patch.object(upload, "_FLAGS", flags):
            with contextlib.redirect_stdout(out):
                upload.main()
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
