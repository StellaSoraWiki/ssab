"""Scaffold and validate source registry definitions.

The registry format is defined in docs/source-registry.md. This tool
covers the file operations behind the justfile recipes: adding a source
stub, validating every definition, and listing registered sources.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"
ADAPTERS_DIR = ROOT / "shared" / "adapters"
FIXTURES_DIR = ROOT / "tests" / "fixtures"

_FIELDS = {
    "kind",
    "enabled",
    "account",
    "language",
    "endpoint",
    "query",
    "poll_interval_seconds",
    "options",
}
_STRING_FIELDS = ("account", "language", "endpoint", "query")

# Fields a kind must define beyond the base kind and enabled fields
_KIND_REQUIRED = {
    "pacchi_search": ("account", "language", "endpoint", "query"),
    "bilibili_feed": ("account", "language", "endpoint"),
}


class _UniqueLoader(yaml.SafeLoader):
    """YAML loader that rejects duplicate mapping keys."""


def _unique_mapping(loader, node):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in mapping:
            raise ValueError(f"duplicate key: {key}")
        mapping[key] = loader.construct_object(value_node, deep=True)
    return mapping


_UniqueLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping
)


def _load_file(path):
    """Parse one sources file and return its sources mapping."""
    with path.open(encoding="utf-8") as stream:
        data = yaml.load(stream, Loader=_UniqueLoader)
    if not isinstance(data, dict) or set(data) != {"sources"}:
        raise ValueError("top level must be a single sources mapping")
    sources = data["sources"]
    if sources is None:
        return {}
    if not isinstance(sources, dict):
        raise ValueError("sources must be a mapping")
    return sources


def _validate_source(key, definition):
    """Return a list of validation errors for one source definition."""
    errors = []
    if not isinstance(definition, dict):
        return [f"{key}: definition must be a mapping"]
    unknown = set(definition) - _FIELDS
    if unknown:
        errors.append(f"{key}: unknown field(s): {', '.join(sorted(unknown))}")
    kind = definition.get("kind")
    if not isinstance(kind, str) or not kind:
        errors.append(f"{key}: kind is required and must be a string")
        kind = None
    if not isinstance(definition.get("enabled"), bool):
        errors.append(f"{key}: enabled is required and must be a boolean")
    for field in _STRING_FIELDS:
        if field in definition and not isinstance(definition[field], str):
            errors.append(f"{key}: {field} must be a string")
    if "poll_interval_seconds" in definition:
        value = definition["poll_interval_seconds"]
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            errors.append(f"{key}: poll_interval_seconds must be a positive int")
    if "options" in definition and not isinstance(definition["options"], dict):
        errors.append(f"{key}: options must be a mapping")
    if kind is not None:
        for field in _KIND_REQUIRED.get(kind, ()):
            if field not in definition:
                errors.append(f"{key}: kind {kind} requires field {field}")
    return errors


def _all_sources():
    """Yield (area, key, definition) for every registered source."""
    if not SOURCES_DIR.exists():
        return
    for path in sorted(SOURCES_DIR.glob("*.yaml")):
        for key, definition in _load_file(path).items():
            yield path.stem, key, definition


def validate():
    """Validate every sources file and return an exit code."""
    errors = []
    count = 0
    seen = {}
    if SOURCES_DIR.exists():
        for path in sorted(SOURCES_DIR.glob("*.yaml")):
            try:
                sources = _load_file(path)
            except (ValueError, yaml.YAMLError) as error:
                errors.append(f"{path.name}: {error}")
                continue
            for key, definition in sources.items():
                count += 1
                if key in seen:
                    errors.append(
                        f"{key}: defined in both {seen[key]} and {path.name}"
                    )
                seen[key] = path.name
                errors.extend(
                    f"{path.name}: {error}"
                    for error in _validate_source(key, definition)
                )
    for error in errors:
        print(f"error: {error}")
    if errors:
        return 1
    print(f"{count} source(s) valid")
    return 0


def list_sources():
    """Print every registered source with its area, kind, and state."""
    rows = list(_all_sources())
    if not rows:
        print("no sources registered")
        return 0
    for area, key, definition in rows:
        state = "enabled" if definition.get("enabled") else "disabled"
        print(f"{area} {key} kind={definition.get('kind')} {state}")
    return 0


_STUB = """\
  {key}:
    kind: {kind}
    enabled: false
    account: example
    language: en
    endpoint: ${{EXAMPLE_BASE}}
    query: example query
    poll_interval_seconds: 3600
    options: {{}}
"""

_ADAPTER_STUB = '''"""Adapter for the {kind} source kind.

Implement poll(source, state) to return normalized records and the
next poll state, following docs/source-registry.md.
"""


def poll(source, state):
    """Poll one source and return (records, next_state)."""
    raise NotImplementedError
'''


def add_source(area, kind, key):
    """Scaffold one source, then validate the whole registry."""
    SOURCES_DIR.mkdir(exist_ok=True)
    path = SOURCES_DIR / f"{area}.yaml"
    has_content = path.exists() and path.stat().st_size > 0
    existing = _load_file(path) if has_content else {}
    if key in existing:
        print(f"error: source {key} already exists in {path.name}")
        return 1
    for _, other_key, _ in _all_sources():
        if other_key == key:
            print(f"error: source {key} already exists in another area file")
            return 1
    with path.open("a", encoding="utf-8") as stream:
        if not has_content:
            stream.write("sources:\n")
        stream.write(_STUB.format(key=key, kind=kind))
    print(f"added source {key} to {path.name} (disabled)")
    ADAPTERS_DIR.mkdir(parents=True, exist_ok=True)
    init = ADAPTERS_DIR / "__init__.py"
    if not init.exists():
        init.write_text('"""Source adapters."""\n', encoding="utf-8")
    adapter = ADAPTERS_DIR / f"{kind}.py"
    if adapter.exists():
        print(f"adapter shared/adapters/{kind}.py already exists, kept")
    else:
        adapter.write_text(_ADAPTER_STUB.format(kind=kind), encoding="utf-8")
        print(f"created adapter stub shared/adapters/{kind}.py")
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    fixture = FIXTURES_DIR / f"{key}.json"
    if fixture.exists():
        print(f"fixture tests/fixtures/{key}.json already exists, kept")
    else:
        fixture.write_text(
            json.dumps({"source": key, "kind": kind, "response": None}, indent=2)
            + "\n",
            encoding="utf-8",
        )
        print(f"created fixture stub tests/fixtures/{key}.json")
    return validate()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    add = subcommands.add_parser("add", help="scaffold a new source")
    add.add_argument("area")
    add.add_argument("kind")
    add.add_argument("key")
    subcommands.add_parser("validate", help="validate all source definitions")
    subcommands.add_parser("list", help="list registered sources")
    args = parser.parse_args(argv)
    if args.command == "add":
        return add_source(args.area, args.kind, args.key)
    if args.command == "validate":
        return validate()
    return list_sources()


if __name__ == "__main__":
    sys.exit(main())
