# Worlds Classics · 分析师评测

用相同资料比较分析师对证据的取舍、胜率判断和解释能力。两届全球总决赛各收录完整的七场淘汰赛，避免按胜者、爆冷或局长挑选对局。两届决赛都是高关注度比赛，见 Esports Charts 的 [2024](https://escharts.com/tournaments/lol/2024-world-championship-lol) 和 [2025](https://escharts.com/news/worlds-2025-secures-spot-second-most-popular-esports-event-history) 记录。样本集中在世界赛强队，不能代表全部联赛。

| 预测对象 | 题数 | 分析师能查什么 | 交付 |
|---|---:|---|---|
| BO5 胜者 | 14 | 同届 MSI、入围赛、瑞士轮和已结束的淘汰赛 | 双方胜率和短评 |
| 第三局胜者 | 7 | 另给该系列前两局，按无畏征召解释可用英雄 | 双方胜率和短评 |
| 是否打满五局 | 3 | 与对应的 BO5 胜者题使用相同资料 | 两种局数结果的概率 |

例如 [KT 对 T1 的第三局](questions/w2025-f-kt-t1-game3.question.json)，双方各赢一局。分析师能看到 161 条记录，包括本系列的 `F-G1` 与 `F-G2`。这两局的 20 个出场英雄都不能再选。第三局的选边、选禁、表现和结果都不可见。短评需要解释打法能否延续，可以自行选择证据和方法。

## 样本设计

| 轮次 | 2024 · 常规征召 | 2025 · 无畏征召 |
|---|---|---|
| 八强 | LNG–WBG、HLE–BLG、T1–TES、GEN–FLY | GEN–HLE、KT–CFO、G2–TES、AL–T1 |
| 半决赛 | WBG–BLG、T1–GEN | GEN–KT、T1–TES |
| 决赛 | BLG–T1 | KT–T1 |

- 2024 使用 [Riot Pick’Em 淘汰赛逐场选胜者规则](https://lolesports.com/en-US/news/worlds-2024-primer)与[实际对阵](https://gol.gg/tournament/tournament-matchlist/Worlds%20Main%20Event%202024/)还原题目。2025 选用 Polymarket 的实际系列赛和 Game 3 Winner 题，另收录有 Games Total 4.5 题的两场半决赛与决赛。逐题原始链接保存在 [questions](questions/) 的 `source`，例如 [T1–KT](https://polymarket.com/event/lol-t1-kt-2025-11-09)。题面是中文改写，概率分布和短评是本项目的交付格式。
- BO5 一定有第三局，选择这一局无需先知道是否打到第四局或第五局。遵循 [Riot 无畏征召规则](https://lolesports.com/en-PH/news/fearless-draft-takes-over-2025)。局数题把 Over 对应到打满五局，Under 对应到不足五局。只收录正常完赛的系列。
- 赛果从逐局记分板复算，与 [2024](https://gol.gg/tournament/tournament-matchlist/Worlds%20Main%20Event%202024/) 和 [2025](https://gol.gg/tournament/tournament-matchlist/Worlds%202025%20Main%20Event/) 的系列比分、2025 对应题的结算结果交叉核对。私有的 [核对记录](private/scoreboards.json) 只供回归测试使用。`observed_at` 记录整理时间。
- [题目目录](catalog.json) 的 `domain` 标注样本偏差、直接交手、对线、资源转化、英雄池、版本迁移等分析角度。21 份短评各有五条预设标准，核对证据、对局机制、概率解释和反例等。只用匿名材料盲审，不按赛果倒推简报质量。另三题只看概率。24 道题来自 14 场系列赛，相关题共享 `task_group`，均值按题计算。划分训练集和测试集时应按赛事及先后顺序切分，避免较晚题的材料含有较早题的答案。

## 信息边界

1. 这是赛后重建的研究样本。主办端按年份隔离数据，按 UTC 解读源表的开局时间。系列赛题和局数题取比赛日 00:00 UTC。第三局题取第二局开局加局长再加 3 分钟。所有题的冻结点都早于目标小局开局至少 15 分钟。这里的冻结点是实验设定，既非网站真实封盘时间，也无法证明原始 API 当时已发布统计。
2. `freeze` 只放行满足「开局 + 局长 + 3 分钟 ≤ 冻结点」的本届小局。再核查本系列可见局号，系列赛题必须为空，第三局题只能有 1、2。冻结后的 `environment/data` 仅包含题目、逐局记录和[字段说明](evidence/README.md)。源文件跨题含结果，**不能直接挂载整个仓库或 evidence 目录**。
3. Agent 不接收日历日期、原始对局编号、题源、赛果文件、市场价格或评审标准。保留对局顺序、英雄、版本和真实队名。程序识别并去掉部分 Harness 的日期提示，无法清除模型记忆、隐含年份或所有环境时间线索。
4. 仅 8 题有历史市场参考，包括七场 2025 系列赛及决赛局数题。取两个选项同桶且互补的公开历史价格，桶宽三小时，桶起点在冻结点前 24 小时内且整桶已结束。链接与时间见各 `private/*.reference.json`。样本未验证流动性，不能视为精确开盘价。第三局不复用赛前价格。其余题不计算 Hybrid Log。

## 数据与复现

[Oracle’s Elixir](https://oracleselixir.com/tools/downloads) 由 Tim Sevenhuysen 汇总，比赛统计归 Riot Games 所有。这里使用 [2024 CSV 镜像](https://github.com/JianyunYe/League-of-Legends-data-analysis/blob/main/2024_LoL_esports_match_data_from_OraclesElixir.csv) 和 [2025 CSV 镜像](https://github.com/cbplexiglass/LoL-Esports-Regional-Analyses/blob/main/2025_LoL_esports_match_data_from_OraclesElixir.csv) 的部分字段。原始 SHA-256 在 [rebuild.py](rebuild.py) 中。对外再分发前需核对来源授权。

按联赛和补丁筛选，排除混入 WLDs 的赛区资格赛。保留 158 局 MSI 与 182 局全球总决赛，共 340 局，单题可见 136 至 179 局。仅保留最后一道题需要的对局范围。2024 MSI 部分字段为空，按未知处理。没有拼接全年排名或赛后点评。

从仓库根目录运行。第一组命令可选，用于从本地原始文件复核资料。第二组运行不收费的均匀分布基线。

```sh
# 把两份源 CSV 命名为 2024.csv 和 2025.csv
d=datasets/offline/worlds-classics
python3 "$d/rebuild.py" /path/to/csv /tmp/worlds-check.jsonl
cmp "$d/evidence/games.jsonl" /tmp/worlds-check.jsonl

./bench offline run --source datasets/offline/worlds-classics --store .work/classics-uniform
```

打开 `.work/classics-uniform/dashboard.html`。分步执行时，`forecast` 和 `settle` 都要传同一个 `--source`。默认的五题样例继续独立运行。
