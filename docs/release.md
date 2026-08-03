# BenchFlow Fast Release

BFF has one public release channel. A matching `v<version>` tag on a commit
contained in `main` triggers `.github/workflows/public-release.yml`.

The workflow publishes, as one release:

- `benchflow-fast==<version>` to PyPI;
- `ghcr.io/zhangle2088/benchflow-fast-acp:<version>` and `:latest` for
  `linux/arm64` and `linux/amd64`;
- a GitHub Release containing the Python distributions and runtime image digest.

## Install

Python 3.12 or newer is required.

```bash
uv tool install --python 3.12 --upgrade benchflow-fast
bff --version
```

The long command is equivalent:

```bash
benchflow-fast --version
```

For a reproducible runtime, pull or pass the immutable digest recorded in the
GitHub Release:

```bash
docker pull ghcr.io/zhangle2088/benchflow-fast-acp@sha256:<digest>
```

## Release flow

1. Finish the scoped release branch and open a PR to `main`.
2. Complete human review and merge without pushing directly to `main`.
3. Confirm `pyproject.toml` contains the intended final version.
4. Push the matching `v<version>` tag on the merged commit.
5. Confirm the workflow published both image architectures, PyPI artifacts,
   image digest, and GitHub Release.
6. Verify installation as a cold user.

## One-time setup

Configure PyPI Trusted Publishing for:

| Field | Value |
|---|---|
| Owner | `zhangle2088` |
| Repository | `benchflow-fast` |
| Workflow | `public-release.yml` |
| Environment | `pypi-public` |

Create the matching protected GitHub environment `pypi-public`. GHCR uses the
workflow's `GITHUB_TOKEN` with `packages: write`; no registry password is
stored.

Do not tag a release branch. The workflow rejects a tag whose commit is not in
`origin/main`.
