# Hillstrom 邮件投放分析 Agent

从一个运营决策开始。给定投放数量、单封成本和毛利率，比较两款邮件与不发信，判断下一轮要投哪款、找谁测试、要不要更换选人模型。

[业务简报](../09_投放决策简报.md)　·　[分析台截图](示例输出/投放分析台.png)　·　[第 09 节 Notebook](../09_智能分析Agent.ipynb)　·　[含 SQL 的示例报告](示例输出/两款邮件增量测算.md)　·　[项目 Skill](skills/hillstrom-analysis/SKILL.md)

## 在自己的电脑上跑

首次运行时，先按[项目说明](../README.md#三步复现)下载并校验数据、安装依赖。Windows 用户可以双击同目录的 **启动分析台.cmd**，脚本使用 PATH 中的 Python。浏览器会打开 [本地分析台](http://127.0.0.1:8765/)。如果已启动同一份实验，脚本会重新打开网页。在前台运行的终端按 Ctrl+C 可结束该次服务。

也可在本目录用命令行启动。已有依赖时直接运行第二条命令。保留上级目录的 `hillstrom.csv`，更换数据后重启进程。

```powershell
python -m pip install -r requirements.txt
python -B -X utf8 app.py --open
```

本项目用 Python 3.13、pandas 2.3、scikit-learn 1.7、SciPy 1.16 和 Flask 3.1 验证。服务只监听本机回环地址。端口冲突时可使用 `--port 8766`。

## 三分钟演示

| 在页面上操作 | 重点看什么 |
| --- | --- |
| 输入「下一轮怎么投？两款邮件哪种更赚钱？」 | 先比较发信与不发信，再直接比较两款，查看下方的单封保本成本 |
| 追问「单封成本涨到 0.18 美元呢？」 | 假设自动更新，女装贡献点估计转负，男装贡献区间跨零 |
| 重置后输入「女装按历史购买分群，谁能带来更多买家？」 | 每类顾客先减本类对照，检验新增购买人数差 |
| 追问「改看增量贡献呢？」 | 保留女装和历史购买分群，改看金额差异 |
| 输入「女装邮件的增长来自哪个环节？」 | 访问率变化和访客购买率变化分别对应多少新增购买者 |
| 点击「选人模型与预算」 | 复算十档覆盖率，比较 Uplift、Qini、配对差异和发信费 |
| 选择 70% 覆盖率、单价 0.12 美元，重新测算 | 名单为 5,976 人，预计发信费 717.12 美元，排序差校正区间跨零 |
| 展开底部的核查区域，再点击「导出简报」 | 下载本次条件、分母、方法和结果。实验汇总报告附 SQL |

一次给一组经济参数。示例问法为「发 2 万封，每封 0.08 美元，毛利率 35%，哪款更赚钱？」。模型任务固定为女装实验，支持 10% 到 100% 的整十覆盖率。问及多档时首档成为焦点，十档均列在下方。单价、毛利率和人数决定贡献。首次请求重训并执行 5,000 轮配对重抽样，后续复用同一数据摘要下的结果。修改 CSV 后重启应用。

## 语言模型和计算各做什么

- **本机问答**默认启用。用中文字符 TF-IDF 匹配工具示例，再用规则确定任务、分群和数值。它能处理约定范围内的追问，开放式问法可能被误判。页面会显示当前人群、目标、参数、模式和实际计算步骤。
- **GLM 规划**可选。进程读取 `GLM_API_KEY` 后可勾选开关。首选 [GLM-4.5-Flash](https://docs.bigmodel.cn/cn/guide/models/free/glm-4.5-flash)，通过[函数调用](https://docs.bigmodel.cn/cn/guide/capabilities/function-calling)选择分析工具。模型繁忙时（1305）仅尝试一次 [GLM-4.7-Flash](https://docs.bigmodel.cn/cn/guide/models/free/glm-4.7-flash)。遇到账户速率限制（1302）后本进程冷却 60 秒。参见[智谱错误码](https://docs.bigmodel.cn/cn/api/api-code)。网络失败、格式或参数不合规时由本地接管，页面标示本轮方式。请求包括问题原文、上轮分析选项和固定工具说明。不会附带顾客明细。请勿在问题中输入个人信息或密钥。模型无法直接执行 SQL 或代码。
- **Codex 调用**可使用项目自带的 [hillstrom-analysis](skills/hillstrom-analysis/SKILL.md)。在项目中向 Codex 明确引用该文件，请它用 `cli.py` 比较问题涉及的场景并解读结果。Skill 留在项目内，未安装到全局环境。这个入口无需使用智谱密钥。
- **决策过程**由 Python 控制。每次总体评估都核对样本、汇总增量、比较候选、检查保本单价。若购买增量区间下限为正且贡献上限非负，继续按同品类购买历史分析。若贡献区间完全为负，则提示暂停该方案。网页左侧的指定任务跳过自然语言识别。

## 复用和验证

```powershell
python -B -X utf8 cli.py evaluate --volume 10000 --cost 0.05 --margin 0.4
python -B -X utf8 cli.py audience --mail women --split history --goal profit --format md
python -B -X utf8 cli.py targeting --coverage 70 --cost 0.12 --margin 0.4
python -B -X utf8 export_budget.py
python -B -X utf8 audit_questions.py
python -B -X utf8 evaluate_agent.py
python -B -X utf8 check_delivery.py
python -B -X utf8 -m unittest discover -v
```

命令行默认返回结构化 JSON。毛利率用小数填写，网页输入框使用百分数。`export_budget.py` 更新预算表、曲线坐标、SVG 和简报，可指定 `--out` 保存到新目录。PNG 示意图保留默认场景，由复盘 Notebook 生成。独立题集与调试集分开保存。首轮本地规划 21/24，开启 GLM 后系统 23/24，其中 12 条由云端返回有效工具。详见[评测记录与复跑方式](evaluation/评测报告.md)。固定用例只能说明这些场景下的表现，无法估计真实提问的准确率。

| 文件 | 负责的内容 |
| --- | --- |
| [planner.py](planner.py) | 工具选择、约束检查、上轮条件和 GLM 调用 |
| [metrics.py](metrics.py) | 原始数据校验、只读 SQLite 聚合、均值差、区间及成本 |
| [adviser.py](adviser.py) | 按结果追加分析，生成建议、区间图和简报 |
| [targeting.py](targeting.py) | 双模型训练、留出集评估、配对 Bootstrap |
| [curve_view.py](curve_view.py) · [export_budget.py](export_budget.py) | Uplift、Qini 曲线与十档预算输出 |
| [evaluate_agent.py](evaluate_agent.py) · [check_delivery.py](check_delivery.py) | 规划器评测、Flask 接口与报表验收 |
| [app.py](app.py) · [cli.py](cli.py) | 浏览器与 Codex 调用入口 |
| [test_agent.py](test_agent.py) | 复算与回归检查 |
| [audit_questions.py](audit_questions.py) | 20 条单轮、参数、追问和边界用例，逐项核对任务与参数 |

## 解读边界

数据来自 [Hillstrom 公开随机实验](https://blog.minethatdata.com/2008/03/minethatdata-e-mail-analytics-and-data.html)。64,000 名顾客随机分为三组，观察两周。按原始入组人数计算，不删除零消费记录或缺少用户 ID 时字段恰好相同的行。按等比例分流检查样本，p 值低于 0.01 时提示调查。

新增销售额取两组人均消费差乘投放量。增量贡献按新增销售额乘固定毛利率后扣除发信成本。保本单价按人均新增销售额乘毛利率计算。直接比较同一目标人群的两款邮件时，共用对照抵消。跨人群时要分别减去各自对照。

每次比较在同一指标内按 Bonferroni 校正候选对照差与两两差。单独查看一款、同时比较两款、分群查看时，区间宽度会不同。金额存在长尾，大样本正态区间是近似值，建议结合第 05 节的重抽样结果复核。多次追问、跨指标和分群探索不享有统一的 95% 覆盖保证。

结果体现公开实验历史表现。真实预算还需投递成本、商品毛利、可触达人数、退款与退订数据。未触达任何实际顾客，也没有线上收益或节省工时的观测。
