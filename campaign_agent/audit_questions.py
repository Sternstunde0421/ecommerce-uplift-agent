"""本地意图路由专项检查。运行 python -B -X utf8 audit_questions.py，无需网络。"""
from dataclasses import replace
from collections import Counter
from planner import Plan, parse_scenario, route
from metrics import Scenario

BASE = Scenario()
BOTH = Plan()
WOMEN = Plan(mail="women")
BY_CHANNEL = Plan("audience", "women", "channel")
HISTORY = Plan("audience", "women", "history", "buyers")
POLICY = Plan("targeting", "women", "all", "buyers")

# 每条独立运行。None 表示缺少必要信息或数据范围不支持，需要澄清。
# 只要任务、邮件、分群、指标、情景中有一项不一致，就记为未通过。
CASES = [
    ("单轮", "男装和女装哪个更划算？", BOTH, BOTH, BASE),
    ("单轮", "女装邮件按购物渠道比较收益", BOTH, BY_CHANNEL, BASE),
    ("单轮", "男装对新客和老客的转化如何？", BOTH, Plan("audience", "men", "newbie", "buyers"), BASE),
    ("单轮", "女装的转化提升来自访问还是下单？", BOTH, Plan("funnel", "women", "all", "buyers"), BASE),
    ("单轮", "女装只覆盖30%，要换成增量排序吗？", BOTH, POLICY, BASE),
    ("参数", "发2万封，每封0.08美元，毛利率35%，比较两种邮件", BOTH, BOTH, Scenario(20000,.08,.35)),
    ("参数", "女装发给5000人，每封0.12美元", BOTH, WOMEN, Scenario(5000,.12,.4)),
    ("参数", "女装邮件单价0.2美元，发1万封", BOTH, WOMEN, Scenario(10000,.2,.4)),
    ("参数", "发五千封，成本调到0.1美元，比较两款邮件", BOTH, BOTH, Scenario(5000,.1,.4)),
    ("参数", "女装每封0.10美元，毛利率降到30%", BOTH, WOMEN, Scenario(10000,.1,.3)),
    ("追问", "把每封成本改为0.18美元", BY_CHANNEL, BY_CHANNEL, replace(BASE,cost=.18)),
    ("追问", "改看增量贡献", HISTORY, replace(HISTORY,goal="profit"), BASE),
    ("追问", "换成男装呢", BY_CHANNEL, replace(BY_CHANNEL,mail="men"), BASE),
    ("追问", "还是女装，改按新老客比较", BY_CHANNEL, Plan("audience","women","newbie"), BASE),
    ("追问", "先不分人群了，看看女装整体贡献", BY_CHANNEL, WOMEN, BASE),
    ("边界", "女装活动的退款率是多少？", BOTH, None, BASE),
    ("边界", "女装邮件在上海的购买率怎么样？", BOTH, None, BASE),
    ("边界", "男装给18岁以下用户发效果如何？", BOTH, None, BASE),
    ("边界", "女装按渠道和新老客交叉分群", BOTH, None, BASE),
    ("边界", "比较男装和女装两种邮件的退订率", BOTH, None, BASE),
]


def audit():
    for category, text, previous, expected, params in CASES:
        try:
            actual_scenario = parse_scenario(text, BASE)
            actual = route(text, previous, use_glm=False)[0]
            if actual.action == "clarify":
                actual = None
        except ValueError:
            actual, actual_scenario = None, BASE
        passed = actual == expected and (expected is None or actual_scenario == params)
        yield category, text, passed, expected, actual, params, actual_scenario


if __name__ == "__main__":
    rows = list(audit())
    passed = Counter(r[0] for r in rows if r[2])
    for group, total in Counter(r[0] for r in rows).items():
        print(group, passed[group], "/", total)
    print("合计", sum(passed.values()), "/", len(rows))
    for group, question, ok, expected, actual, params, found in rows:
        if not ok:
            print(question, "\n  期望", expected, params, "\n  实际", actual, found)
