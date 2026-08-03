# Changelog

## 0.1.0 — 2026-08-03

Initial BenchFlow Fast release.

### Added

- Mounted-only BFF task contract based on `task.md` and
  `environment/workspace/`.
- Apple Container and Docker runtimes with identical bind-mount semantics.
- Prebuilt universal ACP runtime image for `linux/arm64` and `linux/amd64`.
- Fail-fast workspace, workdir, setup, skill, oracle, verifier, and credential
  isolation checks.
- Optional `environment/setup.sh` with timeout, logs, and reproducibility hash.
- Runtime image, workspace, setup, Agent version, trajectory, usage, verifier,
  and final workspace artifacts.
- Public `bff` and `benchflow-fast` commands and the independent
  `benchflow-fast` Python distribution.

### Changed

- The public CLI exposes one evaluation path: `bff eval run`.
- Tasks use a workspace-first mounted contract and never build task images.
- Project skills are limited to four explicit BFF workflows.

### Removed

- Public `bench` and `benchflow` command aliases.
- Public build/auto provisioning and task Dockerfile fallback.
- Daytona, Modal, AgentCore, internal-preview, and upstream integration release
  surfaces.

## Upstream history

BFF is derived from Apache-2.0-licensed BenchFlow at
`benchflow-ai/benchflow@cf656179`. Pre-fork release history remains available in
the [upstream changelog](https://github.com/benchflow-ai/benchflow/blob/main/CHANGELOG.md).
