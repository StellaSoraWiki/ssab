# Source registry design

## Goal

Describe sources in YAML so adding a feed usually means one
data entry and a small adapter module. The registry is
implemented in `core/registry.py`: it loads YAML definitions
from `sources/`, and the runtime in `core/runtime.py` polls
each enabled source through the connector for its kind.

## Files

Store source definitions under `sources/`, split by workflow
area rather than in one large file. A definition should have
a stable key and include only source-specific configuration:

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

Secrets, operator identity, site URLs, and local paths stay
in local configuration or environment variables. YAML files
must not contain credentials.

## Definition fields

Each source definition may provide:

| Field | Purpose |
| --- | --- |
| `kind` | Adapter type, such as a timeline search or |
| | Bilibili feed |
| `enabled` | Whether the source is polled |
| `account` | Source account identifier |
| `language` | Language or locale key |
| `endpoint` | Service endpoint or environment reference |
| `query` | Search query or adapter-specific selector |
| `poll_interval_seconds` | Minimum time between polls |
| `options` | Small adapter settings, with documented |
| | schemas |

The registry checks required fields and rejects malformed
definitions when it loads them. Defaults belong in the
schema or adapter, not repeated in every definition.

## Runtime model

A small registry module loads YAML, checks definitions,
fills in environment-variable references, and returns the
enabled sources. Each adapter takes a source definition and
the state from the last poll, then returns posts in the
common shape and the state for the next poll. Shared HTTP,
retry, storage, and logging behavior stays in existing core
modules.

The registry does not parse source-specific responses.
Adapters convert them into the common post shape. The
tracker still controls scheduling, matching, reporting, and
wiki updates.

## Adding a source

1. Add or extend a YAML definition file.
2. Add a small adapter only when the source uses a new
   protocol or response format.
3. Check the definition and adapter output with offline
   fixtures.
4. Enable the source in configuration once polling works.

Existing timeline integrations are registry-defined sources
in `sources/posts.yaml`.

## Implementation notes

The loader is `yaml.safe_load` in `core/registry.py`.
Definitions require `kind` and `enabled`; duplicate keys
and malformed definitions fail when loaded. Environment
references use `${NAME}` syntax and fail when the variable
is unset. Each connector receives its source definition and
poll arguments and returns posts in the common shape; the
runtime wraps them in `RawRecord` values at the boundary.
Tests live in `tests/test_source_registry.py`.
