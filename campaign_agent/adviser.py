"""决策条件、自然语言结论、图表及简报共用同一份计算结果。"""
from metrics import GOAL, LABEL, SPLIT, compare
from planner import Plan, parse_scenario, route

SOURCE = "https://blog.minethatdata.com/2008/03/minethatdata-e-mail-analytics-and-data.html"


def money(value):
    return f"{'−' if value < 0 else ''}${abs(value):,.2f}"


def unit_cost(value):
    return f"${value:.4f}" if value > 0 else "无正值"


def people(value):
    return f"{value:,.1f} 人"


def interval(est, fmt):
    return f"{fmt(est.low)} 至 {fmt(est.high)}"


def plot(items, fmt):
    """按同一尺度定位零点、点估计和置信区间，负值也保留。"""
    left = min(0, *(x.low for _, x in items))
    right = max(0, *(x.high for _, x in items))
    def pos(value):
        return round(3 + 94 * (value - left) / (right - left), 3) if right > left else 50
    return {
        "zero": pos(0),
        "bars": [dict(name=name, low=pos(x.low), point=pos(x.value), width=pos(x.high)-pos(x.low),
                      value=fmt(x.value), interval=interval(x, fmt), status=x.status)
                 for name, x in items]
    }


def decision(plan, rows, gaps, scenario):
    top = rows[0]
    name, result = top["name"], top["result"]
    fmt = money if plan.goal == "profit" else people
    items = [g for g in gaps if g["a"] == name]
    closest = min(items, key=lambda x: x["estimate"].low) if items else None
    proven = all(g["estimate"].low > 0 for g in items)
    if result.high < 0:
        title = "建议暂停本轮投放"
        reason = f"最高的{GOAL[plan.goal]}估计为 {fmt(result.value)}，区间上限仍低于零。"
        next_step = "先降低单封成本或调整方案，再进行小规模随机验证。"
    elif result.low <= 0:
        title = "先保留对照组，小规模复验"
        reason = f"{name}的{GOAL[plan.goal]}区间包含零，当前数据无法排除负向效果。"
        next_step = "暂缓扩量。固定主要指标和观察期，增加独立入组顾客后再评估。"
    elif not proven:
        title = f"优先复验{name}，保留对照" if plan.split == "all" else f"优先复验「{name}」人群"
        reason = f"{name}相对不发信有正向{GOAL[plan.goal]}，但领先幅度仍有不确定性。"
        next_step = "下轮在同类顾客中随机分配两种邮件和不发信，观察完整两周后再决定预算。"
        if plan.split != "all":
            next_step = "下轮在各人群内分别随机分配发信与不发信，直接检验人群间的增量差异。"
    else:
        title = f"建议分批投放{name}" if plan.split == "all" else f"优先复验「{name}」人群"
        reason = f"与相应对照组相比，{name}的{GOAL[plan.goal]}估计为 {fmt(result.value)}，区间下限高于零。"
        next_step = "留出随机对照，按入组顾客跟踪两周贡献，同时核查退款和退订情况。"
    if closest:
        diff = closest["estimate"]
        reason += (f"与{closest['b']}相比，差值为 {fmt(diff.value)}"
                   f"（{interval(diff, fmt)}）。")
    if plan.goal == "buyers" and top["profit"].low <= 0:
        title = "先核实盈利条件，暂缓扩大投放"
        next_step = "增量贡献区间下限未超过零，新增买家未必带来正贡献。建议用增量贡献重新评估。"
    if plan.goal == "profit":
        cap = top["sales"].low * scenario.margin / scenario.volume
        if cap > 0:
            next_step += f" 按区间下限估算，单封保本成本约为 {unit_cost(cap)}。"
    if plan.action == "funnel":
        larger = abs(top["traffic"]) >= abs(top["conversion"])
        title = f"{name}的购买变化主要来自" + ("访问率" if larger else "访客购买率")
        reason = (f"按 {scenario.volume:,} 封折算，访问率变化对应 {people(top['traffic'])}，"
                  f"访客购买率变化对应 {people(top['conversion'])}，合计 {people(top['buyers'].value)}。")
        next_step = "对照两组的入组口径评估总效果。访问受发信影响，漏斗分解只能描述变化来源。"
    return title, reason, next_step


def follow_up(exp, rows, scenario):
    """对每款邮件先检查盈利条件，只对有购买增量信号的方案做历史分群。"""
    cost_rows, drilldown = [], []
    for row in rows:
        cap = row["sales"].low * scenario.margin / scenario.volume
        ceiling = row["break_even"]
        verdict = ("贡献区间为正" if row["profit"].low > 0 else
                   "贡献区间为负" if row["profit"].high < 0 else
                   "点估计亏损，仍需验证" if row["profit"].value < 0 else "未确认能覆盖成本")
        cost_rows.append([row["name"], unit_cost(ceiling), unit_cost(cap), verdict])
        if row["buyers"].low <= 0 or row["profit"].high < 0:
            continue
        # 事先固定历史同品类这个维度，避免遍历所有切片再挑最显著的一个。
        try:
            groups, gaps, _, _ = compare(exp, row["key"], "history", "buyers", scenario)
        except ValueError as exc:
            drilldown.append([row["name"], "未细分", "—", "—", str(exc)])
            continue
        gap = gaps[0]["estimate"]
        leader = groups[0]
        signal = gap.low > 0 and leader["buyers"].low > 0
        action = ("分层复验，核实贡献" if signal else "暂不按历史购买筛人")
        drilldown.append([row["name"], leader["name"] + " − " + groups[1]["name"],
                          people(gap.value), interval(gap, people), action])
    tables = [("单封成本能承受多少", ["方案", "保本成本", "按区间下限估算", "当前成本下"], cost_rows)]
    if drilldown:
        tables.append(("是否值得按购买历史选人", ["方案", "同品类历史", "新增买家差", "95% 区间", "建议"], drilldown))
    return tables, bool(drilldown)


def campaign_report(exp, plan, s):
    rows, gaps, sql, family = compare(exp, plan.mail, plan.split, plan.goal, s)
    top = rows[0]
    title, reason, next_step = decision(plan, rows, gaps, s)
    fmt = money if plan.goal == "profit" else people
    totals = [
        ("预计新增购买者", people(top["buyers"].value), "按入组顾客计算"),
        ("预计新增销售额", money(top["sales"].value), "两周累计销售差额"),
        ("预计增量贡献", money(top["profit"].value), f"已扣发信成本 {money(s.cost*s.volume)}"),
        ("单封保本成本", unit_cost(top["break_even"]),
         f"按毛利率 {s.margin:.1%} 估算"),
    ]
    details = []
    observed = []
    for r in rows:
        a, b = r["test"], r["base"]
        details.append([r["name"], people(r["buyers"].value), money(r["sales"].value),
                        money(r["profit"].value), unit_cost(r["break_even"])])
        for label, group in (("发信", a), ("对照", b)):
            observed.append([r["name"], label, f"{group.n:,}", f"{group.visitors:,}", f"{group.buyers:,}",
                             f"{group.rate:.3%}", f"{group.arpu:.4f}"])
    tables = []
    if plan.action == "funnel":
        tables.append(("访问到购买的变化", ["邮件", "访问率变化", "访客购买率变化", "访问贡献", "转化贡献"],
                       [[r["name"], f"{(r['test'].visit_rate - r['base'].visit_rate)*100:+.3f} 个百分点",
                        f"{(r['test'].conversion_given_visit - r['base'].conversion_given_visit)*100:+.3f} 个百分点",
                        people(r["traffic"]), people(r["conversion"])] for r in rows]))
    tables.append((f"按 {s.volume:,} 封折算", ["比较对象", "新增购买者", "新增销售额", "增量贡献", "每封保本价"], details))
    if gaps:
        tables.append(("直接比较增量", ["对比", "差值", "95% 区间", "判断"],
                       [[g["a"] + " − " + g["b"], fmt(g["estimate"].value), interval(g["estimate"], fmt),
                         g["estimate"].status] for g in gaps]))
    trace = ["校验三臂分流", "按入组顾客聚合", "计算实验增量",
             "直接比较候选" if gaps else "检查区间方向", "测算保本价"]
    checked_history = False
    if plan.action == "evaluate":
        extra, checked_history = follow_up(exp, rows, s)
        tables.extend(extra)
        if checked_history:
            trace.append("检验同品类历史分群")
            for row in rows:
                if row["buyers"].low > 0 and row["profit"].high >= 0:
                    sql += ";\n\n-- " + row["name"] + "按历史购买细分\n" + exp.table("history", row["key"])[1]
    tables.append(("原始实验分母", ["比较对象", "组别", "入组人数", "访客", "购买者", "购买率", "人均销售额 ($)"], observed))
    notes = [
        "每行代表一名入组顾客。保留零消费顾客，按原随机分组比较两周表现。相同对照可重复展示，人数不可相加。",
        "新增销售额 = 两组人均消费差 × 封数。增量贡献 = 新增销售额 × 毛利率 − 单封成本 × 封数。未计退款和其他额外费用。",
        f"每个指标使用顾客均值差的大样本正态区间，本次包含 {family} 个对比，按 Bonferroni 控制同一指标的区间整体覆盖率约为 95%。同一对照在直接比较中抵消。",
        "毛利率、成本和封数是可修改假设。等比例折算假定客群与实验相似，实际可触达人数需另行核实。区间未包含未来市场变化。",
    ]
    if plan.split != "all":
        notes.append("分群来自实验前记录。不同人群用各自对照组，结果用于探索，不据此推断性别或购物动机。")
    if plan.split == "history" or checked_history:
        notes.append("买过同品类指实验前 12 个月内购买过该品类。")
    if checked_history:
        notes.append(f"若购买增量下限为正且贡献上限非负，继续检查同品类购买历史。每组各按 {s.volume:,} 封折算，先减各自对照再做组间差。每款邮件的 3 个分群对比单独校正，仅供探索。购买增量有差异并不能证明贡献也有差异。")
    if plan.action == "funnel":
        notes.append("整体购买率 = 访问率 × 访客购买率。用两组访客购买率均值乘访问率差计算访问贡献，交叉项平分。")
    grouping = LABEL[plan.mail] + " · " + SPLIT[plan.split]
    focus = f"{top['name']} · 每 {s.volume:,} 封"
    if plan.split != "all":
        focus = f"{LABEL[plan.mail]} · {focus}"
    return dict(title=title, reason=reason, next_step=next_step, focus=focus, totals=totals,
                scope=grouping, chart_title=GOAL[plan.goal] + "与 95% 区间",
                chart=plot([(r["name"], r["result"]) for r in rows], fmt),
                tables=tables, notes=notes, sql=sql,
                trace=trace)


def policy_report(exp, scenario):
    from targeting import budget_analysis, NAMES
    from curve_view import curve_figure

    def rate(x):
        return f"{x:.2f} 人"

    if exp.srm < .01:
        raise ValueError("样本分流异常，请检查数据。")
    grid, curves = budget_analysis(exp.path, exp.digest)
    b = grid[scenario.coverage]
    total_cost = scenario.cost*b.k
    title = "保留购买概率排序，暂缓替换"
    next_step = (f"下轮用新顾客随机验证两种名单，每组覆盖 {b.pct}%，"
                 "比较所有入组顾客的两周购买率。先确定有业务价值的最小差异。")
    if b.pct == 100:
        title = "全量覆盖时，两份名单完全相同"
        next_step = "全量投放无需排序。若预算收紧，可比较较低覆盖率下的增量。"
    elif b.adjusted.low > 0:
        title = "优先复验增量排序"
    reason = (f"覆盖 {b.pct}% 时，增量排序相对购买概率排序，每千封新增买家差为 {rate(b.gap.value)}，"
              f"单档 95% 区间为 {interval(b.gap, rate)}。按每封 {scenario.cost:g} 美元估算，"
              f"每种策略各需 {money(total_cost)}。")
    if b.pct < 100 and b.adjusted.low <= 0 <= b.adjusted.high:
        reason += "跨预算校正后，差异方向仍不确定。"
    budget_rows, money_rows = [], []
    for v in grid.values():
        budget_rows.append([f"{v.pct}%", f"{v.k:,}", money(v.k*scenario.cost),
                            *(f"{v.effects[name].value:.2f}" for name in NAMES[1:]),
                            f"{v.gap.value:+.2f}", f"[{v.adjusted.low:.2f}, {v.adjusted.high:.2f}]"])
        money_rows.append([f"{v.pct}%", *(money(x.value) for x in v.contribution(scenario).values())])
    raw_u, raw_q = curves[NAMES[0]].areas
    areas = []
    for name, curve in curves.items():
        u, q = curve.areas
        areas.append([name, f"{u:.3f}", f"{u-raw_u:+.3f}", f"{q:.3f}", f"{q-raw_q:+.3f}"])
    per_scenario = [[name, rate(b.effects[name].value*b.k/1000), money(x.value), interval(x, money)]
                    for name, x in b.contribution(scenario).items()]
    return dict(
        title=title, reason=reason, next_step=next_step,
        scope="女装邮件 · 策略复核", focus=f"覆盖 {b.pct}% · 两套排序使用同一批留出顾客",
        totals=[("留出顾客", f"{b.n:,} 人", "女装与不发信两臂"),
                ("每份名单", f"{b.k:,} 人", f"单份成本 {money(total_cost)}"),
                ("重合比例", f"{b.overlap/b.k:.1%}", f"{b.overlap:,} 位顾客"),
                ("每千封差值", rate(b.gap.value), "增量排序 − 概率排序")],
        chart_title="每千封新增购买人数与单档 95% 区间",
        chart=plot([*b.effects.items(), ("策略差值", b.gap)], rate),
        curve_svg=curve_figure(curves, b.pct),
        tables=[
            (f"覆盖 {b.pct}% 的经济测算", ["策略","预计新增买家","增量贡献","贡献的单档 95% 区间"], per_scenario),
            ("预算敏感性 · 每千封新增买家", ["覆盖","封数","预算","概率排序","增量排序","增量 − 概率","校正区间"], budget_rows),
            ("全曲线面积 · 横轴为 0 到 1", ["策略", "原始 AUUC", "AUUC 减随机", "Qini 面积", "Qini 减随机"], areas),
            ("各档增量贡献 · 美元", ["覆盖","随机期望","概率排序","增量排序"], money_rows),
            ("留出集对照", ["策略", "发信购买 / 人数", "对照购买 / 人数"], b.evidence)],
        notes=[
            "采用第 08 节相同切分与双逻辑回归，种子 42，按原组留出 20%。只使用发信前七项特征。测试样本固定，名单封数按覆盖比例向下取整，同分按留出表顺序截断。",
            "曲线在同分处合并，以选中比例为横轴。Uplift 等于选中人数乘以发信与对照的购买率差。Qini 用实际发信组人数乘以同一差。只计算两组皆有人的前缀，补入原点，以梯形积分。面积未按完美排序归一化，随机基线为首尾连线。",
            "每轮按原实验臂有放回抽样，同时复算所有策略与预算。单档为 5,000 轮配对 Bootstrap 百分位区间。跨档比较买家差使用十档 Bonferroni 校正，每档取 0.25% 至 99.75% 分位数，近似控制整体 95% 覆盖。未计模型重训波动。",
            "随机选取的期望来自全部留出顾客。贡献为名单人数乘以组间人均销售额差与毛利率的乘积，再扣名单发信费。各档均为独立预算情景，不能累加。经济测算区间未跨档校正，仅供探索。",
            "同一留出集用于多个预算的探索。曲线面积与点估计不能证明某个比例最优，需在新增样本中验证。"],
        trace=["校验三臂分流","训练双模型","计算 Uplift 与 Qini","比较十档预算","配对 Bootstrap"], sql="")


def run_agent(exp, question, previous, scenario, use_glm=False, explicit=None):
    if explicit:
        plan, mode = explicit, "指定分析"
    else:
        scenario = parse_scenario(question, scenario, previous)
        plan, mode = route(question, previous, use_glm)
    if plan.action == "clarify":
        raise ValueError("数据或工具暂不支持该问题。实验可分析访问、购买和销售额，没有城市、退款或退订记录。每次可按历史购买、渠道、新老客中的一个维度分析。")
    if plan.action == "targeting":
        report = policy_report(exp, scenario)
    else:
        report = campaign_report(exp, plan, scenario)
    report.update(question=question, mode=mode, plan=plan, scenario=scenario)
    return report


def markdown(report, exp):
    s = report["scenario"]
    lines = ["# " + report["title"], "", report["scope"] + "　｜　重点看 " + report["focus"], "",
             report["reason"], "", "**下一步**　" + report["next_step"], ""]
    if report["plan"].action != "targeting":
        lines += [f"情景假设　{s.volume:,} 封，单封 ${s.cost:g}，毛利率 {s.margin:.2%}。金额为美元。", ""]
    else:
        lines += [f"情景假设　覆盖 {s.coverage}%，每封 ${s.cost:g}，毛利率 {s.margin:.2%}，金额为美元。", ""]
        lines.extend(f"- {name}　{value}（{caption}）" for name, value, caption in report["totals"])
        lines.append("")
        lines.extend(["[Uplift 与 Qini 方法说明](https://www.uplift-modeling.com/en/latest/user_guide/metrics/index.html)",""])
    lines += ["分析模式　" + report["mode"], ""]
    bars = [[b["name"], b["value"], b["interval"]] for b in report["chart"]["bars"]]
    tables = [(report["chart_title"], ["比较对象", "点估计", "区间"], bars)] + report["tables"]
    for title, headings, rows in tables:
        lines.extend(["## " + title, "", "| " + " | ".join(headings) + " |",
                      "|" + "---|" * len(headings)])
        lines.extend("| " + " | ".join(r) + " |" for r in rows)
        lines.append("")
    lines += ["## 数据与方法", "", f"- [Hillstrom 邮件实验]({SOURCE})，{exp.n:,} 人，分流检验 p = {exp.srm:.4f}。",
              *["- " + note for note in report["notes"]], "", f"数据 SHA-256　{exp.digest}"]
    if report["sql"]:
        lines.extend(["", "## 聚合查询", "", "```sql", report["sql"], "```"])
    return "\n".join(lines) + "\n"
