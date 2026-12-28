"""Host-mounted read-only offline package & asset cache support for BenchFlow Fast.

Allows a single universal runtime image to serve offline Docker / Apple
Container rollouts across tasks with conflicting Python/JS dependency versions:

    offline-cache/
      manifest.json          # optional reproducibility manifest
      wheels/                # flat PyPI wheelhouse (--find-links, multi-version)
      npm-cache/             # npm offline cache
      playwright-browsers/   # pre-downloaded Playwright browser binaries
      go-mod-cache/          # Go module cache
      assets/                # named task-specific immutable assets (e.g. trivy.db)

Mounted read-only inside the container at ``/opt/benchflow-offline-cache``.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

OFFLINE_CACHE_ENV_VAR = "BENCHFLOW_OFFLINE_CACHE_DIR"
OFFLINE_CACHE_CONTAINER_MOUNT = "/opt/benchflow-offline-cache"


def resolve_offline_cache_dir(explicit: str | Path | None = None) -> Path | None:
    """Resolve and validate the host offline-cache directory, if configured."""

    raw = explicit if explicit is not None else os.environ.get(OFFLINE_CACHE_ENV_VAR)
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    path = Path(text).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"offline_cache_dir does not exist: {path}")
    if not path.is_dir():
        raise ValueError(f"offline_cache_dir must be a directory: {path}")
    return path


def build_offline_cache_env(
    host_cache_dir: Path,
    *,
    container_mount: str = OFFLINE_CACHE_CONTAINER_MOUNT,
) -> dict[str, str]:
    """Build container environment variables for a mounted offline cache."""

    env: dict[str, str] = {
        "BENCHFLOW_OFFLINE_CACHE": container_mount,
    }
    if (host_cache_dir / "wheels").is_dir():
        wheels_path = f"{container_mount}/wheels"
        env.update(
            {
                "UV_FIND_LINKS": wheels_path,
                "UV_OFFLINE": "1",
                "UV_LINK_MODE": "copy",
                "PIP_NO_INDEX": "1",
                "PIP_FIND_LINKS": wheels_path,
            }
        )
    if (host_cache_dir / "playwright-browsers").is_dir():
        env.update(
            {
                "PLAYWRIGHT_BROWSERS_PATH": f"{container_mount}/playwright-browsers",
                "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1",
            }
        )
    if (host_cache_dir / "npm-cache").is_dir():
        env.update(
            {
                "npm_config_cache": f"{container_mount}/npm-cache",
                "npm_config_offline": "true",
            }
        )
    return env


def read_offline_cache_manifest_digest(host_cache_dir: Path) -> str | None:
    """Return ``sha256:<hex>`` of ``manifest.json`` inside the offline cache, if present."""

    manifest_path = host_cache_dir / "manifest.json"
    if not manifest_path.is_file():
        return None
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    return f"sha256:{digest}"
