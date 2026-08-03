---
name: bff
description: Operate BenchFlow Fast (BFF) mounted-only benchmarks. Use only when the user explicitly asks to run a BFF evaluation, author or validate a BFF task, or inspect BFF run artifacts. Do not use for routine code, documentation, test, or generic BenchFlow questions.
---

# BenchFlow Fast

Use the shortest path that satisfies the request. Do not turn an explanation or
read-only inspection into an experiment.

## Supported boundary

- Commands: `bff` and `benchflow-fast`.
- Provisioning: mounted-only; never build a task image and never fall back.
- Runtimes: `apple-container` and `docker` only.
- Unsupported: `auto`, Daytona, Modal, and task Dockerfiles.
- Results from experiments belong under `sci-eval/jobs/` unless the user gives a
  different location.

## BFF task contract

```text
tasks/<task-id>/
  task.md
  environment/
    workspace/       # required; complete initial Agent workspace
    setup.sh         # optional; small task-specific setup
    skills/          # optional; injected only in with-skill mode
  oracle/
  verifier/
```

Require an absolute, non-root `sandbox.workdir`. Reject symlinks, special files,
credential material, oracle/verifier content, and task skills inside the
workspace. Each rollout receives an independent writable copy.

## Run workflow

When the user explicitly asks to run an experiment:

1. Inspect the task contract, selected runtime, runtime image, Agent, model, and
   output directory.
2. Confirm the credential actually works with the provider; a value present in
   `.env` is not proof. Never print secret values.
3. Run only the requested task or matrix. Do not add unrelated tests, lint, or
   type checks.
4. Report the command, artifact root, runtime image/digest, outcome, and any
   failure category.

Typical command:

```bash
uv run bff eval run \
  --tasks-dir <task-dir> \
  --agent <agent> \
  --model <model> \
  --sandbox apple-container|docker \
  --runtime-image <image-ref> \
  --jobs-dir sci-eval/jobs/<job-name>
```

For task authoring, implement only the BFF task contract requested by the user.
For result inspection, read existing artifacts and do not rerun unless asked.

## Safety

- Do not commit, push, open a PR, publish, or delete run data unless explicitly
  requested.
- Do not run tests, lint, type checks, or broad validation unless explicitly
  requested.
- Fail closed when the mounted contract or isolation requirements are not met.
