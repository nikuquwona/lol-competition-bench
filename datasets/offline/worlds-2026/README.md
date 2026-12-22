# Worlds 2026 · 五题试运行

题面和赛果沿用 [Riot Pick’Ems](https://lolesports.com/en-AU/lolesports/pickems/115660540725177488) 的[仓库记录](../../forecasting/worlds-2026-pickems/)。原题的选队操作扩展为概率分布，解说短评是本项目增加的交付要求。

| 题目 | 评审重点 |
|---|---|
| BLG vs DK | 前期经济差、单局胜负和系列赛胜率的区别 |
| Gen.G vs LYON | 既往交手对 BO5 的参考价值 |
| IG vs TES | 前期领先的频率和领先后的胜率 |
| T1 vs KC | 入围赛、瑞士轮和不同赛制的样本差异 |
| 八强夺冠 | 八个互斥结果组成一个分布，不评简报 |

## 如何贡献下一场比赛

1. 在 `datasets/forecasting/<dataset>/` 添加 `<slug>.question.json`，参考 [BLG vs DK](../../forecasting/worlds-2026-pickems/quarterfinal-blg-dk.question.json)。保留原始题源、唯一 ID、明确选项、阶段、对象及结算规则。时间使用带时区的 ISO 8601，`as_of` 是资料冻结时刻，`cutoff` 是停止收卷时刻。
2. 建立 `datasets/offline/<release>/catalog.json`，用 `dataset` 关联上述目录，每题写明 `slug`、主要能力 `domain`，需要分析时写 `brief`。新题使用 `reconstructed: false` 且 `as_of < cutoff`。一个版本共用同一组历史材料，每局发布时间不得晚于任何一题的信息时点。
3. 在 `evidence/` 保存 [games.jsonl](evidence/games.jsonl) 和[字段说明](evidence/README.md)。运行 `shasum -a 256 evidence/games.jsonl`，将结果填入 `evidence_sha256`。只留可核实的历史事实。复核自由文本和文件名，排除未来数据、盘口、投票和其他预测。程序校验哈希、字段结构、时序和重复 ID，不能自动识别所有语义泄露。
4. 出题者为简报编写 `private/<slug>.rubric.json`。五项二元要求在运行前冻结。第一项要求至少两个不同且有效的对局 ID。程序检查引用是否存在，裁判判断引用与事实是否一致。若有合格市场参考，同步冻结 `private/<slug>.reference.json`，要求题目、选项和结算条件对齐，采样桶在信息时点之前结束。无参考时省略整个文件。
5. 通过 `./bench offline forecast --source datasets/offline/<release> --store .work/new --agent codex` 收卷，再用 `./bench offline review --store .work/new --judge deepseek/deepseek-v4-pro` 盲审。新赛事的私有文件由组织者保管，禁止在提交前公开或把仓库挂载给 Agent。
6. 赛后补交 [同名 outcome 文件](../../forecasting/worlds-2026-pickems/quarterfinal-blg-dk.outcome.json)，记录来源和核实时间。运行 `./bench offline settle --source datasets/offline/<release> --store .work/new`。已有结果不能静默替换。部分赛果可分批结算，尚未结束的题不计分。

## 运行与验证

- 每次运行一套配置。Harbor 负责并发试次、收卷和独立验证。原始作业位于 `jobs/forecast/`，独立重评作业位于 `jobs/grade-*/`。若 Harbor 成功而宿主机在封存前中断，可在原目录执行 `./bench offline seal --store .work/new`。
- 只有 `instruction.md` 和 `environment/` 中的离线材料进入答题流程。已安装的原生 Harness 通过 Unix socket 访问模型网关。封存记录包括原始交付物及任务的哈希。该机制用于受信任的本地组织者，无法抵御能重写整个存储目录的操作者。
- 每题提交 `/app/prediction.json`，格式为 `{"probabilities":{"A":0.55,"B":0.45}}`。简报题还需 `/app/brief.md`。无效或残缺交付会阻止整批封存，保留原始试次供排查。
- 盲审输入包含题面、字段说明、双方相关和引用的历史对局、概率和匿名简报。复用 RewardKit 的二元标准和解析器。DeepSeek 使用 JSON 对象模式。每份交付独立评三遍，中断后用同一裁判重试会复用完成的样本。不得用看板或完整任务目录作为裁判输入。
- Brier 使用原始预测。仅 Hybrid Log 将概率下限设为 10⁻⁶，再归一化取自然对数。四场市场参考是历史回补的五分钟采样，未经流动性验证。冠军市场口径与八个选项存在差异，不计这项。

## 来源和限制

2026-11-02 00:00 UTC 前的 85 局包括 12 局 LPL 资格赛、22 局入围赛和 51 局瑞士轮。历史记录按字段挑选并整理为逐局 JSONL，可能在信息时点之后采集。赛事与对阵来自 Riot 和腾讯，详见[项目数据说明](../../../production/README.md)。选禁衍生资料来自 [Leaguepedia](https://lol.fandom.com/wiki/2026_Season_World_Championship/Main_Event/Picks_and_Bans)，按 [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) 共享。选手与经济差来自 [RiftWise](https://riftwise.gg/stats/data)。市场参考的原始查询见各 reference 文件。公开再分发前需核对各来源授权。
