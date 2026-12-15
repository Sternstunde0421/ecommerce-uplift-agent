"""供在本项目中工作的 Agent 明确指定工具，命令行输出可核对的分析结果。"""
import argparse
import json

from adviser import markdown, run_agent
from metrics import COVERAGES, Experiment, GOAL, LABEL, Scenario, SPLIT
from planner import Plan


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("evaluate", "audience", "funnel", "targeting"))
    parser.add_argument("--mail", choices=LABEL)
    parser.add_argument("--split", choices=SPLIT)
    parser.add_argument("--goal", choices=GOAL)
    parser.add_argument("--volume", type=int, help="发信封数")
    parser.add_argument("--coverage", type=int, choices=COVERAGES, help="选人重点覆盖率，默认 30")
    parser.add_argument("--cost", type=float, help="单封成本（美元）")
    parser.add_argument("--margin", type=float, help="毛利率（小数，例如 0.4）")
    parser.add_argument("--format", choices=["json", "md"], default="json")
    args = parser.parse_args(argv)
    if args.action == "targeting" and args.volume is not None:
        parser.error("选人按留出集覆盖率计算封数，请用 --coverage。")
    if args.action != "targeting" and args.coverage is not None:
        parser.error("--coverage 仅适用于 targeting。")
    if args.action == "funnel" and args.goal == "profit":
        parser.error("漏斗分解仅针对新增购买人数。")
    mail = args.mail or ("women" if args.action == "targeting" else "both")
    goal = args.goal or ("buyers" if args.action in ("funnel", "targeting") else "profit")
    split = args.split or ("history" if args.action == "audience" else "all")
    plan = Plan(args.action, mail, split, goal)
    params = {k: v for k, v in vars(args).items() if k in ("volume", "cost", "margin", "coverage") and v is not None}
    return plan, Scenario(**params), args.format


def summarize(report, exp):
    result = {
        "任务": report["scope"], "目标": GOAL[report["plan"].goal], "样本": exp.n,
        "建议": report["title"], "判断依据": report["reason"], "下一步": report["next_step"],
        "区间": [[b["name"], b["value"], b["interval"]] for b in report["chart"]["bars"]],
        "各表": {title: [header, *records] for title, header, records in report["tables"]},
        "执行步骤": report["trace"], "核验": exp.digest,
    }
    if report["plan"].action != "targeting":
        result["情景假设_美元"] = vars(report["scenario"])
    else:
        result["模型复核"] = report["totals"]
        result["情景假设_美元"] = {k:v for k,v in vars(report["scenario"]).items() if k!="volume"}
    return result


if __name__ == "__main__":
    try:
        plan, scenario, fmt = parse_args()
        exp = Experiment()
        result = run_agent(exp, "", plan, scenario, explicit=plan)
        print(markdown(result, exp) if fmt == "md" else json.dumps(summarize(result, exp), ensure_ascii=False))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
