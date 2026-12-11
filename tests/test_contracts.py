# SPDX-License-Identifier: CC0-1.0

"""Tests for the layer-boundary contracts."""

import unittest

from core.contracts import (
    CreateItem,
    DomainRecord,
    EditItem,
    FileUploadItem,
    MoveItem,
    PageCreateItem,
    PageEditItem,
    Plan,
    RawRecord,
    SeriesCreateItem,
    UploadItem,
)

FETCHED_AT = "2026-01-01T00:00:00+00:00"


def raw_record(**overrides):
    values = {
        "source": "news_global",
        "kind": "official_news",
        "external_id": 42,
        "fetched_at": FETCHED_AT,
        "payload": {"post_id": 42},
    }
    values.update(overrides)
    return RawRecord(**values)


class RawRecordTest(unittest.TestCase):
    def test_valid(self):
        record = raw_record()
        self.assertEqual(record.payload["post_id"], 42)

    def test_empty_source_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "RawRecord.source"):
            raw_record(source="")

    def test_empty_kind_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "RawRecord.kind"):
            raw_record(kind="")

    def test_missing_external_id_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "RawRecord.external_id"):
            raw_record(external_id=None)

    def test_bad_timestamp_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "RawRecord.fetched_at"):
            raw_record(fetched_at="not a timestamp")

    def test_non_mapping_payload_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "RawRecord.payload"):
            raw_record(payload=[("post_id", 42)])

    def test_frozen(self):
        record = raw_record()
        with self.assertRaises(Exception):
            record.source = "other"


class DomainRecordTest(unittest.TestCase):
    def test_valid(self):
        record = DomainRecord(kind="banner", key="k", fields={"name": "N"})
        self.assertEqual(record.fields["name"], "N")

    def test_empty_key_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "DomainRecord.key"):
            DomainRecord(kind="banner", key="", fields={})

    def test_non_mapping_fields_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "DomainRecord.fields"):
            DomainRecord(kind="banner", key="k", fields=[])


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
            CreateItem(title="A/2026-01-01", banner_key="a", text="text")
        ],
        series_creates=[
            SeriesCreateItem(
                title="A", text="series text", runs=["A/2026-01-01"]
            )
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


class PlanTest(unittest.TestCase):
    def test_sequences_become_tuples(self):
        plan = sample_plan()
        self.assertIsInstance(plan.uploads, tuple)
        self.assertIsInstance(plan.series_creates[0].runs, tuple)

    def test_wrong_item_type_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "Plan.uploads"):
            Plan(uploads=[{"file": "x"}])

    def test_round_trip_through_dict(self):
        plan = sample_plan()
        self.assertEqual(Plan.from_dict(plan.to_dict()), plan)

    def test_dict_shape_matches_the_saved_plan_file(self):
        data = sample_plan().to_dict()
        self.assertEqual(
            list(data),
            [
                "uploads",
                "creates",
                "link_edits",
                "exceptions",
                "notes",
                "series_creates",
                "file_uploads",
                "page_edits",
                "moves",
                "page_creates",
            ],
        )
        self.assertEqual(
            list(data["uploads"][0]), ["file", "image_url", "en_post_id"]
        )
        self.assertEqual(
            list(data["creates"][0]), ["title", "banner_key", "text"]
        )
        self.assertEqual(
            list(data["link_edits"][0]),
            ["title", "field", "value", "mode", "summary_key"],
        )
        self.assertEqual(
            list(data["series_creates"][0]), ["title", "text", "runs"]
        )

    def test_unknown_dict_field_fails(self):
        with self.assertRaisesRegex(ValueError, "Plan: unknown field"):
            Plan.from_dict({"bogus": []})

    def test_summary_keys(self):
        self.assertEqual(
            sample_plan().summary_keys(),
            [
                "banner_file_upload",
                "banner_page_create",
                "banner_series_create",
                "banner_page_add_next",
            ],
        )

    def test_empty_plan_needs_no_summaries(self):
        self.assertEqual(Plan().summary_keys(), [])


class PostsItemsTest(unittest.TestCase):
    def posts_plan(self):
        return Plan(
            file_uploads=[
                FileUploadItem(
                    file="Nova Manga A EN.png",
                    source_url="https://example.invalid/a.png",
                    text="{{Sticker}}\n\n== Summary ==\nRetrieved from x",
                )
            ],
            page_edits=[
                PageEditItem(
                    title="Social Media Posts",
                    text="new text",
                    base_text="old text",
                    summary_key="page_add_post",
                    tag="add 1 row(s)",
                )
            ],
        )

    def test_round_trip_through_dict(self):
        plan = self.posts_plan()
        self.assertEqual(Plan.from_dict(plan.to_dict()), plan)

    def test_item_dict_shapes(self):
        data = self.posts_plan().to_dict()
        self.assertEqual(
            list(data["file_uploads"][0]),
            [
                "file",
                "source_url",
                "text",
                "summary_key",
                "exists_summary_key",
            ],
        )
        self.assertEqual(
            list(data["page_edits"][0]),
            ["title", "text", "base_text", "summary_key", "tag"],
        )

    def test_page_edit_summary_args_round_trip(self):
        item = PageEditItem(
            title="Social Media Posts",
            text="new text",
            base_text="old text",
            summary_key="page_add_post",
            tag="add 1 row(s)",
            summary_args=(("name", "X"), ("category", "Y")),
        )
        self.assertEqual(PageEditItem.from_dict(item.to_dict()), item)
        self.assertEqual(
            item.to_dict()["summary_args"], {"name": "X", "category": "Y"}
        )
        plain = PageEditItem.from_dict(
            {
                "title": "T",
                "text": "new",
                "base_text": "old",
                "summary_key": "page_add_post",
                "tag": "add 1 row(s)",
            }
        )
        self.assertEqual(plain.summary_args, ())
        self.assertNotIn("summary_args", plain.to_dict())

    def test_summary_keys_cover_both_upload_summaries(self):
        self.assertEqual(
            self.posts_plan().summary_keys(),
            [
                "post_upload",
                "post_add_template_and_source",
                "page_add_post",
            ],
        )

    def test_upload_defaults_match_the_posts_summaries(self):
        item = FileUploadItem(file="F.png", source_url="https://x", text="t")
        self.assertEqual(item.summary_key, "post_upload")
        self.assertEqual(
            item.exists_summary_key, "post_add_template_and_source"
        )
        restored = FileUploadItem.from_dict(
            {"file": "F.png", "source_url": "https://x", "text": "t"}
        )
        self.assertEqual(restored, item)

    def test_wrong_item_type_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "Plan.file_uploads"):
            Plan(file_uploads=[{"file": "x"}])
        with self.assertRaisesRegex(ValueError, "Plan.page_edits"):
            Plan(page_edits=[{"title": "x"}])

    def test_empty_file_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "FileUploadItem.file"):
            FileUploadItem(file="", source_url="https://x", text="t")

    def test_empty_tag_names_the_field(self):
        with self.assertRaisesRegex(ValueError, "PageEditItem.tag"):
            PageEditItem(
                title="T",
                text="new",
                base_text="old",
                summary_key="page_add_post",
                tag="",
            )

    def test_move_item_round_trip_and_summary_key(self):
        plan = Plan(
            moves=[
                MoveItem(from_file="A.png", to_file="A EN.png"),
                MoveItem(
                    from_file="B.png",
                    to_file="B EN.png",
                    summary_key="file_move_series",
                ),
            ]
        )
        self.assertEqual(Plan.from_dict(plan.to_dict()), plan)
        self.assertEqual(
            list(plan.to_dict()["moves"][0]),
            ["from_file", "to_file", "summary_key"],
        )
        self.assertEqual(plan.summary_keys(), ["file_move_series"])
        with self.assertRaisesRegex(ValueError, "MoveItem.to_file"):
            MoveItem(from_file="A.png", to_file="")

    def test_page_create_item_round_trip_and_summary_key(self):
        item = PageCreateItem(
            title="Category:Pack 17 stickers",
            text="{{Catnav|Stickers}}\n[[Category:Stickers]]",
            summary_key="category_create_pack",
            tag="create Category:Pack 17 stickers",
        )
        plan = Plan(page_creates=[item])
        self.assertEqual(Plan.from_dict(plan.to_dict()), plan)
        self.assertEqual(
            list(plan.to_dict()["page_creates"][0]),
            ["title", "text", "summary_key", "tag"],
        )
        self.assertEqual(plan.summary_keys(), ["category_create_pack"])
        with self.assertRaisesRegex(ValueError, "Plan.page_creates"):
            Plan(page_creates=[{"title": "x"}])
        with self.assertRaisesRegex(ValueError, "PageCreateItem.tag"):
            PageCreateItem(
                title="T", text="x", summary_key="k", tag=""
            )


class PlanItemTest(unittest.TestCase):
    def test_edit_mode_is_validated(self):
        with self.assertRaisesRegex(ValueError, "EditItem.mode"):
            EditItem(
                title="T",
                field="next",
                value="V",
                mode="replace",
                summary_key="k",
            )

    def test_edit_summary_key_is_required(self):
        with self.assertRaisesRegex(ValueError, "EditItem.summary_key"):
            EditItem(
                title="T", field="next", value="V", mode="set",
                summary_key="",
            )

    def test_create_title_is_required(self):
        with self.assertRaisesRegex(ValueError, "CreateItem.title"):
            CreateItem(title="", banner_key="k", text="text")

    def test_upload_file_is_required(self):
        with self.assertRaisesRegex(ValueError, "UploadItem.file"):
            UploadItem(file="", image_url="https://x", en_post_id=1)


if __name__ == "__main__":
    unittest.main()
