---
schema_version: '1.3'
verifier:
  type: test-script
  timeout_sec: 30
agent:
  timeout_sec: 30
sandbox:
  workdir: /workspace
  required_executables: [sh]
---

Copy `setup-ready.txt` to `answer.txt`.
