# How source definitions work

This page is an internal reference for developers. Read it when
you're adding a source or a connector and want to know
exactly what a source definition can say. If you only want
the steps, start with
[adding a source, connector, or pipeline](adding-a-pipeline.md).

## Why sources are data, not code

Sources live in YAML files under `sources/`, one file per
workflow area (`posts.yaml`, `news.yaml`, `videos.yaml`)
instead of one large file. Each source is one entry in its
area's file, so adding a feed usually means adding one
entry. You write code only when a platform needs a new
connector.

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

*   **`kind`** names the connector that reads this source,
    such as `timeline_search` or a Bilibili feed connector.
*   **`enabled`** says whether ssab polls this source. Turn
    a source off here instead of deleting it.
*   **`account`** names the account to read, or refers to
    one in `.env` as `${NAME}`.
*   **`language`** gives the language or locale key for the
    source's posts.
*   **`endpoint`** gives the service address, or refers to
    one in `.env` as `${NAME}`.
*   **`query`** holds the search query, or whatever selector
    the connector understands.
*   **`poll_interval_seconds`** sets the shortest time ssab
    waits between polls of this source.
*   **`options`** holds extra settings for the connector.
    Each connector documents its own.

Include only what's specific to this source. Defaults belong
in the schema or the connector; don't repeat them in every
entry.

## How ssab reads your definitions

The registry in `core/registry.py` loads the YAML files with
`yaml.safe_load`, checks each definition, fills in
`${NAME}` references from the environment, and returns the
sources you've enabled. Every definition needs `kind` and
`enabled`. ssab rejects duplicate keys, malformed entries,
and unset environment variables when it loads them, before
polling starts, so you find out right away.

The runtime in `core/runtime.py` then polls each enabled
source through the connector its `kind` names. The connector
receives the source definition, the state saved from the
last poll, and the poll arguments. It returns posts in the
shared record format, plus the state to save for next time.
The runtime wraps those posts in `RawRecord` values.

Connectors don't parse each other's responses, and the
registry doesn't parse responses at all. Each connector
converts its own platform's responses into the shared
format. The tracker handles scheduling, matching
counterparts, reporting problems, and updating the wiki.
Core provides the shared HTTP, retry, storage, and logging
behavior, so connectors don't reinvent them.

## Add a source

1.  Add an entry to the YAML file for the source's workflow
    area, or extend an existing entry.
2.  Write a connector only if the source uses a protocol or
    response format ssab doesn't already read.
3.  Check the definition and the connector's output offline,
    against saved example data.
4.  Set `enabled: true` once polling works.

The timeline sources in `sources/posts.yaml` are working
examples you can copy. The registry tests
live in `tests/test_source_registry.py`.
