"""Fast command aliases whose evaluation default is mounted provisioning."""

from __future__ import annotations

from benchflow.cli.main import app

FAST_DEFAULT_MAP = {
    "eval": {
        "run": {"provisioning": "mounted"},
        "create": {"provisioning": "mounted"},
    }
}


def main() -> None:
    app(default_map=FAST_DEFAULT_MAP)
