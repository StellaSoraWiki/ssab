# SPDX-License-Identifier: CC0-1.0

"""Typed records for the pipeline layer boundaries.

Connectors emit RawRecord values, parsers produce DomainRecord
values, and generators produce a Plan for the publisher. Each record
validates itself on construction, so an invalid value fails at the
boundary that created it, with the offending field named.
"""

from collections.abc import Mapping
import dataclasses
import datetime


def _require_text(owner, field, value):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{owner}.{field}: must be a non-empty string")
    return value


def _require_mapping(owner, field, value):
    if not isinstance(value, Mapping):
        raise ValueError(f"{owner}.{field}: must be a mapping")
    return value


def _coerce_items(owner, field, value, item_type):
    items = tuple(value)
    for item in items:
        if not isinstance(item, item_type):
            raise ValueError(
                f"{owner}.{field}: items must be {item_type.__name__}"
            )
    return items


@dataclasses.dataclass(frozen=True)
class RawRecord:
    """One record fetched by a connector, before any parsing."""

    source: str
    kind: str
    external_id: object
    fetched_at: str
    payload: Mapping

    def __post_init__(self):
        _require_text("RawRecord", "source", self.source)
        _require_text("RawRecord", "kind", self.kind)
        if self.external_id is None or (
            isinstance(self.external_id, str) and not self.external_id
        ):
            raise ValueError(
                "RawRecord.external_id: must be a non-empty identifier"
            )
        _require_text("RawRecord", "fetched_at", self.fetched_at)
        try:
            datetime.datetime.fromisoformat(self.fetched_at)
        except ValueError:
            raise ValueError(
                "RawRecord.fetched_at: must be an ISO 8601 timestamp"
            ) from None
        _require_mapping("RawRecord", "payload", self.payload)


@dataclasses.dataclass(frozen=True)
class DomainRecord:
    """One parsed record in the pipeline's own terms."""

    kind: str
    key: str
    fields: Mapping

    def __post_init__(self):
        _require_text("DomainRecord", "kind", self.kind)
        _require_text("DomainRecord", "key", self.key)
        _require_mapping("DomainRecord", "fields", self.fields)


@dataclasses.dataclass(frozen=True)
class UploadItem:
    """Upload one image file to the wiki."""

    file: str
    image_url: str
    en_post_id: object

    def __post_init__(self):
        _require_text("UploadItem", "file", self.file)
        _require_text("UploadItem", "image_url", self.image_url)
        if self.en_post_id is None or (
            isinstance(self.en_post_id, str) and not self.en_post_id
        ):
            raise ValueError(
                "UploadItem.en_post_id: must be a non-empty identifier"
            )

    def to_dict(self):
        return {
            "file": self.file,
            "image_url": self.image_url,
            "en_post_id": self.en_post_id,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            file=data["file"],
            image_url=data["image_url"],
            en_post_id=data["en_post_id"],
        )


@dataclasses.dataclass(frozen=True)
class CreateItem:
    """Create one banner page with the given text."""

    title: str
    banner_key: str
    text: str

    def __post_init__(self):
        _require_text("CreateItem", "title", self.title)
        _require_text("CreateItem", "banner_key", self.banner_key)
        _require_text("CreateItem", "text", self.text)

    def to_dict(self):
        return {
            "title": self.title,
            "banner_key": self.banner_key,
            "text": self.text,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            title=data["title"],
            banner_key=data["banner_key"],
            text=data["text"],
        )


@dataclasses.dataclass(frozen=True)
class SeriesCreateItem:
    """Create one banner series page with the given text."""

    title: str
    text: str
    runs: tuple = ()

    def __post_init__(self):
        _require_text("SeriesCreateItem", "title", self.title)
        _require_text("SeriesCreateItem", "text", self.text)
        object.__setattr__(
            self,
            "runs",
            _coerce_items("SeriesCreateItem", "runs", self.runs, str),
        )

    def to_dict(self):
        return {
            "title": self.title,
            "text": self.text,
            "runs": list(self.runs),
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            title=data["title"],
            text=data["text"],
            runs=tuple(data.get("runs", ())),
        )


@dataclasses.dataclass(frozen=True)
class EditItem:
    """Edit one field of an existing page."""

    title: str
    field: str
    value: str
    mode: str
    summary_key: str

    def __post_init__(self):
        _require_text("EditItem", "title", self.title)
        _require_text("EditItem", "field", self.field)
        _require_text("EditItem", "value", self.value)
        if self.mode not in ("set", "append"):
            raise ValueError('EditItem.mode: must be "set" or "append"')
        _require_text("EditItem", "summary_key", self.summary_key)

    def to_dict(self):
        return {
            "title": self.title,
            "field": self.field,
            "value": self.value,
            "mode": self.mode,
            "summary_key": self.summary_key,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            title=data["title"],
            field=data["field"],
            value=data["value"],
            mode=data["mode"],
            summary_key=data["summary_key"],
        )


@dataclasses.dataclass(frozen=True)
class FileUploadItem:
    """Upload one file with its full description page text.

    The summary key names the upload's edit summary. When the file
    already exists without its page text, the publisher writes the
    text instead under the exists summary key.
    """

    file: str
    source_url: str
    text: str
    summary_key: str = "post_upload"
    exists_summary_key: str = "post_add_template_and_source"

    def __post_init__(self):
        _require_text("FileUploadItem", "file", self.file)
        _require_text("FileUploadItem", "source_url", self.source_url)
        if not isinstance(self.text, str):
            raise ValueError("FileUploadItem.text: must be a string")
        _require_text("FileUploadItem", "summary_key", self.summary_key)
        _require_text(
            "FileUploadItem", "exists_summary_key", self.exists_summary_key
        )

    def to_dict(self):
        return {
            "file": self.file,
            "source_url": self.source_url,
            "text": self.text,
            "summary_key": self.summary_key,
            "exists_summary_key": self.exists_summary_key,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            file=data["file"],
            source_url=data["source_url"],
            text=data["text"],
            summary_key=data.get("summary_key", "post_upload"),
            exists_summary_key=data.get(
                "exists_summary_key", "post_add_template_and_source"
            ),
        )


@dataclasses.dataclass(frozen=True)
class PageEditItem:
    """Replace one page's full text, guarded by its planned base.

    The edit applies only while the page still holds base_text, so
    a page changed since planning aborts instead of overwriting.
    The tag names the edit in logs and reports. Summary args fill
    the placeholders of a templated binned summary, as name/value
    pairs; a plain binned summary takes none.
    """

    title: str
    text: str
    base_text: str
    summary_key: str
    tag: str
    summary_args: tuple = ()

    def __post_init__(self):
        _require_text("PageEditItem", "title", self.title)
        if not isinstance(self.text, str):
            raise ValueError("PageEditItem.text: must be a string")
        if not isinstance(self.base_text, str):
            raise ValueError("PageEditItem.base_text: must be a string")
        _require_text("PageEditItem", "summary_key", self.summary_key)
        _require_text("PageEditItem", "tag", self.tag)
        for pair in self.summary_args:
            if (
                not isinstance(pair, tuple)
                or len(pair) != 2
                or not all(isinstance(part, str) and part for part in pair)
            ):
                raise ValueError(
                    "PageEditItem.summary_args: must be pairs of "
                    "non-empty strings"
                )

    def to_dict(self):
        data = {
            "title": self.title,
            "text": self.text,
            "base_text": self.base_text,
            "summary_key": self.summary_key,
            "tag": self.tag,
        }
        if self.summary_args:
            data["summary_args"] = dict(self.summary_args)
        return data

    @classmethod
    def from_dict(cls, data):
        return cls(
            title=data["title"],
            text=data["text"],
            base_text=data["base_text"],
            summary_key=data["summary_key"],
            tag=data["tag"],
            summary_args=tuple(
                (data.get("summary_args") or {}).items()
            ),
        )


@dataclasses.dataclass(frozen=True)
class PageCreateItem:
    """Create one page with the given text under a summary key.

    Unlike CreateItem, which is specific to banner pages, this item
    carries its own summary key. The tag names the creation in logs
    and reports. Callers classify existence themselves; the
    publisher writes the page as planned.
    """

    title: str
    text: str
    summary_key: str
    tag: str

    def __post_init__(self):
        _require_text("PageCreateItem", "title", self.title)
        _require_text("PageCreateItem", "text", self.text)
        _require_text("PageCreateItem", "summary_key", self.summary_key)
        _require_text("PageCreateItem", "tag", self.tag)

    def to_dict(self):
        return {
            "title": self.title,
            "text": self.text,
            "summary_key": self.summary_key,
            "tag": self.tag,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            title=data["title"],
            text=data["text"],
            summary_key=data["summary_key"],
            tag=data["tag"],
        )


@dataclasses.dataclass(frozen=True)
class MoveItem:
    """Move one file to a new name, leaving a redirect behind."""

    from_file: str
    to_file: str
    summary_key: str = "file_move_series"

    def __post_init__(self):
        _require_text("MoveItem", "from_file", self.from_file)
        _require_text("MoveItem", "to_file", self.to_file)
        _require_text("MoveItem", "summary_key", self.summary_key)

    def to_dict(self):
        return {
            "from_file": self.from_file,
            "to_file": self.to_file,
            "summary_key": self.summary_key,
        }

    @classmethod
    def from_dict(cls, data):
        return cls(
            from_file=data["from_file"],
            to_file=data["to_file"],
            summary_key=data.get("summary_key", "file_move_series"),
        )


@dataclasses.dataclass(frozen=True)
class Plan:
    """Everything the publisher may write, plus reported exceptions.

    The dictionary shape matches the saved plan file, so a plan can
    be reviewed and stored as JSON between the plan and apply stages.
    """

    uploads: tuple = ()
    creates: tuple = ()
    series_creates: tuple = ()
    link_edits: tuple = ()
    exceptions: tuple = ()
    notes: tuple = ()
    file_uploads: tuple = ()
    page_edits: tuple = ()
    moves: tuple = ()
    page_creates: tuple = ()

    def __post_init__(self):
        object.__setattr__(
            self,
            "uploads",
            _coerce_items("Plan", "uploads", self.uploads, UploadItem),
        )
        object.__setattr__(
            self,
            "creates",
            _coerce_items("Plan", "creates", self.creates, CreateItem),
        )
        object.__setattr__(
            self,
            "series_creates",
            _coerce_items(
                "Plan", "series_creates", self.series_creates,
                SeriesCreateItem,
            ),
        )
        object.__setattr__(
            self,
            "link_edits",
            _coerce_items("Plan", "link_edits", self.link_edits, EditItem),
        )
        object.__setattr__(
            self,
            "exceptions",
            _coerce_items("Plan", "exceptions", self.exceptions, str),
        )
        object.__setattr__(
            self, "notes", _coerce_items("Plan", "notes", self.notes, str)
        )
        object.__setattr__(
            self,
            "file_uploads",
            _coerce_items(
                "Plan", "file_uploads", self.file_uploads, FileUploadItem
            ),
        )
        object.__setattr__(
            self,
            "page_edits",
            _coerce_items(
                "Plan", "page_edits", self.page_edits, PageEditItem
            ),
        )
        object.__setattr__(
            self,
            "moves",
            _coerce_items("Plan", "moves", self.moves, MoveItem),
        )
        object.__setattr__(
            self,
            "page_creates",
            _coerce_items(
                "Plan", "page_creates", self.page_creates, PageCreateItem
            ),
        )

    def summary_keys(self):
        """Edit summary keys this plan needs, in first-use order."""
        keys = []
        if self.uploads:
            keys.append("banner_file_upload")
        if self.creates:
            keys.append("banner_page_create")
        if self.series_creates:
            keys.append("banner_series_create")
        for edit in self.link_edits:
            if edit.summary_key not in keys:
                keys.append(edit.summary_key)
        for item in self.file_uploads:
            for key in (item.summary_key, item.exists_summary_key):
                if key not in keys:
                    keys.append(key)
        for edit in self.page_edits:
            if edit.summary_key not in keys:
                keys.append(edit.summary_key)
        for item in self.moves:
            if item.summary_key not in keys:
                keys.append(item.summary_key)
        for item in self.page_creates:
            if item.summary_key not in keys:
                keys.append(item.summary_key)
        return keys

    def to_dict(self):
        return {
            "uploads": [item.to_dict() for item in self.uploads],
            "creates": [item.to_dict() for item in self.creates],
            "link_edits": [item.to_dict() for item in self.link_edits],
            "exceptions": list(self.exceptions),
            "notes": list(self.notes),
            "series_creates": [
                item.to_dict() for item in self.series_creates
            ],
            "file_uploads": [
                item.to_dict() for item in self.file_uploads
            ],
            "page_edits": [item.to_dict() for item in self.page_edits],
            "moves": [item.to_dict() for item in self.moves],
            "page_creates": [
                item.to_dict() for item in self.page_creates
            ],
        }

    @classmethod
    def from_dict(cls, data):
        known = {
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
        }
        for key in data:
            if key not in known:
                raise ValueError(f"Plan: unknown field {key}")
        return cls(
            uploads=tuple(
                UploadItem.from_dict(item) for item in data.get("uploads", ())
            ),
            creates=tuple(
                CreateItem.from_dict(item) for item in data.get("creates", ())
            ),
            series_creates=tuple(
                SeriesCreateItem.from_dict(item)
                for item in data.get("series_creates", ())
            ),
            link_edits=tuple(
                EditItem.from_dict(item)
                for item in data.get("link_edits", ())
            ),
            exceptions=tuple(data.get("exceptions", ())),
            notes=tuple(data.get("notes", ())),
            file_uploads=tuple(
                FileUploadItem.from_dict(item)
                for item in data.get("file_uploads", ())
            ),
            page_edits=tuple(
                PageEditItem.from_dict(item)
                for item in data.get("page_edits", ())
            ),
            moves=tuple(
                MoveItem.from_dict(item) for item in data.get("moves", ())
            ),
            page_creates=tuple(
                PageCreateItem.from_dict(item)
                for item in data.get("page_creates", ())
            ),
        )
