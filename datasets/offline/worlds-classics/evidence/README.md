# 对局资料

每行一局，按赛事顺序排列。可用 Python 逐行读取 `games.jsonl`。不同赛事的对手、阵容和版本可能不同。无记录不等于没有使用过某个英雄。

## 如何定位

- `id` 是引用标识，`series` 是系列赛，`n` 是局号，`bo` 是赛制上限。BO3 和 BO5 分别先赢两局、三局获胜。不要把局数当作系列赛数。
- `stage` 中的 `MSI` 为季中冠军赛。全球总决赛分为 `play_in` 入围赛、`swiss` 瑞士轮和 `knockout` 淘汰赛。瑞士轮以系列赛计，三胜晋级、三负淘汰。晋级或淘汰战是 BO3，其他为 BO1。
- `patch` 是数据源的比赛版本编号，`duration` 是局长（秒）。`blue`、`red` 是双方队名，`blue_win` 为真表示蓝方赢，`blue_gd15` 是 15 分钟蓝方经济减红方经济。

## 选禁、资源和选手

- `stats.blue` 和 `stats.red` 分别按己方记录。`picks`、`bans` 是各自的选用和禁用列表，与选手位置无关。不得用列表顺序推定选手位置。
- `firstblood`、`firstdragon`、`firsttower`、`firstbaron` 取值 1 表示获得一血、首龙、一塔或首条大龙，0 是未获得。某项双方都为 0 时没有记录到归属。`dragons`、`void_grubs`、`heralds`、`barons`、`towers` 是全局资源或推塔数量。
- `players` 含十名选手。`name`、`side`、`role`、`champion` 表示选手、阵营、位置和英雄。位置依次为 top 上单、jng 打野、mid 中单、bot 下路、sup 辅助。`k/d/a` 分别是击杀、死亡和助攻，`damage` 为对英雄总伤害，`vision` 为视野得分。`gd15`、`csd15` 为 15 分钟本人减对方同位置的经济差、补刀差，不保证实际对线。
- `null` 表示无数据，不能按零统计。部分 MSI 数据没有对线和首个资源记录。比较总量时留意局长差异和样本大小。

原始统计来自 Oracle’s Elixir。
