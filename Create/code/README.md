# Flywheel：从失败轨迹到训练题

目前实现两步：第一步调用 Codex CLI + `gpt-6.1-sol` 诊断失败轨迹；第二步将已复核的 Acuity 错误案例组装成带 rewardkit 的 Harbor 题目。

## 输入与输出

输入是本地一次 benchmark 运行目录：`events.jsonl`、`summary.json`、`workspace/TASK.md`，以及可用的提交物和构建代码。默认示例为此前完成的 GPT / Acuity 第一次运行。

处理过程：

1. 将逐轮可见文本、工具调用和结果整理为只读证据包；排除内部 reasoning 字段和先前的人工复盘/评分，供模型独立诊断。
2. 提取提交 Excel 的每个非空单元格、公式、批注及已有缓存值；此处不重算公式，也不把缓存值当作已验证结果。
3. 用 `codex exec --model gpt-6.1-sol --sandbox read-only --output-schema ...` 调用模型。模型通过 Codex 工具阅读完整轨迹和证据文件。
4. 检查返回 JSON 的 schema、案例 ID、finding ID 唯一性、证据来源 ID 和引用原文；引用不存在即失败，保留日志供检查。
5. 生成结构化 `analysis.json` 和可读 `report.txt`。

每条诊断包含：错误类型、严重性、置信度、实际行为、根因、影响、证据、正确行为步骤、验收操作与通过条件、需训练的能力。另有修正后的工作流、后续造题学习目标和未能核验的限制。

证据引用校验只确认“来源存在、引文可定位”；不代替对模型结论是否成立的人工审核，也不产生官方 benchmark 分数。

## 安装与配置

需要 Python 3.10+、已安装的 Codex CLI，以及本目录的 Python 依赖。本次环境验证使用 `codex-cli 0.163.0`。

```bash
cd /home/jhy/Tasks/flywheel
python3 -m pip install -r requirements.txt

read -rsp 'API Key: ' OPENAI_API_KEY
export OPENAI_API_KEY
echo
```

默认服务：`http://10.98.36.138:53996/v1`。Codex 使用 **Responses API**，服务需支持 `/responses`、流式输出、工具调用和结构化输出。不会改写全局 Codex 配置；每次运行使用独立 `CODEX_HOME` 和显式 provider，密钥通过环境变量传给客户端。模型工具的 shell 环境排除 `OPENAI_API_KEY`。

## 运行第一步

```bash
cd /home/jhy/Tasks/flywheel

# 使用默认失败案例，实际调用 Codex + gpt-6.1-sol
python3 step1_diagnose.py

# 加入原始财报证据；--source 可重复使用
python3 step1_diagnose.py \
  --source /home/jhy/Tasks/FrontierFinance-DCF/batches/20261202-three-models-45-runs/runs/gpt-6.1-sol-acuity-r1/workspace/filings/10K_FY2025.htm

# 分析其他一次已结束的运行
python3 step1_diagnose.py \
  --run-dir /path/to/run \
  --task /path/to/original-task.md \
  --rubric /path/to/rubric.csv \
  --source /path/to/original-filing.htm

# 只准备证据包，不调用模型
python3 step1_diagnose.py --prepare-only

# 改地址、超时或输出位置
python3 step1_diagnose.py \
  --base-url http://10.98.36.138:53996/v1 \
  --timeout 1800 \
  --output-dir /home/jhy/Tasks/flywheel/outputs/my-case
```

默认输出到 `outputs/step1/<案例名>-<时间>-<随机后缀>/`，显式输出目录必须尚不存在，避免把旧结果误认为新结果。输入运行必须已有 `summary.json`；正在执行中的运行不适合作为稳定快照。若执行环境限制网络，需要在获得相应网络权限的环境运行外层脚本；Codex 内层仍使用只读沙箱。

## 输出文件

| 文件 | 内容 |
| --- | --- |
| `analysis.json` | 通过 schema 与证据校验的诊断结果，供下一步造题消费 |
| `report.txt` | 可读的错误、正确行为和验收检查 |
| `analysis.raw.json` | Codex 最终原始 JSON；未通过校验时不会生成正式 `analysis.json` |
| `input/trajectory.txt`、`input/turns/` | 完整公开执行轨迹及逐轮文本 |
| `input/artifacts/`、`input/artifact_views/` | 原提交物/构建代码的快照及 Excel 可读视图 |
| `input/manifest.json` | 原始路径、文件哈希和输入范围 |
| `input/evidence_index.json` | 诊断可引用的来源 ID 与文件位置 |
| `prompt.txt`、`command.json` | 本次提示词及实际 Codex 参数 |
| `codex.events.jsonl`、`codex.stderr.log` | Codex 调用日志 |
| `status.json` | `prepared`、`running`、`completed` 或 `failed`，含错误原因与耗时 |

准备好的输入不会加入之前的 `grading/`、`analysis.txt` 或复盘结论。默认复制原始提交物和工作目录中的 Python 构建代码；额外财报等原始材料需通过 `--source` 显式加入。

## 验证

```bash
cd /home/jhy/Tasks/flywheel
python3 -m unittest discover -s tests -v
```

覆盖轨迹信息保留、内部推理/历史人工结论排除、Excel 公式与批注提取，以及伪造来源、伪造引文、错案例和重复 finding 的拒绝。

Codex 调用方式参考：[官方非交互模式](https://learn.chatgpt.com/docs/non-interactive-mode)、[官方 provider 配置](https://learn.chatgpt.com/docs/config-file/config-reference)。

## 第二步：组装 Harbor 题目与三部分 verifier

当前版本把 verifier 拆成 artifact、env、trajectory 三个脚本。trajectory 使用
rewardkit 的真实 agentic 模式，按数据提取、衍生指标、估值、图表、报告一致性、
产出完整性六维 rubric 检查公开行为；图表不适用时不扣分。

完整说明和所有运行命令见 [verifiers/README.md](verifiers/README.md)。

```bash
cd /home/jhy/Tasks/flywheel
python3 step2_assemble.py --output-dir outputs/step2/my-task

# 接入第一步正式诊断及迭代优化后的行为 rubric
python3 step2_assemble.py \
  --analysis /path/to/step1/analysis.json \
  --trajectory-rubric /path/to/selected_rubric.json \
  --output-dir outputs/step2/my-reviewed-task
```

当前仍是复核后的 Acuity 专用模板。`--analysis` 校验并保存第一步诊断来源，
不直接自动生成数值标准。行为 rubric 的判定锚点可由 agentic 迭代修订；
金融参考函数和数据不会跟着模型得分改写。其他公司需增加模板。

生成的 Harbor 包保留真实 rewardkit 源码和许可证，含三个 verifier、初始工作区
输入哈希、详细 rubric、参考解和文件哈希清单。默认完整验证需要模型服务密钥；
artifact/env 不调用模型服务，凭据也不会传给候选脚本。

```bash
# 本机数值/故障注入验证；需要 LibreOffice 与 rewardkit 依赖
outputs/validation-env/bin/python step2_validate.py --task outputs/step2/my-task

# 真正的造题循环：每轮 hy4/GPT 各至少3条真实 rollout，并行执行
outputs/validation-env/bin/python verifiers/iterate.py \
  --task outputs/step2/my-task \
  --output-dir outputs/task-iteration/my-task \
  --prior-evidence outputs/step1/acuity-codex-sol-v2/input
```

默认循环直到同一题面/rubric 下两种模型出现预设明显差距；停止规则、方差定义、
合成权重和 bootstrap 检查在首次执行前固定并保存。题面优化同时使用 hy4/GPT
真实轨迹和此前完成轨迹，保持交付与金融验收合同不变；改版后两种模型都重新跑。
具体条件及构建隔离镜像、断点续跑方式见 verifier 文档。

此前 v2 的数值验证记录保留在
`outputs/step2/acuity-dcf-repair-v2-validation/validation.json`：参考解1.00、
原失败文件0.05，以及四种故障注入扣分。这是原来的 artifact 类数值评分，
不代表新增 env/trajectory 已经对实际 hy4/GPT 完成评分，也不是官方525分评分。
