"""On-demand external skill Pull policy, deployment, and MCP server wiring.

Implements provenance-separated progressive disclosure (Push -> Pull):
  - Private / task-local skills stay on the native Push path (`skills_dir`).
  - External Wild skills are mounted into an isolated read-only pool directory
    outside native skill discovery paths and exposed via a two-step stdio MCP
    server (`search_skill` + `load_skill`).
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import shlex
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchflow.acp.types import McpServerSpec

logger = logging.getLogger(__name__)

PULL_MODE_MINIMAL = "minimal"
PULL_MODE_GUIDED = "guided"
PULL_MODES = frozenset({PULL_MODE_MINIMAL, PULL_MODE_GUIDED})

PULL_FILTER_NONE = "none"
PULL_FILTER_BASIC = "basic"
PULL_FILTERS = frozenset({PULL_FILTER_NONE, PULL_FILTER_BASIC})

PULL_SKILLS_PARENT_DIR = "/opt/benchflow/pull-skills"
PULL_MCP_PARENT_DIR = "/opt/benchflow/pull-mcp"
PULL_MCP_SERVER_SANDBOX_PATH = f"{PULL_MCP_PARENT_DIR}/server.py"
PULL_INSTRUCTIONS_SANDBOX_PATH = f"{PULL_MCP_PARENT_DIR}/instructions.md"
PULL_MCP_SERVER_NAME = "skill_pool"
PULL_MCP_PYTHON_CMD = "/opt/benchflow-fast/venv/bin/python"


def render_pull_system_instructions(
    pull_mode: str,
    *,
    search_tool: str,
    load_tool: str,
) -> str:
    """Render fixed, task- and skill-name-agnostic O(1) system instructions."""
    if pull_mode == PULL_MODE_MINIMAL:
        return (
            "# External Skill Pool (On-Demand)\n"
            "In addition to the built-in skills listed above, an external pool of "
            f"installed skills is accessible on demand via `{search_tool}` and "
            f"`{load_tool}`. Call `{search_tool}` to browse candidate external "
            f"skills if needed, then `{load_tool}(id)` to read full instructions.\n"
        )
    return (
        "# External Skill Pool (On-Demand Retrieval)\n"
        "In addition to the built-in skills listed above, an external pool of "
        "specialized workflow skills is installed and accessible on demand via "
        f"`{search_tool}` and `{load_tool}`.\n"
        "- **Explore first**: Inspect the workspace files, tools, and task "
        "requirements before deciding whether to search.\n"
        "- **When to search**: After inspecting the workspace, if the task "
        "involves a specialized file format or domain workflow, or before "
        "searching the web, installing unfamiliar libraries, or guessing "
        "non-obvious format/specification edge cases after hitting an error or "
        f"uncertainty, call `{search_tool}(query)` once with 2-4 domain "
        "keywords to check whether a relevant external skill exists.\n"
        "- **When to skip**: Skip searching for straightforward tasks you can "
        "solve and verify cleanly with standard tools.\n"
        "- **Selective loading**: Review the returned descriptions carefully and "
        f"call `{load_tool}(id)` for at most 1 skill only when it clearly "
        "addresses a real gap or specification risk; otherwise continue without "
        "loading.\n"
    )


def normalize_pull_mode(value: str | None) -> str:
    if value is None:
        return PULL_MODE_GUIDED
    text = value.strip().lower()
    if text in PULL_MODES:
        return text
    expected = ", ".join(sorted(PULL_MODES))
    raise ValueError(f"pull_mode must be one of: {expected}")


def normalize_pull_filter(value: str | None) -> str:
    if value is None:
        return PULL_FILTER_NONE
    text = value.strip().lower()
    if text in PULL_FILTERS:
        return text
    expected = ", ".join(sorted(PULL_FILTERS))
    raise ValueError(f"pull_filter must be one of: {expected}")


@dataclass(frozen=True)
class PullSkillPolicy:
    enabled: bool
    requested_dir: str | None
    host_dir: Path | None
    sandbox_dir: str | None
    mode: str
    filter_mode: str
    skill_names: tuple[str, ...]

    def config_metadata(self) -> dict[str, Any]:
        return {
            "pull_skills_enabled": self.enabled,
            "pull_skills_dir": self.requested_dir,
            "pull_skills_sandbox_dir": self.sandbox_dir,
            "pull_mode": self.mode if self.enabled else None,
            "pull_filter": self.filter_mode if self.enabled else None,
            "pull_skill_names": list(self.skill_names),
        }


def resolve_pull_skill_policy(
    *,
    pull_skills_dir: str | Path | None,
    pull_mode: str | None = PULL_MODE_GUIDED,
    pull_filter: str | None = PULL_FILTER_NONE,
) -> PullSkillPolicy:
    mode = normalize_pull_mode(pull_mode)
    filter_mode = normalize_pull_filter(pull_filter)
    if pull_skills_dir is None:
        return PullSkillPolicy(
            enabled=False,
            requested_dir=None,
            host_dir=None,
            sandbox_dir=None,
            mode=mode,
            filter_mode=filter_mode,
            skill_names=(),
        )
    host_dir = Path(pull_skills_dir)
    if not host_dir.is_dir():
        raise FileNotFoundError(f"pull_skills_dir not found: {host_dir}")
    skill_names = tuple(
        sorted(path.parent.name for path in host_dir.glob("*/SKILL.md"))
    )
    if not skill_names:
        raise ValueError(
            f"pull_skills_dir contains no '<skill>/SKILL.md' packs: {host_dir}"
        )
    nonce = secrets.token_hex(8)
    return PullSkillPolicy(
        enabled=True,
        requested_dir=str(pull_skills_dir),
        host_dir=host_dir,
        sandbox_dir=f"{PULL_SKILLS_PARENT_DIR}/{nonce}",
        mode=mode,
        filter_mode=filter_mode,
        skill_names=skill_names,
    )


def _is_opencode_agent(agent: str | None) -> bool:
    if not agent:
        return False
    return agent.split()[0] == "opencode"


def uses_opencode_pull_mcp_config(agent: str | None) -> bool:
    """OpenCode 2.4+ wraps ACP session/new MCP servers in Code Mode (which hides
    tools behind `execute` and truncates the catalog). Registering the local
    stdio MCP server in `opencode.json` with `codemode: false` exposes
    `search_skill` and `load_skill` directly as first-class LLM tools.
    """
    return _is_opencode_agent(agent)


def build_pull_mcp_spec(
    policy: PullSkillPolicy | None,
    *,
    agent: str | None = None,
) -> McpServerSpec | None:
    if policy is None or not policy.enabled or not policy.sandbox_dir:
        return None
    if uses_opencode_pull_mcp_config(agent):
        return None
    return McpServerSpec(
        name=PULL_MCP_SERVER_NAME,
        type="stdio",
        command=PULL_MCP_PYTHON_CMD,
        args=[PULL_MCP_SERVER_SANDBOX_PATH],
        env={
            "BENCHFLOW_PULL_SKILLS_DIR": policy.sandbox_dir,
            "BENCHFLOW_PULL_MODE": policy.mode,
            "BENCHFLOW_PULL_FILTER": policy.filter_mode,
        },
    )


async def configure_opencode_pull_mcp(
    env: Any,
    policy: PullSkillPolicy | None,
    *,
    agent: str | None,
    cred_home: str,
    owner: str | None,
) -> None:
    """Merge `mcp.skill_pool` with `codemode: false` into OpenCode's config."""
    if (
        policy is None
        or not policy.enabled
        or not policy.sandbox_dir
        or not uses_opencode_pull_mcp_config(agent)
    ):
        return

    config_path = f"{cred_home}/.config/opencode/opencode.json"
    entry = {
        "type": "local",
        "command": [PULL_MCP_PYTHON_CMD, PULL_MCP_SERVER_SANDBOX_PATH],
        "environment": {
            "BENCHFLOW_PULL_SKILLS_DIR": policy.sandbox_dir,
            "BENCHFLOW_PULL_MODE": policy.mode,
            "BENCHFLOW_PULL_FILTER": policy.filter_mode,
            "BENCHFLOW_PULL_SEARCH_TOOL_NAME": f"{PULL_MCP_SERVER_NAME}_search_skill",
            "BENCHFLOW_PULL_LOAD_TOOL_NAME": f"{PULL_MCP_SERVER_NAME}_load_skill",
        },
        "codemode": False,
    }
    patch_script = (
        "import json, pathlib, sys; "
        "p = pathlib.Path(sys.argv[1]); "
        "entry = json.loads(sys.argv[2]); "
        "instr_path = sys.argv[3]; "
        "p.parent.mkdir(parents=True, exist_ok=True); "
        "data = json.loads(p.read_text()) if p.is_file() and p.read_text().strip() else {}; "
        "mcp = data.setdefault('mcp', {}); "
        f"mcp[{PULL_MCP_SERVER_NAME!r}] = entry; "
        "instrs = data.setdefault('instructions', []); "
        "instrs.append(instr_path) if isinstance(instrs, list) and instr_path not in instrs else None; "
        "p.write_text(json.dumps(data, indent=2) + '\\n')"
    )
    q_path = shlex.quote(config_path)
    q_entry = shlex.quote(json.dumps(entry))
    q_instr = shlex.quote(PULL_INSTRUCTIONS_SANDBOX_PATH)
    q_script = shlex.quote(patch_script)
    cmd = f"{PULL_MCP_PYTHON_CMD} -c {q_script} {q_path} {q_entry} {q_instr}"
    if owner:
        q_owner = shlex.quote(owner)
        q_dir = shlex.quote(f"{cred_home}/.config/opencode")
        cmd += f" && chown -R {q_owner}:{q_owner} {q_dir}"
    res = await env.exec(cmd, timeout_sec=15, user="root")
    if getattr(res, "return_code", 0) != 0:
        raise RuntimeError(
            "Failed to configure OpenCode Pull MCP in opencode.json: "
            f"{getattr(res, 'stderr', '') or getattr(res, 'stdout', '')}"
        )
    logger.info(
        "Configured OpenCode Pull MCP '%s' (codemode=false) in %s",
        PULL_MCP_SERVER_NAME,
        config_path,
    )


async def deploy_pull_skills(env: Any, policy: PullSkillPolicy | None) -> None:
    """Upload external Pull skill pool and standalone MCP server into sandbox."""
    if policy is None or not policy.enabled:
        return
    assert policy.host_dir is not None and policy.sandbox_dir is not None

    q_parent = shlex.quote(PULL_SKILLS_PARENT_DIR)
    q_pool = shlex.quote(policy.sandbox_dir)
    server_parent = str(Path(PULL_MCP_SERVER_SANDBOX_PATH).parent)
    q_server_parent = shlex.quote(server_parent)
    q_server_path = shlex.quote(PULL_MCP_SERVER_SANDBOX_PATH)

    prep = await env.exec(
        f"rm -rf {q_parent} && mkdir -p {q_pool} {q_server_parent}",
        timeout_sec=30,
        user="root",
    )
    if getattr(prep, "return_code", 0) != 0:
        raise RuntimeError(
            f"Failed to prepare Pull skill directories: {getattr(prep, 'stderr', '')}"
        )

    await env.upload_dir(policy.host_dir, policy.sandbox_dir)

    server_src = Path(__file__).with_name("_skill_pull_mcp_server.py")
    server_code = server_src.read_text(encoding="utf-8")
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(server_code)
        tmp_path = tmp.name
    try:
        await env.upload_file(tmp_path, PULL_MCP_SERVER_SANDBOX_PATH)
    finally:
        os.unlink(tmp_path)

    instructions_text = render_pull_system_instructions(
        policy.mode,
        search_tool=f"{PULL_MCP_SERVER_NAME}_search_skill",
        load_tool=f"{PULL_MCP_SERVER_NAME}_load_skill",
    )
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", encoding="utf-8", delete=False
    ) as tmp_md:
        tmp_md.write(instructions_text)
        tmp_md_path = tmp_md.name
    try:
        await env.upload_file(tmp_md_path, PULL_INSTRUCTIONS_SANDBOX_PATH)
    finally:
        os.unlink(tmp_md_path)

    # Anti-bypass hardening: parent dir is 0711 (traverse-only for non-root),
    # so `find /` or `ls /opt/benchflow/pull-skills` cannot enumerate the random
    # nonce subdirectory before `load_skill(id)` reveals its exact path.
    perms = await env.exec(
        f"chown -R root:root {q_parent} {q_server_parent} "
        f"&& chmod -R a+rX {q_pool} {q_server_parent} "
        f"&& chmod 0711 {q_parent} {q_server_parent} "
        f"&& chmod a+rx {q_server_path}",
        timeout_sec=30,
        user="root",
    )
    if getattr(perms, "return_code", 0) != 0:
        raise RuntimeError(
            f"Failed to set permissions on Pull skill directories: "
            f"{getattr(perms, 'stderr', '')}"
        )
    logger.info(
        "Deployed %d Pull skills to %s (mode=%s, filter=%s)",
        len(policy.skill_names),
        policy.sandbox_dir,
        policy.mode,
        policy.filter_mode,
    )
