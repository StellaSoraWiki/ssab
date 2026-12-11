# SPDX-License-Identifier: CC0-1.0

"""Load repository settings and operator configuration."""

import os
from pathlib import Path

from dotenv import load_dotenv
import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_local_config(path=ROOT / ".env"):
    """Load local settings, preserving variables set by the caller."""
    load_dotenv(path, override=False)


def load_flags(area, override_dir=None):
    """Load one area and overlay settings from its optional override file."""
    filename = f"{area}.yaml"
    with (ROOT / "flags" / filename).open(encoding="utf-8") as stream:
        defaults = yaml.safe_load(stream)

    def overlay(settings, overrides):
        if not isinstance(overrides, dict):
            raise ValueError(f"{filename}: overrides must be a mapping")
        for key, value in overrides.items():
            if key not in settings:
                raise ValueError(f"{filename}: unknown setting {key}")
            default = settings[key]
            if isinstance(default, dict):
                if not isinstance(value, dict):
                    raise ValueError(f"{filename}: {key} must be a mapping")
                overlay(default, value)
            else:
                if isinstance(default, bool) and not isinstance(value, bool):
                    raise ValueError(f"{filename}: {key} must be a boolean")
                settings[key] = value

    directory = (
        override_dir if override_dir is not None else os.getenv("SSAB_FLAGS_DIR")
    )
    if directory:
        path = Path(directory) / filename
        if path.exists():
            with path.open(encoding="utf-8") as stream:
                overrides = yaml.safe_load(stream)
                if overrides is not None:
                    overlay(defaults, overrides)
    return defaults


load_local_config()
