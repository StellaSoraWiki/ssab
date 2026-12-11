# SPDX-License-Identifier: CC0-1.0

# Generic recipes for this repository. Source definitions follow
# docs/source-registry.md; add new sources with the add-source recipe
# instead of adding source-specific recipes.

set shell := ["bash", "-cu"]

# Install dependencies and build the sigmatch tool
setup:
    uv sync
    cd tools/sigmatch && go build -o sigmatch .

# Run the unit tests
test:
    uv run python -m unittest discover -s tests

# Compile all Python modules, run the tests, and build the Go tools
check:
    uv run python -m compileall .
    uv run python -m unittest discover -s tests
    cd tools/sigmatch && go build -o sigmatch .

# Scaffold a source in sources/<area>.yaml, then validate the registry
add-source area kind key:
    uv run python tools/source_registry.py add {{area}} {{kind}} {{key}}

# Scaffold a connector module, its contract test, and its flags file
add-connector kind:
    uv run python tools/source_registry.py add-connector {{kind}}

# Validate every definition in sources/
validate-sources:
    uv run python tools/source_registry.py validate

# List registered sources with kind, area, and enabled state
list-sources:
    uv run python tools/source_registry.py list

# Run a module with any arguments; backfills use their backfill module
run module *args:
    uv run python -m {{module}} {{args}}

# Rebuild the sigmatch signature store and report its statistics
rebuild-signatures:
    cd tools/sigmatch && go build -o sigmatch .
    tools/sigmatch/sigmatch ingest
    tools/sigmatch/sigmatch stats

# Stage, commit, and push run state with the given message
push-run message:
    git add -A
    git commit -m "{{message}}"
    git push
