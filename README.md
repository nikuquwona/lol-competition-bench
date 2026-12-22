# LoL Competition Bench

**简体中文** · [English](README.en.md)

猜对胜负，分析就一定有道理吗？给不同 **模型 × Harness** 同一份比赛资料，让它们独立估计胜率、解释判断。真实赛果检验预测，匿名盲审检验分析，执行轨迹用于复盘。

[![LoL 分析师能力评测](figures/analyst-architecture-zh.png)](figures/analyst-architecture-zh.svg)

[四页架构图（draw.io）](figures/analyst-architecture.drawio) · [执行与隔离](figures/analyst-trial-zh.svg) · [评审与结算](figures/analyst-scoring-zh.svg) · [模型输入与 ATIF](figures/analyst-trace-zh.svg) · [Harbor 代码流程图](docs/harbor-flow.html)

[KT 对 T1 第三局 · 题面与评分试算](docs/kt-t1-game3.html) · [经典对局数据卡](datasets/offline/worlds-classics/) · [五题快速验证](datasets/offline/worlds-2026/)

**Worlds Classics** 覆盖 2024、2025 全球总决赛全部 14 场淘汰赛。24 道真实题包括系列赛胜负、第三局胜负和是否打满五局。题库有 340 局资料，按题隔离。比如 T1 对 KT 的第三局，分析师可以查前两局的选禁、选手表现和资源争夺，据此判断无畏征召下双方的调整空间。[如何验证分析师用好了新增证据？](docs/tinkerbench.md)

## 跑一次

需要 Python 3.12、Docker 和 Compose。每次预测用新的目录。Oracle 提交均匀概率，用于检查接线，无需模型凭证。

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python harbor==0.25.0 harbor-rewardkit==0.2.4
./bench offline run --store .work/uniform  # 默认五题
./bench offline run --source datasets/offline/worlds-classics --store .work/classics-uniform

# 环境中设置 DEEPSEEK_API_KEY 后运行。推理和可选盲审均会产生 API 用量。
./bench offline run --store .work/flash --agent codex --model deepseek-flash \
  --judge deepseek/deepseek-v4-pro --compare .work/uniform
```

分步运行经典对局时，`forecast` 和 `settle` 需带同一 `--source`。打开 `.work/flash/dashboard.html` 查看配置对比、逐题概率与盲审记录。`ATIF.html` 直接进入轨迹页，可以搜索命令和返回值、筛选失败调用。题面、简报、裁判评语和 Agent 消息都支持 Markdown 阅读与原文切换。两个页面均可离线单独打开，`summary.json` 保留原始文本。看板是本地文件，包含模型输出，分享前请检查内容。原始模型日志保留在本地。

## 等赛果再结算

```sh
./bench offline forecast --store .work/event --agent codex --model deepseek-flash
./bench offline review --store .work/event --judge deepseek/deepseek-v4-pro
# 贡献者提供相应的 *.outcome.json 后，可按赛果到达进度多次执行
./bench offline settle --store .work/event
./bench offline report --store .work/event
```

无赛果时显示待结算。验证器在独立容器重评原始交付物，不重新预测。封存时记录 Harbor 的实际完成时间、任务和产物哈希。新题必须为提交留出时间，见[贡献规范](datasets/offline/worlds-2026/README.md)。

## 分数独立展示

| 指标 | 含义 |
|---|---|
| 首选命中率 | 最高概率选项命中得 1。并列 k 个且包含赢家得 1/k |
| Brier Reward ↑ | 1 − ½Σ(pᵢ − yᵢ)²，y 为实际赛果的独热向量 |
| Hybrid Log ↑ | ½ ln p赢家 + ½Σ Rᵢ ln pᵢ。R 是冻结的市场参考。没有合格参考就留空 |
| Rubric | 仅评要求简报的题。五项各 20 分，每项取三次盲审多数。模型裁判未经人工校准，仅供诊断 |

样例逐题取均值，显示各项覆盖数，不合成总分。Hybrid Log 借鉴 [TML](https://thinkingmachines.ai/news/training-a-scalable-forecasting-agent/) 的混合对数奖励，市场参考和等权是本项目的试验设定。

## 为什么离线

历史搜索曾让 Agent 看见赛后更新的内容。HLE 与 T1 排名、AL 晋级两题中，模型明确排除了已泄露答案，最后都选了相反结果。主动避嫌仍不能消除污染。[旧版记录与在线搜索协议](https://github.com/nikuquwona/lol-competition-bench/blob/db3072bb51de1a037eaad991bca8dacaead64224/README.md)保留在 `./bench forecasting` 对应版本。

每题开启新的 Harbor Trial 和会话，按需读取本题的冻结资料。同场比赛的不同题也互相隔离。[并行隔离测试](tests/harbor_isolation_smoke.py)用真实 Codex CLI 和模拟模型核对两个容器里的文件及提示。市场价格、目标赛果和评审细则不进作答环境。裁判直接读取题目、相关证据和匿名交付物。Harbor 支持的 [AgentJudge](https://docs.harborframework.com/rewardkit/judge-criteria) 尚未接入。

[ATIF](https://github.com/harbor-framework/harbor/blob/main/rfcs/0001-trajectory-format.md) 记录适配器保留的步骤。`reasoning_content` 可为空，看板不展示该字段。核对模型实际输入时，查看私有的 `wire/<题号>/model-context.jsonl`。它记录网关处理后的请求体和响应体，可能因大小限制截断。

题面和对局材料省去日历日期，保留版本、局次和赛制。网关移除可识别的日期提示，评测端保留真实时间校验边界。历史资料是事后重建的，模型仍可能记得赛果，分数仅供诊断。
