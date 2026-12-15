---
name: hillstrom-analysis
description: 复算 Hillstrom 电商邮件实验，比较邮件与不发信，评估成本、分群、漏斗、Uplift 和 Qini 曲线、十档触达预算及选人策略。用于生成投放决策简报和复核已有判断。
---

# Hillstrom 邮件投放分析

使用本项目的 [命令行工具](../../cli.py)，从 `campaign_agent` 目录运行。它读取上一级的 `hillstrom.csv`，默认返回 JSON。需要 SQL 与方法说明时追加 `--format md`。工具离线运行，无需调用 GLM。

按问题选择工具，先核实用户关心的是买家数还是贡献。对涉及成本的追问沿用上轮未修改的条件。封数、美元单价、毛利率小数由 `--volume`、`--cost`、`--margin` 指定。没给定时可直接用示例值并标明假设。

```powershell
python -B -X utf8 cli.py evaluate --mail both --goal profit --volume 10000 --cost 0.05 --margin 0.4
python -B -X utf8 cli.py audience --mail women --split history --goal buyers
python -B -X utf8 cli.py funnel --mail women
python -B -X utf8 cli.py targeting --coverage 30 --cost 0.05 --margin 0.40
```

- 两款总体比较先看各自相对不发信的增量，再看「直接比较增量」的区间。改变成本时重新计算，不把单项区间重叠当作组间检验。
- 人群分析指定一款邮件 `women` 或 `men`，按 `history`、`channel` 或 `newbie` 拆分。若新增购买者差异支持定向，切换 `--goal profit` 复查增量贡献，区分两种决策目标。
- 漏斗只描述访问率与访客购买率变化，无法判断人的动机。模型复核限定女装，按留出集覆盖率计算封数。用 `--coverage` 选择 10 到 100 的整十档位，`--cost` 和 `--margin` 改变经济测算。
- 同一覆盖率比较策略差时看配对区间，跨档解读看十档校正区间。面积按覆盖比例积分，未做完美模型归一化。覆盖全部用户时两种排序等价。不要按留出集最高点确定下一轮预算。
- 区分历史观测、按假设折算的结果和下一轮实验建议。金额为美元，利润口径仅扣边际发信成本。数据中没有退订、退款和实时销量。不要从邮件品类推断顾客性别。工具拒绝的请求需说明缺什么数据或条件。
