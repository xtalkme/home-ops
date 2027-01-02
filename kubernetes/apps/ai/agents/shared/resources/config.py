"""Writes the settings of one agent: config.yaml, plus <agent>.yaml if it exists.

Usage: config.py <agent> <model>
"""

import pathlib
import sys

import yaml

SOURCE = pathlib.Path("/config")
TARGET = pathlib.Path("/opt/data/config.yaml")


def merge(base, extra):
    for key, value in extra.items():
        if value is None:
            base.pop(key, None)
        elif isinstance(value, dict) and isinstance(base.get(key), dict):
            merge(base[key], value)
        else:
            base[key] = value
    return base


agent, model = sys.argv[1:]
text = (SOURCE / "config.yaml").read_text()
config = yaml.safe_load(text.replace("@AGENT@", agent).replace("@MODEL@", model))
extra = SOURCE / f"{agent}.yaml"
if extra.exists():
    config = merge(config, yaml.safe_load(extra.read_text()))
TARGET.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True))
TARGET.chmod(0o600)
