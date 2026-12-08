# Source registry design

## Goal

Describe sources in YAML so adding a feed usually requires a data entry and a
small adapter module. The registry is implemented in `core/registry.py`: it
loads YAML definitions from `sources/`, and the runtime in `core/runtime.py`
polls each enabled source through the connector for its kind.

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

The registry validates required fields and rejects malformed definitions at
load time. Defaults belong in the schema or adapter, not duplicated across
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

Existing timeline integrations are registry-defined sources in
`sources/posts.yaml`.

## Implementation notes

The loader is `yaml.safe_load` in `core/registry.py`. Definitions require
`kind` and `enabled`; duplicate keys and malformed definitions fail at load
time. Environment references use `${NAME}` syntax and fail when the variable
is unset. Each connector receives its source definition and poll arguments
and returns normalized post records; the runtime wraps them in `RawRecord`
values at the boundary. Tests live in `tests/test_source_registry.py`.
