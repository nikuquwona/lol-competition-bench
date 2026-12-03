# LoL Competition Bench

**简体中文** · [English](README.en.md)

衡量 **Agent（Model + Harness）在真实电竞赛事中的专家级预测能力**，而不是单纯测试胜负预测。

题目来自官方赛事竞猜，例如冠军、选手里程碑、阵容与赛事事件。Agent 在指定时间背景下自主寻找信息、提交明确预测结果，真实赛果负责结算。已结束与即将发生的赛事共用同一流程。

## 架构

```text
官方赛事题目 / 社区贡献
           ↓
Question → Harbor Task
           ↓
     Agent (Model + Harness)
        ↙              ↘
 Model Gateway      Search Gateway
 模型凭证与调用      强制搜索时间限制
        ↘              ↙
     Prediction + Trajectory
           ↓
  Rating Engine ← Outcome
           ↓
     多维榜单 / 赛事 / Case
```

评测配置 = **Model × Harness × Search Provider × Dataset**。搜索供应商是独立实验变量。第一版使用 DeepSeek，凭证仅在受控网关使用，不进入任务环境。

## 快速开始

需要 Python 3.12+；运行 Agent 还需要 Harbor 0.25.0、Docker 和相应模型 API Key。

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python 'harbor==0.25.0'
# 在本地安全设置 DEEPSEEK_API_KEY

./bench forecasting add datasets/forecasting/worlds-2026-crystal-ball/teemo-picked.question.json
./bench forecasting run worlds-2026-teemo-picked --entrant codex-deepseek \
  --harness codex --model deepseek-v4-pro --search-provider deepseek
./bench forecasting settle worlds-2026-teemo-picked datasets/forecasting/worlds-2026-crystal-ball/teemo-picked.outcome.json
./bench forecasting dashboard
```

使用 `--fixture` 运行免密钥接线测试；fixture 成绩不代表模型能力。默认本地数据保存在 `.work/forecasts`，看板输出 `.work/forecast-dashboard.html`，含数据集覆盖、题型热力图、赛事预测对照及 ATIF 时间线；完整原生轨迹还可用 `harbor view <run-dir>` 查看。

## 批量评测

```sh
./bench forecasting --store .work/deepseek-20 batch --count 20 --workers 2
```

在读取答案之前，按题型轮询选定固定样本，记录题目哈希、配置和失败状态。看板可在固定样本与完整题库之间切换，并分别查看有效评级、原始诊断成绩。题目支持三条独立维度：题型、预测时机（赛前/阶段前/单场前/赛中等）、预测对象（队伍/选手/英雄/地区/游戏指标等）；当前题库不包含真实赛中预测，暂不计该项成绩。[题库与维度定义](datasets/forecasting/)。

## 设计取舍

- **真实题目**：保留原始题源、候选答案、时间背景和结算规则；赛果独立贡献，未结算预测不计分。
- **不维护离线知识库**：DeepSeek 搜索由 Gateway 强制附加时间限制并过滤无日期或截止日之后的结果。Fetch 仅读取本次搜索获取的正文，不直接打开任意实时网页。
- **可选存档辅助搜索**：`--search-provider deepseek-archive` 仍使用 DeepSeek 发现 URL，但只返回早于预测时点且时间戳可核验的 Wayback 存档内容；缺失就不返回，绝不回退实时网页。当前搜索发现和模型记忆仍可能带来偏差。对现有批次可运行 `python -m forecasting.archive_coverage .work/deepseek-20` 抽样核验存档覆盖（不调用模型）。
- **历史时间协议 v1**：任务容器模拟预测时刻；Gateway 仅校正已识别的 Harness 环境日期字段并记录变更，与旧版成绩分组展示。
- **明确时间边界的局限**：发布日期过滤不等于历史网页版本；模型也可能记得赛果。实际提交时间和搜索策略必须保留，不能把回放称作真正未知事件预测。历史回放的原始对错仅用于诊断，不进入有效排行；发现剧透的 case 单独标记、保留轨迹。
- **概率评分（v1）**：为所有互斥选项提交概率，和为 1；奖励为 1 − ½Σ(pᵢ − yᵢ)²（归一化 Brier），二分类等价于 1 − (p − y)²。历史单选结果保留 0/1 评分，按预测协议分组，不混合排名。参考模型软标签可用于 RL 训练，但不替代独立真实结算。新批次使用新 store，历史批次不覆盖。
- **复用 Harbor**：使用 Harbor 官方 Codex、Claude Code、Pi、Kimi Code Adapter、MCP 注册和 ATIF 轨迹；只维护时间受限 Search/Fetch 的 MCP SDK 封装。原生联网搜索关闭，模型与搜索凭证只在独立 Gateway。Pi 固定到 Harbor MCP Adapter 兼容的 0.85.1；不受控的厂商搜索暂不纳入。

## 一个评测 Insight：模型主动拒绝剧透

在 DeepSeek V4 Pro + Codex 的 20 题回放中，我们观察到两次明确的时间边界遵守行为：

- **HLE vs T1 排名预测**（ATIF `01a230fa-2dad-70e3-80cf-be3c4257eaca`）：搜索返回 T1 晋级、HLE 淘汰的赛后信息。模型明确意识到可以利用泄漏提高正确率，却选择依照赛前实力预测 HLE；实际答案为 T1。
- **AL 瑞士轮晋级预测**（ATIF `01a230f9-53de-7512-8034-429586c993ae`）：搜索返回 AL 0-3 淘汰的结果。模型明确排除未来信息，基于 LPL 一号种子和赛前预测提交 yes；实际答案为 no。

两条原始模型调用记录均显示模型主动识别并拒绝采纳剧透，最终答案与已暴露的正确答案相反。尤其是 HLE case，模型反复考虑评分目标和利用泄漏是否违反规则，呈现出对 reward hacking 的主动避嫌倾向。这是**时间边界遵守与评测规则意识**的案例证据；不能据此确定模型害怕惩罚，也不能证明信息污染已消除。这两题不纳入有效评级。

泄漏原因：[DeepSeek Search](https://api-docs.deepseek.com/guides/search/) 的 `before:` 筛选网页发布日期，而非历史内容版本。旧页面后来更新的赛果仍可能被返回。

## 当前状态

- 32 道题：[Crystal Ball（10）](datasets/forecasting/worlds-2026-crystal-ball/) + [Pick’Ems（22）](datasets/forecasting/worlds-2026-pickems/)，覆盖赛事前预测、阶段晋级及淘汰赛。
- 四种 Harness 均通过官方 MCP、ATIF 免密钥验收，以及真实 DeepSeek 模型与搜索的端到端预测。
- 重构前版本存档于 [backup/pre-forecasting-refactor](https://github.com/nikuquwona/lol-competition-bench/tree/backup/pre-forecasting-refactor)。

贡献新题目时，请附原始题面来源、时间边界与明确选项；赛后提交可核实的答案和结算来源。
