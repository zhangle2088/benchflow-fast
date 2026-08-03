# BenchFlow Fast 改造方案

状态：Phase 1 功能验收通过；provider-level LLM trajectory 待 API-key 路径补验

日期：2026-08-03

上游基线：`benchflow-ai/benchflow@cf656179`

## 1. 定位

BenchFlow Fast 是 BenchFlow 的派生项目，改造范围集中在环境准备层：

- 使用预构建通用镜像，不为每个 task 构建临时镜像；
- task 作者预先准备 Agent 可见的 workspace；
- 每次 rollout 将 workspace 复制到宿主机临时目录，再挂载进容器；
- Agent 预装于通用镜像，运行时只处理认证、配置、skills 和 ACP 启动；
- 保留 BenchFlow 的 task、ACP、trajectory、verifier 和结果格式。

BFF 的运行时支持范围限定为 Apple Container（Phase 1）和 Docker（Phase 2）。
Daytona 与 Modal 的上游实现可继续保留以降低合并成本，但不纳入 BFF 的适配、
实验验收、测试门禁或发布支持范围。

第一阶段不重写 ACP、不改变 verifier 语义、不自动转换任意 Dockerfile，也不移除原始 build 路径。当前实现已达到 Apple Container MVP 的代码范围，后续先通过真实任务验证，再根据实际失败补代码。

## 2. 项目与命令

- GitHub：<https://github.com/zhangle2088/benchflow-fast>
- Python distribution：`benchflow-fast`
- Python import package：暂时保留 `benchflow`

四个命令均保留，但默认策略不同：

| 命令 | 默认 provisioning |
|---|---|
| `bff` | `mounted` |
| `benchflow-fast` | `mounted` |
| `bench` | `build` |
| `benchflow` | `build` |

任何命令都可用 `--provisioning` 显式覆盖默认值。这样 fast 命令默认走通用镜像，上游兼容命令保持原行为。

```bash
bff eval run \
  --tasks-dir tasks/offer-letter-generator \
  --agent codex-acp \
  --model gpt-5.4-mini \
  --skill-mode with-skill \
  --skills-dir tasks/offer-letter-generator/environment/skills \
  --sandbox apple-container
```

## 3. Provisioning 策略

### `build`

完全保留上游行为，使用 task Dockerfile 构建镜像。适用于官方复现、复杂依赖、多服务、GPU 和特殊系统环境。

### `mounted`

使用通用镜像和 task 自带 workspace，不构建 task image。task 不满足 mounted 契约时明确报错，并提示改用 `--provisioning build`。

### `auto`

后续阶段实现。满足 mounted 契约时使用 mounted，否则记录原因并回退 build。显式 `mounted` 不静默回退。

## 4. Task workspace 契约

mounted-compatible task 必须直接提供 `environment/workspace/`：

```text
tasks/<task-id>/
  task.md
  environment/
    Dockerfile
    workspace/          # Agent 启动时可见的完整初始工作区
    setup.sh            # Phase 2；第一阶段不读取
    skills/             # 仅 with-skill 时单独注入
  oracle/
  verifier/
```

`environment/workspace/` 是 task 数据的一部分，由 benchmark 作者构造。BFF 不解析 Dockerfile 来猜测输入，也不生成第二套 workspace 内容。

task 必须通过现有 `sandbox.workdir` 声明容器挂载目标：

```yaml
sandbox:
  workdir: /root
```

约束如下：

1. `sandbox.workdir` 必须是绝对、非根路径；
2. BFF 将 `environment/workspace/` 复制到 rollout 临时目录，避免修改 task 源文件；
3. 临时 workspace 以读写方式挂载到 `sandbox.workdir`；
4. workspace 不得包含 oracle、verifier、认证或 task skills；
5. symlink、设备文件和越界路径必须拒绝；
6. build 模式的 Dockerfile 应将同一个 `workspace/` 复制到相同 workdir，保证两种模式使用同一份输入；
7. 没有 `environment/workspace/` 的现有 task 仍可使用 build，但不能直接使用 mounted。

`offer-letter-generator` 应整理为：

```text
environment/
  workspace/
    employee_data.json
    offer_letter_template.docx
  skills/
    docx/
      SKILL.md
  Dockerfile
```

其 Dockerfile 在 build 模式执行 `COPY workspace/ /root/`，task 配置声明 `sandbox.workdir: /root`。BFF mounted 模式则直接把临时 workspace 挂载到 `/root`，生成的 `offer_letter_filled.docx` 会自然回写到宿主机临时目录。

## 5. Mounted rollout

每次 mounted rollout 先在本机临时磁盘创建独立 workspace：

```text
/private/tmp/benchflow-fast/<task-id>-<random>/
  workspace/
```

Agent home 位于容器内，认证仍由 BenchFlow 上游逻辑按 rollout 临时写入。日志、trajectory、verifier 输出和最终 workspace 副本写入原有 `jobs/` 结构，不在上述临时目录中另建一套结果格式。

流程：

```text
校验 mounted 契约
→ 复制 task workspace 到临时目录
→ 启动通用镜像并挂载 workspace
→ 执行 task 已声明的 environment.setup_commands
→ 准备容器内 Agent home
→ 注入最少认证和允许的 skills
→ 启动 ACP Agent
→ 收集 trajectory 和 usage
→ 停止 Agent、移除认证
→ 注入并运行 verifier
→ 复制结果到 jobs/
→ 删除容器和临时目录
```

不得挂载整个 task 根目录。Agent 阶段看不到 `oracle/`、`verifier/`，no-skill 阶段也看不到 `environment/skills/`。

## 6. 通用镜像

第一阶段通用镜像定义在 `images/universal-acp/Dockerfile`，构建目标为 `linux/arm64`，包含：

- Ubuntu、Python、Node、Git、curl 和证书；
- BenchFlow ACP 运行文件；
- `@agentclientprotocol/codex-acp@0.0.45`；
- `@agentclientprotocol/claude-agent-acp@0.40.0`；
- `opencode-ai@1.17.20` 和上游 `opencode-proxy`；
- `uv==0.9.7` 和第一条文档类 task 所需的 `python-docx==1.1.2`；
- 非 root Agent 用户、健康检查和版本清单。

OpenCode 通过自身的 `opencode acp` 提供 ACP。`opencode-proxy` 只负责启动前配置 provider/model 路由，不替代 BenchFlow ACP 层。

镜像不得包含 task 数据、skills、oracle、verifier 或真实认证。构建和启动时检查固定包版本及 ACP 启动路径，版本或路径不匹配时立即失败。

当前本地镜像为 `benchflow-fast-acp:dev-arm64`，已完成构建并通过健康检查。Phase 1 结果记录用户实际传入的 image reference；不实现 tag 到 digest 的自动解析。需要复现实验时，可在实验记录中人工附上 `container image inspect` 得到的 digest；镜像发布和统一 digest 管理由 Phase 3 处理。

当前不实现共享 pip、uv、npm 或模型缓存。稳定依赖进入通用镜像，task setup 所需的其他依赖每次独立安装。

## 7. Agent 配置与认证

预装 Agent 只跳过 binary installation，不能跳过 AgentConfig：

```text
resolve AgentConfig = always
install binary = build 模式按原逻辑；mounted 模式跳过
```

mounted 模式继续复用上游逻辑处理：

- provider 和模型路由；
- credential files 和订阅登录文件；
- skill paths；
- Web policy；
- MCP 和 ACP launch 配置；
- trajectory 和 usage。

每次 rollout 创建临时 Agent home，只注入当前 Agent 必需的文件。不得挂载宿主机完整的 `~/.codex`、`~/.claude` 或其他真实 home，也不得将认证写入 artifacts 和日志。

## 8. Setup

Phase 1 mounted 模式复用现有 `environment.setup_commands`，在 Agent 启动前执行；失败时不启动 Agent。

`environment/setup.sh`、独立 timeout、setup 日志和脚本 hash 属于 Phase 2，当前不实现。首个 `offer-letter-generator` 不依赖这些能力。

setup 适合少量依赖安装、目录初始化、权限调整和简单服务启动。以下 task 使用 build：

- 特殊基础系统或语言版本；
- Docker Compose 或多容器；
- GPU/CUDA；
- 特殊 entrypoint、设备、内核能力或复杂网络；
- 与通用镜像冲突的依赖。

## 9. Verifier 隔离

Agent 阶段不得访问 verifier。Agent 结束后停止 ACP 进程并移除认证，再上传 verifier，执行上游 hardening 和评分逻辑。

第一阶段允许在同一临时容器中先后运行 Agent 和 verifier，但 verifier 文件只能在 Agent 结束后出现。workspace 保持为两阶段共享的评测状态。

## 10. CLI 和结果字段

新增配置：

```text
--provisioning build|mounted|auto
--runtime-image <image-ref>
--runtime-profile <profile-name>   # 后续阶段
```

不另建评测入口；所有命令仍进入相同的 EvaluationConfig、rollout 和结果路径。

Phase 1 结果以附加字段记录实际环境：

```json
{
  "provisioning": "mounted",
  "runtime_image": "benchflow-fast-acp:dev-arm64",
  "workspace_hash": "sha256:...",
  "agent_version": "..."
}
```

`runtime_image` 当前保留运行时实际使用的 tag 或用户传入的 image reference，不自动解析 digest。`runtime_profile` 和 `setup_hash` 是后续阶段字段，不属于 Phase 1。

保留 `jobs/`、`result.json`、`reward.txt`、`summary.json`、trajectory 和 usage 的上游结构与语义。

## 11. 已完成的代码改动

Phase 1 已完成：

1. CLI 和 EvaluationConfig：provisioning、runtime image 和命令默认值；
2. workspace materializer：安全复制 `environment/workspace/`；
3. Apple Container：受控 bind mount；
4. rollout：mounted 生命周期、setup_commands 和 workspace 回收；
5. Agent install：拆分配置解析与 binary install；
6. mounted 模式：跳过 binary install，但保留认证、provider、skills 和 ACP 配置；
7. result metadata、专项测试、文档和通用镜像构建文件；
8. `sci-eval` 独立实验项目和首个 `offer-letter-generator` workspace task。

当前专项测试共 52 项通过。Phase 1 不再为了扩大覆盖率增加通用单元测试；真实任务发现具体缺陷时，再增加对应的最小回归测试。

2026-08-03 真实运行发现并修复了四个具体回归点：Codex ACP reasoning effort
必须选择 session 广告的 `model[effort]`、通用镜像 npm 探针不得污染 mounted
workspace、最终 verifier 前必须断开 Agent 并清除 credential、取消清理必须优先
删除 credential。对应新增四项最小回归测试；相关测试 154 项通过、1 项跳过，
Ruff 和 ty 通过。

原则上不改 ACP protocol/session、prompt 执行、verifier 评分、oracle 和 trajectory 核心格式。

## 12. 分阶段实施

### Phase 1：Apple Container MVP

已完成实现：

- 注册 `bff`、`benchflow-fast`，保留 `bench`、`benchflow`；
- 增加 build/mounted 配置与各命令默认值；
- 实现 `environment/workspace/` 校验、复制、挂载和结果回收；
- 构建并健康检查 arm64 通用镜像，预装 Codex ACP、Claude Code ACP 和 OpenCode ACP；
- 修正预装 Agent 的 AgentConfig 解析；
- 接入 with-skill/no-skill、认证和 verifier 隔离的上游流程；
- 记录 provisioning、runtime image reference、workspace hash 和 Agent 版本；
- 建立 `sci-eval` 并改造首个 `offer-letter-generator` task。

已完成的验收

- 分别用 build 和 mounted 运行 `offer-letter-generator` oracle；
- 固定 `codex-acp@0.0.45`、`gpt-5.4-mini[xhigh]` 和同一 runtime image，
  分别完成 mounted no-skill 与 with-skill；二者 reward 均为 `1`；
- 检查 workspace 输出回收、skills 可见性、oracle/verifier 路径访问、认证泄漏、
  ACP trajectory、native ACP usage、verifier reward 和 timing；
- 重复 mounted 运行，均未构建 task image，环境准备时间均为 `0.7s`；
- 用一次真实 SIGINT canary 确认中断后临时 credential 和 Apple Container 被清理。

尚未完成的 Phase 1 发布健康门槛：

- 当前 Codex host subscription 路径按既有设计跳过 LiteLLM，usage 来源为
  `agent_native_acp`，因此没有 `trajectory/llm_trajectory.jsonl`；
- 用可用的 `OPENAI_API_KEY` 重新运行 no-skill 和 with-skill，使请求经过 usage
  proxy，并通过 `benchflow-experiment-review` 的 LLM trajectory / `results.jsonl`
  hard gate。API key 必须先用同一模型做原始 provider 调用验证。

### Phase 2：setup 和 fallback

- 扩展 `environment/setup.sh`、独立 timeout、hash 和日志；
- 实现 mounted capability check；
- 实现 `auto` 和 mounted→build fallback；
- 增加 Docker provider；
- 扩展更多文件型 task。

### Phase 3：发布

- GitHub Actions 和上游测试；
- GHCR arm64/amd64 镜像；
- GitHub Release、安装和登录文档；
- 记录上游 commit 和镜像 digest。

### Phase 4：profiles 和最终模型验证

- runtime profiles；
- 更多 task 类型；
- `bff run` 薄包装；
- 最后验证 `opencode + xiaomi/mimo-v2.5` 的 ACP 和模型路由。

## 13. Phase 1 验收状态

代码和镜像层已确认：

1. `bench`、`benchflow` 默认 build；`bff`、`benchflow-fast` 默认 mounted；
2. mounted 选择通用镜像，不走 task image build，并跳过运行时 Agent binary install；
3. task workspace 从 `environment/workspace/` 复制到独立临时目录并挂载到 `sandbox.workdir`；
4. 通用镜像内 Codex ACP `0.0.45`、Claude Agent ACP `0.40.0` 和 OpenCode `1.17.20` 健康检查通过；
5. 结果字段已包含 provisioning、runtime image reference、workspace hash 和 Agent 版本；
6. 当前 Phase 1 专项测试 52 项通过。

真实运行已确认：

1. build 和 mounted oracle 均得到 reward `1`；
2. no-skill rollout `offer-letter-generator__fda67a50` 得到 reward `1`，
   46,154 tokens；环境准备 `0.7s`、Agent `420.0s`、verifier `8.5s`；
3. with-skill rollout `offer-letter-generator__d37afecb` 得到 reward `1`，
   88,576 tokens；环境准备 `0.7s`、Agent `900.1s`、verifier `7.6s`；
4. 两次输出均回收到 `artifacts/workspace/offer_letter_filled.docx`，verifier
   全部通过；npm 探针修复后的 workspace 不再出现 `.npm/`；
5. no-skill 配置和 ACP 轨迹均未出现 task skill；with-skill 只挂载 `/skills`，
   Agent 明确读取 `/skills/docx/SKILL.md`；
6. 两次 Agent ACP 轨迹均未访问 `/oracle`、`/solution`、`/verifier`、`/tests`
   或 `/testbed_verify`，verifier 在 Agent 结束后运行，未见 reward hacking；
7. artifacts 和日志的 credential/secret 扫描无命中；成功容器自动删除。一次
   被连续两次 Ctrl-C 强退的旧容器曾残留 subscription auth，修复后单次 SIGINT
   live canary 确认容器和 auth 均清理；
8. 重复 mounted 运行均直接使用通用镜像，没有 task image build，环境准备时间
   均为 `0.7s`；原始 build 模式已由同一 workspace 的 oracle run 覆盖；
9. 本次通用镜像 index digest 为
   `sha256:de7a0b3d5b7519f1966952ab5f8616e73e43a8f78b85b3d62b2db4bfb21c0465`。

发布健康性仍未通过：两个成功模型 rollout 都使用 host subscription auth，
只有完整 ACP trajectory 和 `agent_native_acp` usage，没有 provider request/response
级 `llm_trajectory.jsonl`。artifact validator 因此把 `results.jsonl` 正确标记为
`training_ready=false`。这不否定 mounted 功能验收，但在用 API-key 路径重跑并使
validator 通过前，这两条 rollout 均不可发布为健康训练数据。

Phase 1 不要求自动解析 image digest，也不要求在真实验收前继续增加单元测试。真实运行出现缺陷时，修复缺陷并增加针对该缺陷的回归测试。

## 14. 上游维护与风险

- 定期 fetch 并 merge `upstream/main`，不强推共享 main；
- 自定义逻辑集中在 materializer、provisioning strategy 和小型 provider hook；
- 保留 Apache-2.0 LICENSE、原项目版权和 attribution；
- README 明确说明本项目不是 BenchFlow 官方发行版；
- CI 同时运行上游测试和 mounted 测试。

mounted 环境可能比官方 task image 提供更多工具，因此结果必须带 runtime metadata；需要严格可比性时使用 build。重要实验应在实验记录中人工保存当前镜像 digest。挂载、skills 和 verifier 隔离必须 fail closed，不能为了兼容静默暴露额外文件。
