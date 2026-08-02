"""BenchFlow Fast workspace provisioning primitives.

Phase 1 deliberately supports one mounted runtime: an Apple Container using a
prebuilt image and a task-authored ``environment/workspace`` directory.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

PROVISIONING_BUILD = "build"
PROVISIONING_MOUNTED = "mounted"
PROVISIONING_AUTO = "auto"
PROVISIONING_MODES = frozenset(
    {PROVISIONING_BUILD, PROVISIONING_MOUNTED, PROVISIONING_AUTO}
)

DEFAULT_RUNTIME_IMAGE = "benchflow-fast-acp:dev-arm64"


@dataclass(frozen=True)
class WorkspaceMount:
    """A rollout-private host workspace bound to a container path."""

    source: Path
    target: str
    runtime_root: Path
    workspace_hash: str


def normalize_provisioning(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in PROVISIONING_MODES:
        choices = ", ".join(sorted(PROVISIONING_MODES))
        raise ValueError(f"provisioning must be one of: {choices}")
    return normalized


def validate_mounted_workdir(workdir: str | None) -> str:
    if not workdir:
        raise ValueError(
            "mounted provisioning requires task sandbox.workdir; "
            "use --provisioning build for this task"
        )
    path = PurePosixPath(workdir)
    if not path.is_absolute() or path == PurePosixPath("/") or ".." in path.parts:
        raise ValueError(
            "mounted provisioning requires sandbox.workdir to be an absolute, "
            f"non-root container path; got {workdir!r}"
        )
    return str(path)


def _iter_workspace(source: Path):
    """Yield safe directories/files without following links."""

    for root, dirnames, filenames in os.walk(source, followlinks=False):
        root_path = Path(root)
        for name in sorted(dirnames):
            path = root_path / name
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise ValueError(f"workspace must not contain symlinks: {path}")
            if not stat.S_ISDIR(mode):
                raise ValueError(f"workspace contains unsupported entry: {path}")
            yield path, True
        for name in sorted(filenames):
            path = root_path / name
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise ValueError(f"workspace must not contain symlinks: {path}")
            if not stat.S_ISREG(mode):
                raise ValueError(f"workspace contains unsupported entry: {path}")
            yield path, False


def _workspace_digest(source: Path) -> str:
    digest = hashlib.sha256()
    for path, is_dir in _iter_workspace(source):
        relative = path.relative_to(source).as_posix()
        digest.update(("d\0" if is_dir else "f\0").encode())
        digest.update(relative.encode())
        digest.update(b"\0")
        if not is_dir:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _runtime_parent() -> Path:
    configured = os.environ.get("BENCHFLOW_FAST_TMPDIR")
    if configured:
        parent = Path(configured).expanduser()
    elif Path("/private/tmp").is_dir():
        parent = Path("/private/tmp/benchflow-fast")
    else:
        parent = Path(tempfile.gettempdir()) / "benchflow-fast"
    parent.mkdir(parents=True, exist_ok=True)
    return parent


def materialize_workspace(task_path: Path, workdir: str | None) -> WorkspaceMount:
    """Copy the task-authored workspace into a rollout-private temp directory."""

    target = validate_mounted_workdir(workdir)
    source = task_path / "environment" / "workspace"
    if source.is_symlink() or not source.is_dir():
        raise ValueError(
            "mounted provisioning requires a real environment/workspace directory "
            f"in {task_path}; use --provisioning build for this task"
        )

    workspace_hash = _workspace_digest(source)
    runtime_root = Path(
        tempfile.mkdtemp(prefix=f"{task_path.name}-", dir=_runtime_parent())
    )
    destination = runtime_root / "workspace"
    try:
        shutil.copytree(source, destination, symlinks=False)
    except BaseException:
        shutil.rmtree(runtime_root, ignore_errors=True)
        raise
    return WorkspaceMount(destination, target, runtime_root, workspace_hash)


def collect_workspace(mount: WorkspaceMount, rollout_dir: Path) -> Path:
    """Persist regular workspace files under ``jobs/.../artifacts/workspace``."""

    destination = rollout_dir / "artifacts" / "workspace"
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    for path, is_dir in _iter_workspace(mount.source):
        relative = path.relative_to(mount.source)
        output = destination / relative
        if is_dir:
            output.mkdir(parents=True, exist_ok=True)
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, output)
    return destination
