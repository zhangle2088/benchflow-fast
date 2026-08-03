---
name: bff-release
description: Prepare or publish a BenchFlow Fast release, including its short-lived branch and PR, multi-architecture GHCR runtime image, Python package, GitHub Release, version notes, and install documentation. Use only when the user explicitly asks for BFF release preparation or publication.
---

# BFF Release

Use the repository's current `docs/benchflow-fast-design.md`, workflows, and
package metadata as the source of truth. Do not reuse upstream BenchFlow
release assumptions.

## Release boundary

- Repository: `zhangle2088/benchflow-fast`.
- Python distribution: `benchflow-fast`.
- Commands: `bff` and `benchflow-fast`.
- Runtime image: GHCR, `linux/arm64` and `linux/amd64`, with immutable digest
  recorded.
- Supported runtimes: Apple Container and Docker only.

## Authorization boundary

A request to inspect, plan, or prepare a checklist does not authorize commits,
pushes, PR creation, tags, package publication, image publication, or releases.
Perform each external or irreversible action only when the user explicitly asks
for it. Never push or force-push directly to `main`.

## Workflow

1. Inspect the dirty worktree, current branch, version, remotes, release
   workflows, package metadata, image build files, and documentation.
2. Finish only the Phase 3 cleanup explicitly in scope, preserving unrelated
   changes.
3. When authorized, create a short-lived branch from the intended `main`
   revision and make scoped commits.
4. Run only the tests, lint, type checks, image builds, or smoke experiments the
   user explicitly requests. Report any unverified gate plainly.
5. When authorized, open a PR for human review; merge only after approval.
6. When authorized, publish both GHCR architectures and record the resulting
   immutable digest.
7. When authorized, publish the Python package and GitHub Release, then verify
   cold-user installation instructions and released artifact identities.

## Release evidence

Report the branch and commit, PR, version, package artifact, GHCR tags and
digest, supported architectures, GitHub Release, installation commands, and any
gate not run or not passed.

Never infer that an upstream workflow is safe for BFF. Inspect it before use,
and stop for user direction if fixing it would materially expand the requested
scope.
