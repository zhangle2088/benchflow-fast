"""Credential file writing into the agent sandbox.

Single home for "writes a file under the agent's credential dir":
    - upload_credential       core helper: stage tmpfile, upload to container
    - write_credential_files  agent + provider credential files (cf. AgentConfig)
    - write_gemini_vertex_settings  ~/.gemini/settings.json for Vertex backend
    - upload_subscription_auth  host login files (e.g. ~/.claude/.credentials.json)

The Gemini Vertex settings helper lives here (not in _agent_env.py) so the
module has a single coherent role and zero horizontal imports between phase
modules. Putting it elsewhere creates a two-way cycle with upload_credential.

Does not own:
    - Resolving which env vars become credentials — see _agent_env.py
    - Detecting whether host subscription auth is available — see
      _agent_env.check_subscription_auth (read-only filesystem probe)
"""

import json
import logging
import os
import shlex
import tempfile
from pathlib import Path

from benchflow.agents.registry import AGENTS

logger = logging.getLogger(__name__)


def _owner_from_home(cred_home: str) -> str | None:
    """Return sandbox username for /home/<user> credential homes."""
    parts = Path(cred_home).parts
    if len(parts) == 3 and parts[0] == "/" and parts[1] == "home":
        return parts[2]
    return None


async def upload_credential(
    env,
    path: str,
    content: str,
    *,
    owner: str | None = None,
) -> None:
    """Write a credential file into the container via upload_file."""
    parent = path.rsplit("/", 1)[0]
    await env.exec(f"mkdir -p {shlex.quote(parent)}", timeout_sec=10)
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        f.write(content)
        tmp_path = f.name
    try:
        await env.upload_file(tmp_path, path)
    finally:
        os.unlink(tmp_path)
    if owner:
        q_owner = shlex.quote(owner)
        owner_home = f"/home/{owner}/"
        owned_root = parent
        if path.startswith(owner_home):
            first_child = path[len(owner_home) :].split("/", 1)[0]
            owned_root = f"{owner_home}{first_child}"
        q_owned_root = shlex.quote(owned_root)
        q_path = shlex.quote(path)
        await env.exec(
            f"chown -R {q_owner}:{q_owner} {q_owned_root} && chmod 600 {q_path}",
            timeout_sec=10,
        )


async def write_credential_files(
    env,
    agent: str,
    agent_env: dict,
    agent_cfg,
    model: str | None,
    cred_home: str,
) -> None:
    """Write credential files into container from agent + provider configs.

    Two schemas live side by side intentionally — do not unify until a 3rd
    pattern appears. Today: 1 agent (codex `template`-wraps a raw key) + 2
    providers (vertex `post_env`-points GOOGLE_APPLICATION_CREDENTIALS at the
    written file). Same op shape, different intent (compile-time value
    transform vs. runtime env side effect). Provider list is `list[dict]`,
    agent list is `list[CredentialFile]` dataclass — keep dict access vs.
    attribute access straight when editing the loops below.
    """
    # Provider credential files (e.g. GCP ADC for Vertex)
    owner = _owner_from_home(cred_home)
    if model:
        from benchflow.agents.providers import find_provider

        _prov = find_provider(model)
        if _prov:
            _, _prov_cfg = _prov
            for cf in _prov_cfg.credential_files:
                value = agent_env.get(cf["env_source"])
                if value:
                    path = cf["path"].format(home=cred_home)
                    await upload_credential(env, path, value, owner=owner)
                    for k, v in cf.get("post_env", {}).items():
                        agent_env.setdefault(k, v.format(home=cred_home))
                    logger.info("Provider credential file written: %s", path)

    # Gemini CLI needs settings.json to use Vertex AI backend
    await write_gemini_vertex_settings(env, agent, model, cred_home)

    # Agent credential files (e.g. codex auth.json)
    if (
        agent == "codex-acp"
        and "OPENAI_API_KEY" not in agent_env
        and agent_env.get("CODEX_AUTH_JSON")
    ):
        path = f"{cred_home}/.codex/auth.json"
        await upload_credential(env, path, agent_env["CODEX_AUTH_JSON"], owner=owner)
        logger.info("Agent credential file written: %s", path)
        return

    if agent_cfg and agent_cfg.credential_files:
        for cf in agent_cfg.credential_files:
            value = agent_env.get(cf.env_source)
            if value:
                content = cf.template.format(value=value) if cf.template else value
                path = cf.path.format(home=cred_home)
                await upload_credential(env, path, content, owner=owner)
                logger.info("Agent credential file written: %s", path)


async def write_gemini_vertex_settings(
    env,
    agent: str,
    model: str | None,
    cred_home: str,
) -> None:
    """Write ~/.gemini/settings.json to select Vertex AI backend.

    Gemini CLI defaults to API key auth. When a google-vertex/ model is
    used, we must write settings.json with selectedType=vertex-ai so the
    CLI uses ADC instead of looking for GEMINI_API_KEY.

    No conflict with upload_subscription_auth: Vertex models have
    infer_env_key_for_model() return None, so subscription auth is
    never triggered for Vertex — the two paths are mutually exclusive.
    """
    if not model or agent != "gemini":
        return
    from benchflow.agents.registry import is_vertex_model

    if not is_vertex_model(model):
        return
    settings = json.dumps(
        {"security": {"auth": {"selectedType": "vertex-ai"}}},
    )
    path = f"{cred_home}/.gemini/settings.json"
    await upload_credential(env, path, settings, owner=_owner_from_home(cred_home))
    logger.info("Gemini Vertex settings written: %s", path)


async def upload_subscription_auth(
    env,
    agent: str,
    cred_home: str,
    model: str | None = None,
) -> None:
    """Upload host subscription auth files into the container.

    Called when _BENCHFLOW_SUBSCRIPTION_AUTH is set, meaning no API key
    was provided but a host auth file was detected.
    """
    agent_cfg = AGENTS.get(agent)
    if not agent_cfg or not agent_cfg.subscription_auth:
        return
    owner = _owner_from_home(cred_home)
    for f in agent_cfg.subscription_auth.files:
        host_path = Path(f.host_path).expanduser()
        if not host_path.is_file():
            continue
        container_path = f.container_path.format(home=cred_home)
        content = host_path.read_text()
        if f.model_provider_only:
            if not model or "/" not in model:
                raise ValueError(
                    f"{agent} native auth requires a provider/model model id"
                )
            provider = model.split("/", 1)[0]
            try:
                auth_store = json.loads(content)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid {agent} native auth store") from exc
            if not isinstance(auth_store, dict) or provider not in auth_store:
                raise ValueError(
                    f"{agent} native auth store has no credential for {provider!r}"
                )
            content = json.dumps({provider: auth_store[provider]})
        await upload_credential(env, container_path, content, owner=owner)
        logger.info(
            "Subscription auth uploaded: %s -> %s",
            host_path,
            container_path,
        )


def credential_paths(
    agent: str,
    agent_cfg,
    model: str | None,
    cred_home: str,
) -> tuple[str, ...]:
    """Return every credential file BenchFlow may create for one agent role."""
    paths: set[str] = set()

    # codex-acp can receive this file from host subscription auth, CODEX_AUTH_JSON,
    # or write it itself from OPENAI_API_KEY in its launch wrapper.
    if agent == "codex-acp":
        paths.add(f"{cred_home}/.codex/auth.json")

    if agent_cfg:
        for credential in agent_cfg.credential_files:
            paths.add(credential.path.format(home=cred_home))
        if agent_cfg.subscription_auth:
            for credential in agent_cfg.subscription_auth.files:
                paths.add(credential.container_path.format(home=cred_home))

    if model:
        from benchflow.agents.providers import find_provider

        provider = find_provider(model)
        if provider:
            _, provider_cfg = provider
            for credential in provider_cfg.credential_files:
                paths.add(credential["path"].format(home=cred_home))

    return tuple(sorted(paths))


async def remove_credential_files(
    env,
    agent: str,
    agent_cfg,
    model: str | None,
    cred_home: str,
) -> None:
    """Delete agent/provider credential files before verification or teardown."""
    paths = credential_paths(agent, agent_cfg, model, cred_home)
    if not paths:
        return
    command = "rm -f -- " + " ".join(shlex.quote(path) for path in paths)
    result = await env.exec(command, user="root", timeout_sec=10)
    if result.return_code != 0:
        detail = (result.stderr or result.stdout or "no output").strip()
        raise RuntimeError(f"Failed to remove sandbox credentials: {detail}")
