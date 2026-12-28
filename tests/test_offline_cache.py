"""Unit tests for host-mounted read-only offline package cache support."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchflow.offline_cache import (
    OFFLINE_CACHE_CONTAINER_MOUNT,
    OFFLINE_CACHE_ENV_VAR,
    build_offline_cache_env,
    read_offline_cache_manifest_digest,
    resolve_offline_cache_dir,
)
from benchflow.sandbox.protocol import BindMount


def test_resolve_offline_cache_dir_explicit_and_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(OFFLINE_CACHE_ENV_VAR, raising=False)
    assert resolve_offline_cache_dir(None) is None

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    assert resolve_offline_cache_dir(cache_dir) == cache_dir.resolve()

    monkeypatch.setenv(OFFLINE_CACHE_ENV_VAR, str(cache_dir))
    assert resolve_offline_cache_dir(None) == cache_dir.resolve()

    explicit_dir = tmp_path / "explicit"
    explicit_dir.mkdir()
    assert resolve_offline_cache_dir(explicit_dir) == explicit_dir.resolve()


def test_resolve_offline_cache_dir_validates_existence(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError):
        resolve_offline_cache_dir(missing)

    not_a_dir = tmp_path / "file.txt"
    not_a_dir.write_text("hi")
    with pytest.raises(ValueError, match="must be a directory"):
        resolve_offline_cache_dir(not_a_dir)


def test_build_offline_cache_env_populates_present_subdirs(tmp_path: Path) -> None:
    env_empty = build_offline_cache_env(tmp_path)
    assert env_empty == {"BENCHFLOW_OFFLINE_CACHE": OFFLINE_CACHE_CONTAINER_MOUNT}

    (tmp_path / "wheels").mkdir()
    (tmp_path / "playwright-browsers").mkdir()
    (tmp_path / "npm-cache").mkdir()

    env_full = build_offline_cache_env(tmp_path)
    assert env_full["BENCHFLOW_OFFLINE_CACHE"] == OFFLINE_CACHE_CONTAINER_MOUNT
    assert env_full["UV_FIND_LINKS"] == f"{OFFLINE_CACHE_CONTAINER_MOUNT}/wheels"
    assert env_full["UV_OFFLINE"] == "1"
    assert env_full["UV_LINK_MODE"] == "copy"
    assert env_full["PIP_NO_INDEX"] == "1"
    assert env_full["PIP_FIND_LINKS"] == f"{OFFLINE_CACHE_CONTAINER_MOUNT}/wheels"
    assert (
        env_full["PLAYWRIGHT_BROWSERS_PATH"]
        == f"{OFFLINE_CACHE_CONTAINER_MOUNT}/playwright-browsers"
    )
    assert env_full["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] == "1"
    assert env_full["npm_config_cache"] == f"{OFFLINE_CACHE_CONTAINER_MOUNT}/npm-cache"
    assert env_full["npm_config_offline"] == "true"


def test_read_offline_cache_manifest_digest(tmp_path: Path) -> None:
    assert read_offline_cache_manifest_digest(tmp_path) is None
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"version": 1}))
    digest = read_offline_cache_manifest_digest(tmp_path)
    assert digest is not None and digest.startswith("sha256:")


def test_apple_container_mounted_host_path_skips_readonly_mounts(tmp_path: Path) -> None:
    from benchflow.sandbox.apple_container import AppleContainerSandbox
    from benchflow.task.config import SandboxConfig

    ws = tmp_path / "ws"
    ws.mkdir()
    cache = tmp_path / "cache"
    cache.mkdir()
    env_dir = tmp_path / "env"
    env_dir.mkdir()

    sandbox = AppleContainerSandbox(
        environment_dir=env_dir,
        environment_name="demo",
        session_id="demo-1",
        rollout_paths=None,
        task_env_config=SandboxConfig(docker_image="benchflow-fast-acp:dev"),
        bind_mounts=[
            BindMount(source=ws, target="/app", read_only=False),
            BindMount(
                source=cache,
                target=OFFLINE_CACHE_CONTAINER_MOUNT,
                read_only=True,
            ),
        ],
    )
    assert sandbox._mounted_host_path("/app/file.txt") == (ws / "file.txt").resolve()
    assert sandbox._mounted_host_path(f"{OFFLINE_CACHE_CONTAINER_MOUNT}/wheels") is None
