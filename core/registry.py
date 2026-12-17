# SPDX-License-Identifier: CC0-1.0

"""Load source registry definitions from the sources directory.

The registry format is defined in docs/source-registry.md. Definitions
stay free of credentials: a value written as ${NAME} resolves from the
environment at load time.
"""

import os
import re
from pathlib import Path

import yaml

from core.config import ROOT, load_flags

SOURCES_DIR = ROOT / load_flags("core/common")["sources_dir"]
_ENV_REF = re.compile(r"^\$\{([A-Za-z0-9_]+)\}$")


def _resolve(value):
    """Resolve one environment reference, leaving other values as-is."""
    if isinstance(value, str):
        match = _ENV_REF.match(value)
        if match:
            name = match.group(1)
            if name not in os.environ:
                raise ValueError(f"environment variable {name} is not set")
            return os.environ[name]
        return value
    if isinstance(value, dict):
        return {key: _resolve(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve(item) for item in value]
    return value


def load_sources(area=None, enabled_only=False):
    """Return {key: definition} for one area file, or for every area.

    Each definition gains an "area" entry that names its file. Disabled
    sources are included unless enabled_only is set.
    """
    if area is not None:
        paths = [SOURCES_DIR / f"{area}.yaml"]
    elif SOURCES_DIR.exists():
        paths = sorted(SOURCES_DIR.glob("*.yaml"))
    else:
        paths = []
    sources = {}
    for path in paths:
        if not path.exists():
            raise ValueError(f"source registry file not found: {path}")
        with path.open(encoding="utf-8") as stream:
            data = yaml.safe_load(stream)
        if not isinstance(data, dict) or not isinstance(
            data.get("sources"), dict
        ):
            raise ValueError(f"{path.name}: top level must be a sources mapping")
        for key, definition in data["sources"].items():
            if not isinstance(definition, dict):
                raise ValueError(f"{key}: definition must be a mapping")
            if not isinstance(definition.get("kind"), str):
                raise ValueError(f"{key}: kind is required")
            if not isinstance(definition.get("enabled"), bool):
                raise ValueError(f"{key}: enabled is required")
            if key in sources:
                raise ValueError(f"{key}: defined more than once")
            if enabled_only and not definition["enabled"]:
                continue
            resolved = _resolve(definition)
            resolved["area"] = path.stem
            sources[key] = resolved
    return sources
