# How source definitions work

This is internal reference for developers. Read it when
you're adding a source or a connector and want to know
exactly what a source definition can say. If you only want
the steps, start with
[adding a source, connector, or pipeline](adding-a-pipeline.md).

## Why sources are data, not code

Each source is one entry in a YAML file under `sources/`,
split by workflow area (`posts.yaml`, `news.yaml`,
`videos.yaml`) instead of one large file. Adding a feed
usually means adding one entry. You write code only when a
platform needs a new connector.

Here's the shape of an entry. The key (`example_feed`) is
the source's stable name, so pick one you won't need to
change.

```yaml
sources:
  example_feed:
    kind: timeline_search
    enabled: true
    account: example
    language: en
    query: example query
    endpoint: ${TIMELINE_BASE}
    poll_interval_seconds: 3600
```

Keep credentials, operator identity, site URLs, and local
paths out of YAML. Put them in `.env` and refer to them with
`${NAME}`.

## What each field means

*   **`kind`**. The connector that reads this source, such
    as `timeline_search` or a Bilibili feed connector.
*   **`enabled`**. Whether ssab polls this source. Turn a
    source off here instead of deleting it.
*   **`account`**. The account to read, or a `${NAME}`
    reference to one in `.env`.
*   **`language`**. The language or locale key for the
    source's posts.
*   **`endpoint`**. The service address, or a `${NAME}`
    reference to one in `.env`.
*   **`query`**. The search query, or whatever selector the
    connector understands.
*   **`poll_interval_seconds`**. The shortest time ssab
    waits between polls of this source.
*   **`options`**. Small settings for the connector. Each
    connector documents the options it accepts.

Include only what's specific to this source. Defaults belong
in the schema or the connector, not repeated in every entry.

## How ssab reads your definitions

The registry in `core/registry.py` loads the YAML files with
`yaml.safe_load`, checks each definition, fills in
`${NAME}` references from the environment, and returns the
sources you've enabled. A definition must have `kind` and
`enabled`. Duplicate keys, malformed entries, and unset
environment variables all fail at load time, before anything
polls, so you find out immediately.

The runtime in `core/runtime.py` then polls each enabled
source through the connector named by its `kind`. A
connector receives its source definition, the state saved
from its last poll, and its poll arguments. It returns posts
in the shared record format and the state to save for next
time. The runtime wraps those posts in `RawRecord` values.

Connectors don't parse each other's responses, and the
registry doesn't parse any. Each connector converts its own
platform's responses into the shared format. Scheduling,
matching counterparts, reporting problems, and updating the
wiki stay with the tracker. Shared HTTP, retry, storage, and
logging behavior stays in core, so connectors don't each
reinvent it.

## Add a source

1.  Add an entry to the YAML file for its workflow area, or
    extend an existing one.
2.  Write a connector only if the source uses a protocol or
    response format ssab doesn't already read.
3.  Check the definition and the connector's output against
    saved example data, offline.
4.  Set `enabled: true` once polling works.

The timeline sources in `sources/posts.yaml` are working
examples of registry-defined sources. The registry tests
live in `tests/test_source_registry.py`.
