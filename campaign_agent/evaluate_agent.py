"""一次性评测，标签只在规划完成后参与打分。默认不联网。"""
import argparse
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import statistics
from time import perf_counter, sleep
import os

from planner import Plan, Scenario, route, parse_scenario, clean, EXAMPLES
from audit_questions import CASES

HERE = Path(__file__).resolve().parent
DATA = HERE / "evaluation"


def held_out():
    path = DATA / "holdout.json"
    items = json.loads(path.read_text(encoding="utf8"))
    earlier = [c[1] for c in CASES] + sum(EXAMPLES.values(), [])
    keys = {clean(item["q"]) for item in items}
    if (len(keys) != len(items) or len(set(t['id'] for t in items)) != len(items)
            or keys.intersection(map(clean, earlier))):
        raise ValueError("题目或编号重复")
    return items


def signature(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def attempt(question, previous, cloud):
    trace = {"source": "validation", "attempts": []}
    plan, s = None, Scenario()
    t0 = perf_counter()
    try:
        s = parse_scenario(question, s, previous)
        selected, label = route(question, previous, cloud, trace)
        trace["label"] = label
        if selected.action != "clarify":
            plan = selected
    except ValueError as exc:
        trace["label"] = str(exc)
    return plan, s, trace, round((perf_counter() - t0)*1000, 3)


def score(item, cloud):
    actual, s, trace, elapsed = attempt(item["q"], Plan(*item["prev"]), cloud)
    expected = Plan(*item["answer"]) if item["answer"] else None
    scenario = replace(Scenario(), **item["updates"])
    tool_ok = (expected.action if expected else None) == (actual.action if actual else None)
    passed = actual == expected and (expected is None or s == scenario)
    return dict(id=item["id"], group=item["group"], tool_ok=tool_ok, passed=passed,
                actual=asdict(actual) if actual else None, scenario=asdict(s), ms=elapsed, **trace)


def evaluate(cloud, outfile, resume=False):
    if cloud and not os.getenv("GLM_API_KEY"):
        raise SystemExit("请先配置 GLM_API_KEY")
    from datetime import datetime, timezone
    cases = held_out()
    output = dict(utc=datetime.now(timezone.utc).isoformat(), cloud=cloud,
                  planner_sha256=signature(HERE/"planner.py"), cases_sha256=signature(DATA/"holdout.json"),
                  total=len(cases), records=[])
    if resume:
        prior = json.loads(outfile.read_text(encoding="utf8"))
        if any(prior[k] != output[k] for k in ("planner_sha256", "cases_sha256", "cloud", "total")):
            raise SystemExit("评测版本或模式已变，不允许合并。")
        output = prior
        output.setdefault("resumed", []).append(dict(after=len(prior["records"]),
                                                utc=datetime.now(timezone.utc).isoformat()))
    rows = output["records"]
    if [r["id"] for r in rows] != [c["id"] for c in cases[:len(rows)]]:
        raise SystemExit("题号顺序不匹配。")
    failures = 0
    for case in cases[len(rows):]:
        row = score(case, cloud)
        rows.append(row)
        print(row["id"], row["source"], row["passed"], row["ms"], flush=True)
        outfile.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        if row["source"] == "fallback":
            failures += 1
            if failures >= 3 or any(x in row.get("reason","") for x in ["401","403","1113","1308","1302"]):
                print("接口连续失败或限额不足，停止后续调用。")
                break
        if row["source"] == "glm":
            failures = 0
        if cloud and row["attempts"]:
            sleep(7)
    print("完成", len(rows), "精确匹配", sum(r["passed"] for r in rows),
          "模型返回", sum(r["source"]=="glm" for r in rows),
          "中位耗时(ms)", statistics.median(r["ms"] for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", action="store_true", help="仅继续同版本同问题集未运行的部分")
    parser.add_argument("--cloud", action="store_true", help="将合成问题逐条交给 GLM，最多两次免费模型请求/题")
    args = parser.parse_args()
    # 默认重跑不覆盖首次评测证据
    evaluate(args.cloud, DATA / ("latest_cloud.json" if args.cloud else "latest_local.json"), args.resume)
