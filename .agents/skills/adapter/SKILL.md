---
name: bff-adapter
description: Adapt an upstream benchmark or task collection to the BenchFlow Fast mounted-only task contract. Use only when the user explicitly asks to port, convert, or review a benchmark adapter for BFF.
---

# BFF Adapter

Adapt benchmark semantics, not the upstream execution machinery. Start by
deciding whether the source can be represented faithfully by BFF.

## Compatibility decision

A source is BFF-compatible only when all of these hold:

- Agent-visible inputs can be materialized as `environment/workspace/`.
- Stable dependencies fit a published BFF runtime image.
- Small task-specific initialization fits a bounded `environment/setup.sh`.
- The verifier and optional oracle can run after the Agent without being exposed
  during the Agent phase.
- The original score can be reproduced without Daytona, Modal, task-image build,
  privileged containers, or an incompatible custom harness.

If any condition fails, report the precise incompatibility. Do not silently
change benchmark semantics or add a fallback execution path.

## Conversion output

```text
<task-id>/
  task.md
  environment/
    workspace/
    setup.sh          # optional
    skills/           # optional
  oracle/             # optional
  verifier/
```

Preserve stable upstream task IDs, prompts, inputs, scoring rules, partial
credit, timeouts, and provenance. Keep hidden tests, answers, oracle logic,
verifier code, credentials, and task skills out of the workspace.

## Workflow

1. Record the source revision, task unit, original runner, verifier, score, and
   required services or executables.
2. State `supported` or `unsupported` under the BFF boundary, with reasons.
3. Convert the smallest representative task first.
4. Compare original and converted verifier outcomes on identical outputs when
   the user asks for parity verification.
5. Expand only after the representative task is accepted.

Do not run parity, tests, live Agents, or full benchmark matrices unless the
user explicitly requests them. Do not commit, publish, push, or create a PR
without explicit authorization.
