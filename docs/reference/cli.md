# BFF CLI Reference

BenchFlow Fast exposes two equivalent commands:

```text
bff
benchflow-fast
```

The public CLI has one execution command:

```text
bff eval run
```

It always uses mounted provisioning. The upstream `bench`, `benchflow`, build,
auto, Daytona, Modal, hosted-environment, and task-Dockerfile paths are not part
of the BFF CLI.

## Basic command

```bash
bff eval run \
  --tasks-dir <task-or-tasks-dir> \
  --agent <agent> \
  --model <model> \
  --sandbox apple-container|docker \
  --runtime-image <image-ref> \
  --skill-mode no-skill|with-skill \
  --jobs-dir <output-dir>
```

`--tasks-dir`, `--agent`, `--model`, and `--sandbox` should be explicit for a
reproducible run. The development image default is
`benchflow-fast-acp:dev`; released experiments should use a published digest.

## BFF options

| Option | Meaning |
|---|---|
| `--tasks-dir PATH` | Local BFF task or task collection |
| `--config PATH` | YAML run config; CLI runtime options still override it |
| `--agent NAME` | ACP Agent registered in the package |
| `--model ID` | Model/provider identifier |
| `--reasoning-effort LEVEL` | Agent reasoning level when supported |
| `--sandbox apple-container\|docker` | Mounted runtime backend |
| `--runtime-image REF` | Prebuilt universal runtime image |
| `--skill-mode no-skill\|with-skill` | Task skill posture |
| `--setup-timeout SECONDS` | `environment/setup.sh` budget; default `300` |
| `--jobs-dir PATH` | Job artifact root |
| `--concurrency N` | Concurrent rollouts |
| `--agent-env KEY=VALUE` | Explicit Agent environment value; repeatable |

The shared upstream parser may display additional advanced flags. They are not
part of BFF's supported surface unless the BFF guide documents them.

## Rejected paths

- `--provisioning` is rejected; BFF never selects build or auto.
- `--source-env` is rejected; BFF runs its own mounted task contract.
- Any sandbox other than Apple Container or Docker is rejected before rollout.
- `--context-root`, `--base-image-override`, environment manifests, and
  environment state are rejected on the mounted path.
- A task without a valid `task.md`, `environment/workspace/`, verifier, or
  absolute non-root `sandbox.workdir` fails before Agent launch.

## Results and exit status

Each rollout records its final workspace under `artifacts/workspace/`, setup
evidence under `setup/`, and the normal result, summary, trajectory, usage, and
verifier artifacts under the selected jobs directory.

- Exit `0`: requested evaluations completed without run errors.
- Exit `1`: task/configuration, runtime, Agent, or verifier error.
- Exit `2`: invalid CLI usage.

See [BenchFlow Fast 使用指南](../benchflow-fast.md) for the task contract,
runtime setup, authentication, and troubleshooting.
