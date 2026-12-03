"""Where data and config live. Linux: XDG folders. macOS: ~/Library/Application Support.

XDG_DATA_HOME / XDG_CONFIG_HOME win on every platform when set (tests use them).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

IS_MAC = sys.platform == "darwin"
MAC_HOME = Path.home() / "Library" / "Application Support" / "twomin"


def data_dir() -> Path:
    if "XDG_DATA_HOME" in os.environ:
        return Path(os.environ["XDG_DATA_HOME"]) / "twomin"
    return MAC_HOME if IS_MAC else Path.home() / ".local/share" / "twomin"


def config_file() -> Path:
    if "XDG_CONFIG_HOME" in os.environ:
        return Path(os.environ["XDG_CONFIG_HOME"]) / "twomin" / "config.toml"
    return (MAC_HOME if IS_MAC else Path.home() / ".config" / "twomin") / "config.toml"
