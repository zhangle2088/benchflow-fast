"""Install and verify the pinned Agent set for the universal ACP image."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from pathlib import Path

from benchflow.agents.registry import AGENTS
from benchflow.universal_image import UNIVERSAL_AGENTS

MANIFEST_PATH = Path("/opt/benchflow-fast/image-manifest.json")


def validate_registry() -> None:
    """Prevent the image inventory from drifting from the Agent registry."""

    for name, spec in UNIVERSAL_AGENTS.items():
        config = AGENTS.get(name)
        if config is None:
            raise RuntimeError(f"Agent registry is missing {name}")
        if spec.package_spec not in config.install_cmd:
            raise RuntimeError(
                f"Agent registry pin for {name} does not contain {spec.package_spec}"
            )


def run_shell(command: str) -> None:
    subprocess.run(["bash", "-o", "pipefail", "-c", command], check=True)


def verify_agents() -> None:
    for spec in UNIVERSAL_AGENTS.values():
        run_shell(spec.probe_command)
    required_paths = (
        "/opt/benchflow/bin/codex-acp",
        "/opt/benchflow/bin/claude-agent-acp",
        "/opt/benchflow/bin/opencode",
        "/opt/benchflow/bin/opencode-proxy",
    )
    for path in required_paths:
        if not Path(path).is_file():
            raise RuntimeError(f"universal image is missing required path: {path}")


def install_agents() -> None:
    for name in UNIVERSAL_AGENTS:
        run_shell(AGENTS[name].install_cmd)


def write_manifest() -> None:
    payload = {
        "profile": "core-arm64",
        "architecture": platform.machine(),
        "agents": {
            name: {"package": spec.package, "version": spec.version}
            for name, spec in UNIVERSAL_AGENTS.items()
        },
        "workspace": "task-authored bind mount",
        "shared_cache": False,
    }
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(payload, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="Only validate installed paths and package versions.",
    )
    args = parser.parse_args()

    validate_registry()
    if not args.check:
        install_agents()
    verify_agents()
    if not args.check:
        write_manifest()


if __name__ == "__main__":
    main()
