# Source registry design

## Goal

Describe sources in YAML so adding a feed usually requires a data entry and a
small adapter module. This document defines a future design; the registry is
not implemented by this proposal.

## Files

Store source definitions under `sources/`, split by workflow area rather than
in one large file. A definition should have a stable key and include only
source-specific configuration:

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

Secrets, operator identity, site URLs, and local paths remain in local
configuration or environment variables. YAML files must not contain
credentials.

## Definition fields

Each source definition may provide:

| Field | Purpose |
| --- | --- |
| `kind` | Adapter type, such as a timeline search or Bilibili feed |
| `enabled` | Whether the source participates in polling |
| `account` | Source account identifier |
| `language` | Language or locale key |
| `endpoint` | Service endpoint or environment-variable reference |
| `query` | Search query or adapter-specific selector |
| `poll_interval_seconds` | Minimum interval between polls |
| `options` | Small adapter-specific settings with documented schemas |

Adapters validate required fields and reject unknown or malformed values at
startup. Defaults belong in the schema or adapter, not duplicated across
source definitions.

## Runtime model

A small registry module loads YAML, validates definitions, resolves
environment-variable references, and returns enabled source records. Each
adapter implements a narrow interface that accepts a source definition and
poll state, then returns normalized post records and the next poll state.
Shared HTTP, retry, storage, and logging behavior stays in existing core
modules.

The registry does not own source-specific parsing. Adapters convert external
responses into the existing normalized post format. The tracker continues
to control scheduling, matching, reporting, and wiki updates.

## Adding a source

1. Add or extend a YAML definition file.
2. Add a small adapter only when the source uses a new protocol or response
   format.
3. Validate the definition and adapter output with offline fixtures.
4. Enable the source through configuration after its polling behavior is
   ready.

Existing timeline and Bilibili integrations remain valid adapter examples.
The implementation should migrate sources incrementally and preserve their
current polling, retry, and storage contracts during each migration.

## Deferred decisions

The implementation round should choose the YAML loader, schema validation
library, environment-reference syntax, and exact adapter interface. It
should also define migration steps for current source configuration and
tests for duplicate keys, invalid values, disabled sources, and missing
environment variables.
