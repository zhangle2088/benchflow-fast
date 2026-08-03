---
schema_version: '1.3'
verifier:
  type: test-script
  timeout_sec: 30
agent:
  timeout_sec: 30
sandbox:
  workdir: /workspace
---

This task must never reach Agent execution because setup times out.
