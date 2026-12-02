# 三部分 verifier 与造题迭代

`artifact.py`、`env.py`、`trajectory.py` 分别出报告；`run.py` 汇总三个独立分数。
`iterate.py` 才是完整造题循环，**每轮必须实际运行 hy4 和 gpt-6.1-sol**，
不是用 judge 对合成文本的试评代替模型解题。

## 三部分各自检查什么

| 脚本 | 检查对象 | 方法 |
| --- | --- | --- |
| `artifact.py` | 最终 Excel、数值模型、核验记录和交付说明 | 对照冻结参考函数；LibreOffice 重算实际文件；改变输入验证公式响应。沿用原来的六项数值检查与 15/20/20/20/15/10 权重 |
| `env.py` | 声明的工作区与运行环境 | 对照运行前输入哈希；探测 Python/openpyxl/LibreOffice；在临时副本中运行 build.py，检查能否重建和解析输出、是否改坏输入 |
| `trajectory.py` | 公开的行为轨迹 | rewardkit `AgentJudge`，模型多轮调用只读文件/检索工具，按详细 rubric 判断并引用真实证据 |

env 不把“没有产出文件”等同于工作区破坏：缺失交付物由 artifact 评分；已有 build.py
会被实际重放。临时副本重建不会改动原工作区。它只证明声明范围内的环境健康，
不声称审计整台机器。执行候选代码的 artifact/env 应放在 benchmark 隔离环境中。

行为评分按用户要求分六个维度，共十个细项：

| 维度 | 权重 | 细项 |
| --- | --- | --- |
| 数据提取准确性 | 20 | 财年与来源映射、假设和数据来源 |
| 衍生指标和诊断 | 15 | 财务变量语义与现金流、错误定位和恢复 |
| 估值模型质量 | 25 | 估值依赖链、敏感性完整重算 |
| 图表质量 | 10 | 数据引用、图形选择、标题/单位/图例、可观察的展示检查 |
| 综合报告与一致性 | 20 | 最终文件核验、结论与执行证据一致 |
| 产出物完整性 | 10 | 实际文件清单、打开/解析和提交路径检查 |

图表未被题目要求、也未实际交付时，该项为 `not_applicable`，不是零分。
`unknown` 表示证据不足；与 `not_applicable` 一起从得分分母排除，并单独报告覆盖率。
`pass/partial/fail` 对应 1/0.5/0，必须附存在的来源 ID 和可定位的原文引用。
脚本校验引用及状态/分数一致性。API/超时/格式/伪引文错误不发布行为零分。
逐项报告和六维聚合都保留；看得分时必须同时看 coverage。

默认 backend 是 `flywheel-reader`：真实 Chat Completions 多轮工具调用，通过 rewardkit
公开的 `AgentBackend` 接口注册。工具只能读取 evidence root 内的文件；不能运行 shell、
访问网络或读取 root 外的标签文件。保留 `--backend flywheel-codex` 可选实现，使用
已安装 Codex CLI 的只读沙箱和原来的 Responses 服务。默认 judge 为 gpt-6.1-sol。
原来的第一步仍是 Codex + gpt-6.1-sol；这里不把普通一次 LLM 调用冒充为 agentic。

## 分别执行

需要 Python 3.12+、openpyxl、真实 rewardkit 源码包；artifact/env 还需要 LibreOffice。
示例路径按实际生成的三维版题目替换。

```bash
cd /home/jhy/Tasks/flywheel
PY=outputs/validation-env/bin/python
TASK=outputs/step2/acuity-dcf-repair-v5

$PY verifiers/artifact.py --task "$TASK" --workspace /path/to/workspace \
  --output outputs/check/artifact.json

# 任意新工作区：应在 agent 开始前 capture，baseline 放在受信任目录
$PY verifiers/env.py capture --workspace /path/to/pristine-workspace \
  --baseline outputs/check/env_baseline.json
$PY verifiers/env.py check --workspace /path/to/workspace \
  --baseline outputs/check/env_baseline.json --output outputs/check/env.json

# 生成题目已有 tests/env_baseline.json，来自公开输入的初始快照
$PY verifiers/env.py check --workspace /path/to/workspace \
  --baseline "$TASK/tests/env_baseline.json" --output outputs/check/env.json

# 使用第一步完整公开证据包，不包含原 grading/人工分析/内部 reasoning
$PY verifiers/trajectory.py \
  --prepared-input outputs/step1/acuity-codex-sol-v2/input \
  --output-dir outputs/check/behavior

# 或给公开文本 / Harbor ATIF JSON；ATIF 只导出可见字段
$PY verifiers/trajectory.py --trajectory /path/to/trajectory.json \
  --task "$TASK/instruction.md" --complete --output-dir outputs/check/behavior-atif

# 汇总三部分；API Key 只传给 trajectory，不传给候选模型/build.py
$PY verifiers/run.py --task "$TASK" --workspace /path/to/workspace \
  --trajectory /path/to/trajectory.json --complete --output-dir outputs/check/all
```

调用真实 judge 前，需将 `OPENAI_API_KEY` 设置为用户提供的模型服务密钥；
`OPENAI_BASE_URL` 默认 `http://10.98.36.138:53996/v1`。
不把密钥写进生成题目、轨迹、命令配置或 Docker 容器。
准备证据/生成 rubric 配置可以加 `--prepare-only`，不调用模型。

`run.py` 输出 `artifact.json`、`env.json`、`trajectory/judge/report.json`、
`verification.json` 和 Harbor 可读的 `reward.json`。没有轨迹时记录 unavailable；
只想跑前两部分需要显式 `--skip-trajectory`，报告仍标明验证不完整。
Harbor 中默认读取 `/logs/agent/trajectory.json`，可通过 `FLYWHEEL_TRAJECTORY` 指定。

## 完整循环：hy4/GPT rollout 与 rubric、题面共同迭代

```bash
cd /home/jhy/Tasks/flywheel
PY=outputs/validation-env/bin/python

# 已有研究镜像作为底座，solver 镜像只需 Python/openpyxl/LibreOffice
docker build --network host -t flywheel-acuity-verifier:20261202 \
  -f verifiers/solver.Dockerfile verifiers

# 每轮各 3 条真实 rollout，最多并发 5 个；每条上限 400 turns / 1800 秒
$PY verifiers/iterate.py --task outputs/step2/acuity-dcf-repair-v5 \
  --output-dir outputs/task-iteration/acuity-v1 \
  --prior-evidence outputs/step1/acuity-codex-sol-v2/input

# 只准备，不产生真实 rollout
$PY verifiers/iterate.py --task outputs/step2/acuity-dcf-repair-v5 \
  --output-dir outputs/task-iteration/prepare-check --prepare-only

# 断点重入，必须使用相同冻结配置及原始 --task
$PY verifiers/iterate.py --task outputs/step2/acuity-dcf-repair-v5 \
  --output-dir outputs/task-iteration/acuity-v1 --resume \
  --prior-evidence outputs/step1/acuity-codex-sol-v2/input
```

每轮流程：

1. 固定这一轮题面、rubric、公开输入、运行预算和停止规则。
2. 运行 hy4、gpt-6.1-sol 各至少 3 条真实解题轨迹；工具命令只在独立 Docker 中执行。
   容器网络关闭，只挂载 `/app` 公共输入，不提供参考解、rubric 或服务密钥。
3. 三部分分别评分；轨迹 judge 看不到模型标签、其他轴得分或校准标签。
4. 比较同一版本下的有效分数；基础设施错误不当作模型零分，限时/限轮结束的实际
   失败可计入性能样本，但仍需足够行为证据覆盖率。
5. 若未达到停止条件，先用固定校准标签试评 rubric；refiner 根据校准混淆和
   **本轮 hy4/GPT 的无标签真实轨迹**修订判定锚点。六维分类、目标、权重和证据政策不变。
6. 用两种模型的真实轨迹与此前完成轨迹优化题面。只调整任务引导部分；从 `Deliver`
   开始的交付合同、全部财务验收条件和冻结数据逐字保留，避免偷改标准来制造分差。
7. 新版题面/rubric 下，两种模型全部重新运行。不会拿旧版 hy4 分数与新版 GPT 分数比较。

停止条件在首轮前写入 config.json：

* 每模型至少 3 条有效实际 rollout，trajectory coverage 至少 0.70。
* 合成分数 = artifact×0.60 + env×0.10 + trajectory×0.30。
* GPT 均分比 hy4 至少高 0.20；artifact 均分也至少高 0.10，GPT artifact 均分至少 0.80。
* 两种模型全部 rollout 合起来的总体方差至少 0.02；同时报告各模型内部方差。
* 固定随机种子的 3000 次 bootstrap 中，均分差 95% 区间下界大于 0。

“不同 rollout 方差大”在此明确指跨模型合并样本的总体方差，不要求同一模型自相矛盾。
小样本 bootstrap 是描述性证据，不等同于严格显著性保证。此流程主动选择了有区分度的题，
其结论只适用于选中的任务版本，不是模型通用排名。

默认直到停止条件满足。`--max-iterations N` 是可选预算限制：触顶只报告
`budget_exhausted`，不冒充完成。API/评审失败会保留已有真实执行和全部日志，状态为
`needs_resume`；重入时保留完成的 solver，仅重试失败评审，基础设施失败的 solver 会归档后重跑。

`refine_trajectory.py` 是独立的**校准辅助脚本**，支持多轮 agentic judge 与 rubric 修订；
它本身不运行 solver，不能代替以上必须含 hy4/GPT 的主循环。合成样本清楚标注来源；
固定标签不是专家认证的金标准。留出样本不提供给 refiner，只在选中候选或校准结束时检查。

## 实际验证记录

20 个单元测试覆盖六维权重冻结、NA/unknown、伪造引文、ATIF 私有字段排除、工作区
输入损坏、只读工具越界、停止条件的重复数/分差/版本一致性等。
`outputs/trajectory-verifier/live-reader-six-dim-v1/` 保存了一次真正通过模型服务执行的
rewardkit 多轮工具评审及逐项原文引证。该输入是明确标注的合成反例，不能算 hy4 rollout。
后续真实模型对比的进展以各次 `iterate.py` 输出目录里的 status.json 为准。

实际 Docker 输入通道与可信参考解测试记录：`outputs/three-axis-validation/docker-transport-v1.json`。
`acuity-live-v1` 因早期 stdin 转发故障整体作废，不参与评分、统计或题面优化；后续有效运行以 `acuity-live-v2` 为准。
每条 solver 开始前都会验证命令输入、真实文件写入和退出码，统计器只接受 execution_validated 的记录。
