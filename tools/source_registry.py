# SPDX-License-Identifier: CC0-1.0

"""Scaffold and validate source registry definitions.

The registry format is defined in docs/source-registry.md. This tool
covers the file operations behind the justfile recipes: adding a
source stub, adding a connector scaffold, validating every
definition, and listing registered sources.
"""

import argparse
import json
import keyword
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = ROOT / "sources"
ADAPTERS_DIR = ROOT / "connectors"
FIXTURES_DIR = ROOT / "tests" / "fixtures"
TESTS_DIR = ROOT / "tests"
FLAGS_DIR = ROOT / "flags" / "connectors"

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
    "pacchi_timeline": ("account", "language", "endpoint"),
    "bilibili_feed": ("account", "language", "endpoint"),
    "grok-x-mcp-2026-12": ("account", "language"),
    "youtube_rss": ("account", "language"),
}


def _module_name(kind):
    """Return the connector module name for a registry kind.

    A kind may carry dashes, as a versioned format name does; the
    module name replaces them with underscores. Returns None when
    the result is not a usable module name.
    """
    module = kind.replace("-", "_")
    if not module.isidentifier() or keyword.iskeyword(module):
        return None
    return module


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

_CONNECTOR_TEMPLATE = '''"""Fetch records from a {kind} source.

Replace the _fetch_records stub with the service's API calls. The
runtime calls poll with the source definition from the registry;
records are plain dictionaries that carry at least a "post_id"
entry, and poll state carries the known post IDs under "seen_ids".
"""

import time


def _fetch_records(source, *, backfill=False):
    """Yield raw records from the service, newest first.

    The stub yields nothing; implement the fetch for this service
    here. Keep transport concerns in this module: the runtime and
    the store stay service agnostic.
    """
    return ()


def poll(source_key, source, state, *, backfill=False, pause_seconds=0.0,
         page_size=100, max_pages=None, on_record=None):
    """Poll one source and return (records, next_state).

    Records the state already knows are skipped, so an incremental
    poll stops at known posts. When on_record is given it is called
    with each new record, and the returned record list stays empty.
    State carries the set of known post IDs under "seen_ids".
    """
    records = []
    known = set(state.get("seen_ids", []))
    for record in _fetch_records(source, backfill=backfill):
        post_id = record["post_id"]
        if post_id in known:
            continue
        if on_record is not None:
            on_record(record)
        else:
            records.append(record)
        known.add(post_id)
        if pause_seconds:
            time.sleep(pause_seconds)
    return records, {"seen_ids": sorted(known)}
'''

_CONTRACT_TEST_TEMPLATE = '''"""Contract tests for the {kind} connector.

The fixture holds sample records in the shape the connector emits;
the tests patch the fetch stub so they run offline.
"""

import json
from pathlib import Path
import unittest
from unittest import mock

from connectors import {kind}

FIXTURE = (
    Path(__file__).resolve().parent / "fixtures" / "{kind}_records.json"
)


def _fixture_records():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class {class_name}ContractTest(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(
            {kind}, "_fetch_records", return_value=_fixture_records()
        )
        self.addCleanup(patcher.stop)
        patcher.start()

    def test_poll_emits_new_records_and_tracks_state(self):
        records, state = {kind}.poll("example", {}, {})
        expected = [record["post_id"] for record in _fixture_records()]
        self.assertEqual(
            [record["post_id"] for record in records], expected
        )
        self.assertEqual(state["seen_ids"], sorted(expected))

    def test_poll_skips_records_the_state_already_knows(self):
        _, state = {kind}.poll("example", {}, {})
        records, next_state = {kind}.poll("example", {}, state)
        self.assertEqual(records, [])
        self.assertEqual(next_state, state)

    def test_poll_streams_records_through_on_record(self):
        streamed = []
        records, _ = {kind}.poll(
            "example", {}, {}, on_record=streamed.append
        )
        self.assertEqual(records, [])
        self.assertEqual(
            [record["post_id"] for record in streamed],
            [record["post_id"] for record in _fixture_records()],
        )


if __name__ == "__main__":
    unittest.main()
'''

_CONNECTOR_FLAGS = """\
# Enable or disable each operation.
switches:
  # Poll sources of this kind.
  poll: true
# Seconds to wait between requests.
spacing_seconds: 1.0
# Maximum attempts for a request.
transport_attempts: 3
# Maximum seconds to wait for a request.
timeout_seconds: 60
"""

_CONNECTOR_FIXTURE = [
    {"post_id": 1, "title": "Example post"},
    {"post_id": 2, "title": "Another example post"},
]


def add_source(area, kind, key):
    """Scaffold one source, then validate the whole registry."""
    module = _module_name(kind)
    if module is None:
        print(f"error: {kind} does not map to a valid connector module name")
        return 1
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
    adapter = ADAPTERS_DIR / f"{module}.py"
    if adapter.exists():
        print(f"adapter connectors/{module}.py already exists, kept")
    else:
        adapter.write_text(_CONNECTOR_TEMPLATE.replace("{kind}", kind),
                           encoding="utf-8")
        print(f"created connector connectors/{module}.py")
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


def _class_name(kind):
    """Return the test class name for a connector kind."""
    return "".join(part.capitalize() for part in kind.split("_"))


def add_connector(kind):
    """Scaffold one connector kind and return an exit code.

    Creates the connector module, its contract test and fixture, and
    its flags file, all named for the kind's module name. Refuses
    when the kind does not map to a usable module name or when any
    of the scaffolded files already exists.
    """
    module = _module_name(kind)
    if module is None:
        print(f"error: {kind} does not map to a valid connector module name")
        return 1
    paths = {
        "connector": ADAPTERS_DIR / f"{module}.py",
        "contract test": TESTS_DIR / f"test_connector_{module}.py",
        "fixture": FIXTURES_DIR / f"{module}_records.json",
        "flags": FLAGS_DIR / f"{module}.yaml",
    }
    for label, path in paths.items():
        if path.exists():
            print(f"error: {label} {path.relative_to(ROOT)} already exists")
            return 1
    paths["connector"].write_text(
        _CONNECTOR_TEMPLATE.replace("{kind}", kind), encoding="utf-8"
    )
    print(f"created connector connectors/{module}.py")
    test_text = _CONTRACT_TEST_TEMPLATE.replace("{kind}", module).replace(
        "{class_name}", _class_name(module)
    )
    paths["contract test"].write_text(test_text, encoding="utf-8")
    print(f"created contract test tests/test_connector_{module}.py")
    paths["fixture"].write_text(
        json.dumps(_CONNECTOR_FIXTURE, indent=2) + "\n", encoding="utf-8"
    )
    print(f"created fixture tests/fixtures/{module}_records.json")
    paths["flags"].write_text(_CONNECTOR_FLAGS, encoding="utf-8")
    print(f"created flags flags/connectors/{module}.yaml")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    add = subcommands.add_parser("add", help="scaffold a new source")
    add.add_argument("area")
    add.add_argument("kind")
    add.add_argument("key")
    connector = subcommands.add_parser(
        "add-connector", help="scaffold a new connector kind"
    )
    connector.add_argument("kind")
    subcommands.add_parser("validate", help="validate all source definitions")
    subcommands.add_parser("list", help="list registered sources")
    args = parser.parse_args(argv)
    if args.command == "add":
        return add_source(args.area, args.kind, args.key)
    if args.command == "add-connector":
        return add_connector(args.kind)
    if args.command == "validate":
        return validate()
    return list_sources()


if __name__ == "__main__":
    sys.exit(main())
