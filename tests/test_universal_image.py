from benchflow.universal_image import UNIVERSAL_AGENTS


def test_agent_probe_keeps_npm_cache_outside_mounted_workspace() -> None:
    """Guards the Phase 1 mounted validation fix after commit 66f63242.

    A task whose workdir is ``/root`` mounts its workspace over root's home, so
    npm's default ``~/.npm`` cache would otherwise be recovered as task output.
    """
    for agent in UNIVERSAL_AGENTS.values():
        assert agent.probe_command.startswith(
            "NPM_CONFIG_CACHE=/tmp/benchflow-npm-cache "
        )
