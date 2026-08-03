from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from benchflow.cli.fast import FAST_DEFAULT_MAP
from benchflow.eval_plan import EvalCreateRequest, EvalPlanError, build_eval_plan
from benchflow.provisioning import (
    DEFAULT_RUNTIME_IMAGE,
    materialize_workspace,
)


def _task(tmp_path: Path) -> Path:
    task = tmp_path / "task"
    workspace = task / "environment" / "workspace"
    workspace.mkdir(parents=True)
    (workspace / "input.txt").write_text("hello")
    return task


def test_materialize_workspace_is_private_and_deterministic(tmp_path: Path) -> None:
    task = _task(tmp_path)
    first = materialize_workspace(task, "/workspace")
    second = materialize_workspace(task, "/workspace")
    try:
        assert first.source != second.source
        assert (first.source / "input.txt").read_text() == "hello"
        assert first.workspace_hash == second.workspace_hash
        (first.source / "input.txt").write_text("changed")
        assert (task / "environment/workspace/input.txt").read_text() == "hello"
    finally:
        shutil.rmtree(first.runtime_root, ignore_errors=True)
        shutil.rmtree(second.runtime_root, ignore_errors=True)


def test_materialize_workspace_rejects_symlink(tmp_path: Path) -> None:
    task = _task(tmp_path)
    (task / "environment/workspace/link").symlink_to("input.txt")
    with pytest.raises(ValueError, match="symlinks"):
        materialize_workspace(task, "/workspace")


@pytest.mark.parametrize("workdir", [None, "relative", "/"])
def test_materialize_workspace_rejects_unsafe_workdir(
    tmp_path: Path, workdir: str | None
) -> None:
    with pytest.raises(ValueError, match="workdir"):
        materialize_workspace(_task(tmp_path), workdir)


def test_mounted_plan_selects_apple_container_and_default_image() -> None:
    plan = build_eval_plan(EvalCreateRequest(provisioning="mounted"))
    assert plan.eval_environment == "apple-container"
    assert plan.request.runtime_image == DEFAULT_RUNTIME_IMAGE


def test_fast_aliases_default_to_mounted() -> None:
    assert FAST_DEFAULT_MAP["eval"]["run"]["provisioning"] == "mounted"
    assert FAST_DEFAULT_MAP["eval"]["create"]["provisioning"] == "mounted"


def test_auto_is_reserved_for_phase_two() -> None:
    with pytest.raises(EvalPlanError, match="Phase 2"):
        build_eval_plan(EvalCreateRequest(provisioning="auto"))
