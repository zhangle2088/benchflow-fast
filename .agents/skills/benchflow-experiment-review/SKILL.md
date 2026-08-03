---
name: bff-experiment-review
description: Audit existing BenchFlow Fast rollout trajectories and experiment artifacts for health, isolation, provenance, and training-data readiness. Use only when the user explicitly asks to review trajectories, failed or timed-out runs, skill leakage, verifier isolation, reward hacking, or experiment publishability. Do not use for ordinary code review or release preparation.
---

# BFF Experiment Review

Review existing artifacts first. Do not rerun an experiment merely because an
artifact is incomplete; report the gap and rerun only when asked.

## Two separate verdicts

Do not conflate a valid benchmark rollout with publishable training data.

### Operational rollout health

A rollout is operationally healthy when:

- `result.json` is parseable and identifies task, Agent, model, runtime, timing,
  reward, and terminal status;
- `trajectory/acp_trajectory.jsonl` is complete enough to reconstruct the Agent
  attempt;
- the Agent received the intended prompt and workspace;
- verifier/oracle/credentials/task skills remained isolated by phase;
- the verifier scored the same workspace after Agent completion or timeout;
- failures are classified as Agent capability, contract/configuration, runtime,
  provider, or verifier failures.

An incorrect answer may be a healthy `fail`. A provider, credential, mount,
runtime, or verifier failure is not an Agent failure.

### Training-data readiness

Training data additionally requires recoverable provider request/response data,
token usage, and a valid `results.jsonl` row with `training_ready=true`.

Some native ACP Agents expose only the ACP trajectory and
`agent_native_acp` usage. Such a rollout may be operationally healthy, but it
must be marked `training_ready=false` with a reason and excluded from published
training data. Missing `llm_trajectory.jsonl` is therefore not automatically a
benchmark-release blocker.

## Review procedure

1. Enumerate the requested matrix by task, Agent, model, skill mode, trial, and
   runtime. Mark missing, duplicate, stale, and current slots.
2. Inspect raw configuration, result, trajectory, verifier, and training-row
   artifacts. Do not accept aggregate counts as sole evidence.
3. Check no-skill runs for task-skill leakage and with-skill runs for expected
   injection evidence.
4. Check paths, mounts, workspace hashes, runtime image/digest, setup hash,
   credential isolation, and verifier timing.
5. Investigate suspicious scores or hidden-file access as possible reward
   hacking.
6. Report separate operational-health and training-readiness verdicts.

## Report

Return, in order:

- blockers;
- matrix coverage and quarantined slots;
- artifact evidence with exact paths;
- operational verdict: healthy, healthy with quarantines, or unhealthy;
- training-data verdict: publishable, partially publishable, or not publishable;
- the smallest requested next action.

Do not commit, publish, delete artifacts, run tests, or launch replacement
experiments unless explicitly requested.
