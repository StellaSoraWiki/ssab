# Source definitions

Internal field reference. Steps:
[adding a source](adding-a-pipeline.md#add-a-source).

YAML entries under `sources/`, one file per area
(`posts.yaml`, `news.yaml`, `videos.yaml`). New feed:
usually one entry. Write code only for a new connector.

Key (`example_feed`): stable source name. Pick one you
won't need to change.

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

Secrets, operator identity, site URLs, and local
paths: `.env` only, referenced as `${NAME}`. Never in
YAML.

## Fields

*   `kind`. Connector reading this source.
*   `enabled`. Whether ssab polls it. Turn off here;
    don't delete the source.
*   `account`. Account to read, or `${NAME}`.
*   `language`. Language or locale key for its posts.
*   `endpoint`. Service address, or `${NAME}`.
*   `query`. Search query, or selector the connector
    understands.
*   `poll_interval_seconds`. Shortest wait between
    polls.
*   `options`. Connector-specific settings,
    documented by each connector.

Include only source-specific values. Defaults live in
schema or connector; don't repeat them.

## Loading and validation

*   Load. `core/registry.py` runs `yaml.safe_load`,
    checks definitions, fills `${NAME}` from the
    environment, and returns definitions.
*   Required. `kind` and `enabled` in every
    definition.
*   Rejected at load, before polling. Same key in
    two files, malformed entries, and unset environment
    variables.
*   Poll. `core/runtime.py` polls enabled sources
    through the connector named by `kind`, passing the
    definition, saved state, and arguments. Connector
    returns shared-format posts plus state; runtime
    wraps posts in `RawRecord` values.
*   Boundaries. Connectors parse only their
    platform; registry parses no responses. Tracker
    owns scheduling, matching, reporting, and wiki
    updates. Core provides shared HTTP, retry, storage,
    and logging.

Examples: timeline sources in `sources/posts.yaml`.
Tests: `tests/test_source_registry.py`.
