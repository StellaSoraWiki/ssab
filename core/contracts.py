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
        )
