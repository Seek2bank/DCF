# Acuity DCF 造题过程材料

本目录整理 flywheel 造题代码、模板、verifier，以及本题使用的公开诊断输入快照。

- `code/`：第一步诊断、第二步组装与验证代码，DCF 模板、提示词、verifier 和单元测试。
- `traj/`：本题候选案例的公开轨迹、任务、Excel/脚本快照和证据索引。
- `status.json`、`command.json`、`prompt.txt`：本次诊断尝试的运行记录。

## 本题实际构造记录

题包 provenance 标记为 `reviewed-case-template`。诊断尝试 `acuity-codex-sol-v2` 在 1800 秒后超时，没有产出通过 schema 与证据校验的 `analysis.json`；因此题包不是由自动诊断结果直接生成，而是由复核过的 Acuity DCF 专用模板组装。历史数据和练习假设冻结在同级 `Task/` 题包中。
