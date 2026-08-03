from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from benchflow.agents.credentials import remove_credential_files
from benchflow.agents.registry import AGENTS
from benchflow.rollout import Rollout


@pytest.mark.asyncio
async def test_codex_subscription_auth_is_removed_from_sandbox() -> None:
    """Guards the Phase 1 interrupted-run fix after commit 66f63242."""
    env = AsyncMock()
    env.exec.return_value = SimpleNamespace(return_code=0, stdout="", stderr="")

    await remove_credential_files(
        env,
        "codex-acp",
        AGENTS["codex-acp"],
        "gpt-5.4-mini",
        "/home/agent",
    )

    command = env.exec.await_args.args[0]
    assert command.startswith("rm -f -- ")
    assert "/home/agent/.codex/auth.json" in command
    assert env.exec.await_args.kwargs == {"user": "root", "timeout_sec": 10}


@pytest.mark.asyncio
async def test_verify_scrubs_credentials_before_publishing_verifier_material(
    monkeypatch,
) -> None:
    """Guards verifier isolation in the Phase 1 fix after commit 66f63242."""
    order: list[str] = []
    rollout = Rollout.__new__(Rollout)
    rollout._config = SimpleNamespace(primary_agent="codex-acp")
    rollout._trajectory = [{"type": "agent_message", "text": "done"}]
    rollout._rollout_paths = SimpleNamespace(agent_dir=SimpleNamespace())
    rollout._env = AsyncMock()

    async def disconnect() -> None:
        order.append("disconnect")

    async def remove_credentials() -> None:
        order.append("credentials")

    async def publish(*_args, **_kwargs) -> None:
        order.append("publish")
        raise RuntimeError("stop after ordering probe")

    rollout.disconnect = disconnect
    rollout._remove_agent_credentials = remove_credentials
    monkeypatch.setattr("benchflow.rollout._publish_trajectory_for_verifier", publish)

    with pytest.raises(RuntimeError, match="ordering probe"):
        await rollout.verify()

    assert order == ["disconnect", "credentials", "publish"]
