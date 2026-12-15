# 电商邮件营销策略评估与智能分析 Agent

**同样发一万封邮件，应该选哪款、优先触达谁、是否值得换模型？** 本项目使用 [Hillstrom 电商邮件随机实验](https://blog.minethatdata.com/2008/03/minethatdata-e-mail-analytics-and-data.html) 中 64,000 名顾客的两周行为记录，比较男装邮件、女装邮件与不发信三种策略。项目包含实验复盘、选人模型评估和本地交互分析台。

[运营决策简报](09_投放决策简报.md)　·　[完整复现 Notebook](output/jupyter-notebook/00_电商营销决策复盘.ipynb)　·　[分析台截图](campaign_agent/示例输出/投放分析台.png)　·　[运行与接口](campaign_agent/README.md)

[Agent 首轮评测与验收](campaign_agent/evaluation/评测报告.md)　·　[预算看板](campaign_agent/示例输出/选人模型与预算.png)　·　[十档策略简报](output/预算分析/选人策略评估.md)　·　[测算明细 CSV](output/预算分析/预算敏感性.csv)

## 决策摘要

**优先复验男装邮件，暂缓全量切换。** 假设未来客群与实验相似，每人一封，商品毛利率为 40%。每封花费 0.05 美元时，男装与女装每万封预计分别增加 2,579 和 1,198 美元贡献。男装领先约 1,382 美元，直接差异的 95% 区间为 −147 至 2,910 美元。提高发信单价会改变是否值得投放，两个等量方案之间的差额保持不变。

![两档成本下每万封贡献与置信区间](output/成本与贡献.png)

圆点为点估计，横线为同一指标内对三个比较校正后的 95% 置信区间。虚线表示零。毛利率和单价为场景假设，图中金额属于离线测算。贡献仅扣除发信成本，未计退款及其他费用。

| 问题 | 数据证据 | 业务决定 |
| --- | --- | --- |
| 按销售总额选渠道是否合理 | 女装邮件的网络顾客总销售额第一，多渠道顾客每千封新增销售额的点估计第一 | 先比较同渠道对照，再按等量触达比较。渠道差异仍不确定 |
| 要不要只发给买过女装的人 | 每万封多新增 45.0 名买家，95% 区间为 6.2 至 83.9 人。贡献差区间跨零 | 若以买家数为目标，优先复验历史购买者。若以贡献为目标，保留两个群体 |
| 能否提前找到购买者 | 五折交叉验证按 AP 选出逻辑回归。测试集前 10% 命中 24 名买家，购买率达整体的 1.89 倍 | 适合做购买倾向基线，不能据此推断营销创造了多少购买 |
| 是否采用 Uplift 排序 | 固定 30% 覆盖率，增量排序与购买概率排序每千封相差 −3.70 名新增买家，95% 区间为 −10.58 至 3.25 | 现有留出集仅 72 次购买。保留原策略，设计独立随机验证 |

## 预算收紧时，是否要换一批人？

女装实验的留出集有 8,538 人。对同一批人的购买概率和预期增量分别排序，每个预算取相同人数。用相同组内重抽样评估两份名单，并校正同时查看十档带来的误判风险。

![Uplift 与 Qini 曲线](output/预算分析/Uplift与Qini.png)

橙色虚线标出最初的 30% 覆盖率。左图按整份名单计算新增买家，右图按实际发信人数计算。横轴用 0 到 1，按完整分数阈值积分。购买概率与增量排序的原始 AUUC 分别为 5.038、3.475，随机参考为 3.865。Qini 原始面积分别为 2.520、1.749，随机参考为 1.936。面积只概括本次留出样本，未做完美模型归一化。详见[曲线定义](https://www.uplift-modeling.com/en/latest/user_guide/metrics/index.html)和[完整曲线坐标](output/预算分析/曲线坐标.csv)。

![十档覆盖率与配对校正区间](output/预算分析/预算区间.png)

以每封 0.05 美元测算，30% 档需要 128.05 美元，增量排序每千封少 3.70 名买家。70% 档需要 298.80 美元，点估计变为多 1.24 人。10% 至 90% 的校正区间全部跨零，100% 时两份名单完全相同。现有证据不足以支持更换模型或确定唯一最优覆盖率。

## 分析实现

| 层次 | 技术与口径 | 入口 |
| --- | --- | --- |
| 数据 | SQLite、pandas。按实验入组顾客汇总，CTE、自连接配对渠道对照，窗口函数对比总额与增量排名 | [渠道 SQL](sql/channel_lift.sql) |
| 实验 | SciPy 检查样本分配，按全部入组顾客估计增量，直接检验组间差异，按指标做 Bonferroni 校正 | [指标引擎](campaign_agent/metrics.py) |
| 预测 | scikit-learn Pipeline、逻辑回归、LightGBM。仅用发信前七项特征，比较 AP、ROC-AUC 与 Lift@10% | [复现 Notebook](output/jupyter-notebook/00_电商营销决策复盘.ipynb) |
| 策略评估 | 女装与对照两臂分别训练逻辑回归。两份名单重合 66.8%，用 5,000 轮配对 Bootstrap 估计策略差 | [选人模型](campaign_agent/targeting.py) |
| 智能分析 | TF-IDF 与规则识别问题，保留上轮条件。GLM 函数调用可选。Flask 展示结果，Codex Skill 复用命令行工具 | [任务规划](campaign_agent/planner.py) · [决策规则](campaign_agent/adviser.py) · [Skill](campaign_agent/skills/hillstrom-analysis/SKILL.md) |

## 三步复现

项目保留了图表、Notebook 输出和匿名测试问句。顾客明细由 `fetch_data.py` 从 [scikit-uplift 数据镜像](https://github.com/maks-sh/scikit-uplift-data/releases/tag/hillstrom-v1) 下载并做 SHA-256 校验。已将镜像与 [Kevin Hillstrom 原实验](https://blog.minethatdata.com/2008/03/minethatdata-e-mail-analytics-and-data.html) 的 CSV 逐行比对，64,000 行、12 列的解析值均一致。已有原始文件也可直接放在仓库根目录，命名为 `hillstrom.csv`。

1. 在项目根目录运行以下命令。完整复盘使用 Python 3.13 验证。只运行网页时可以单独安装 `campaign_agent/requirements.txt`。
2. 打开分析台，先问「女装按历史购买分群，谁能带来更多买家？」，再问「改看增量贡献呢？」。核对分群保持不变、目标与置信区间更新，再导出简报。
3. 打开上面的复现 Notebook 按顺序运行，或直接查看已保存的输出。中文图形建议安装微软雅黑、黑体等中文字体。

```powershell
python -m pip install -r requirements.txt
python -B -X utf8 fetch_data.py
python -B -X utf8 -m unittest discover -s campaign_agent -v
python -B -X utf8 campaign_agent/app.py --open
```

Windows 已配置依赖时也可以双击 [启动分析台](campaign_agent/启动分析台.cmd)。本地模式无需密钥，应用只监听回环地址。

### 可选的 GLM 工具调用

在启动服务前为当前进程设置环境变量 `GLM_API_KEY`，在分析台勾选「GLM 规划」。[规划器](campaign_agent/planner.py) 将问题、上轮分析选项和工具定义发给智谱，由 GLM-4.5-Flash 选择分析动作及枚举参数，随后在本地校验并调用 SQL 和 Python 工具。发信量、成本、毛利率与覆盖率从问题中本地解析。请求不附带顾客表，请勿在问题中输入敏感信息。

模型繁忙时（HTTP 429 / 1305）可尝试一次 GLM-4.7-Flash。超时或返回不合规时，程序回退到本地规则与 TF-IDF。首轮混合评测中有 12 道题获得可用的 GLM 响应，另有 9 道本地接管和 3 道前置检查。可查看[首次请求记录](campaign_agent/evaluation/first_cloud.json)和[评测口径](campaign_agent/evaluation/评测报告.md)。

## 可靠性与局限

- 用原始数据独立核对 SQL 分母、增量和共享对照方差。19 项自动化测试覆盖财务参数、分群、漏斗、十档预算、同分曲线、面积积分和模型异常。[基础测试](campaign_agent/test_agent.py) · [预算和接口测试](campaign_agent/test_budget.py)
- [20 条场景用例](campaign_agent/audit_questions.py) 初测通过 17 条，修正取消分群、缺少城市字段和多维交叉筛选后全部通过。该结果只反映已知用例回归表现。未对真实用户的开放式问法做盲测。
- 独立于调试集的 24 条合成问题，首轮本地完整匹配 21 条，开启 GLM 的混合流程匹配 23 条。混合流程中有 12 条使用有效模型响应、9 条本地接管、3 条请求前处理。另有 8 条端到端验收，修复后本地 8 条通过。云端补充验收遇到限流，完成 6 条后单独验证剩余两条在调用前拒答。详见[原始记录和指标口径](campaign_agent/evaluation/评测报告.md)。尚无线上收益或人工耗时对照数据。
- 同一批顾客用于多次探索，分群结果需要独立复验。金额长尾、模型重训波动与未来市场变化会影响实际收益。下一轮应记录可触达规模、毛利、投递费用、退款和退订，并事先确定最小有业务价值的差异。

[带原始分母和 SQL 的报告](campaign_agent/示例输出/两款邮件增量测算.md)　·　[Agent 逐步运行记录](09_智能分析Agent.ipynb)
