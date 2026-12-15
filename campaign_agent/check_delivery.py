"""额外的整链验收。独立合成问题进入真实 Flask 路由，并用 CSV 或预定预算复算核对简报。"""
import argparse
import csv
from datetime import datetime, timezone
import json
import os
from statistics import mean
from time import perf_counter, sleep

from app import app
from evaluate_agent import DATA, signature
from metrics import CSV

# 每一行独立提交。验收字段为工具、邮件、人群、目标以及可核实的报表证据。
CHECKS = [
    ("换个预算，女装发6000封，每封0.11美元，毛利率42%，能盈利吗？",
     "evaluate women all profit", "profit"),
    ("看一下女装的 Uplift 排序，覆盖60%，每封0.07美元，预算和效果怎样？",
     "targeting women all buyers", "budget"),
    ("帮我按历史购物渠道对比男装推广的增量贡献。",
     "audience men channel profit", "channels"),
    ("女装下单改善能拆成多少来自访问，多少来自访客购买吗？",
     "funnel women all buyers", "funnel"),
    ("如果优先考虑买家的增长，男装跟女装应该先发哪个？",
     "evaluate both all buyers", "buyers"),
    ("分析获客表现，女装的新顾客和老顾客各多了多少买家？",
     "audience women newbie buyers", "newbie"),
    ("女装邮件能降低退款金额吗？", None, "unsupported"),
    ("男装的 Uplift 名单覆盖40%时多了多少人？", None, "unsupported"),
]


def evidence():
    with CSV.open(encoding="utf8") as f:
        records = list(csv.DictReader(f))
    def avg(segment, col, flag=None, value=None):
        return mean(float(x[col]) for x in records if x["segment"] == segment and
                    (flag is None or x[flag] == value))
    def diff(arm, col, *filter_):
        return avg(arm, col,*filter_) - avg("No E-Mail", col,*filter_)
    def usd(x):
        return ("−" if x<0 else "") + f"${abs(x):,.2f}"
    def buyers(x):
        return f"{10000*x:.1f} 人"
    m, w = "Mens E-Mail","Womens E-Mail"
    k = (4277+4261)*60//100
    return {
        "profit":[usd(6000*(.42*diff(w, "spend")-.11)), "6,000 封"],
        "budget":[f"{k:,} 人",usd(.07*k), "60%", "原始 AUUC", "Qini 面积"],
        "channels":[usd(10000*(.4*diff(m, "spend","channel",v)-.05)) for v in ["Phone","Web","Multichannel"]],
        "funnel":[f"{100*diff(w,'visit'):+.3f} 个百分点",buyers(diff(w,"conversion"))],
        "buyers":[buyers(diff(arm,"conversion")) for arm in [m,w]],
        "newbie":[buyers(diff(w,"conversion","newbie",flag)) for flag in ["0","1"]],
        "unsupported":["暂不支持"],
    }


def run(cloud=False):
    if cloud and not os.getenv("GLM_API_KEY"):
        raise SystemExit("请先配置 GLM_API_KEY")
    client, reference = app.test_client(), evidence()
    rows = []
    path = DATA/("latest_accept_cloud.json" if cloud else "latest_accept_local.json")
    data = {"utc":datetime.now(timezone.utc).isoformat(), "cloud":cloud,
            "planner_sha256":signature(DATA.parent/"planner.py"),
            "script_sha256":signature(DATA.parent/"check_delivery.py"), "records":rows}
    failures = 0
    for question, goal, name in CHECKS:
        start = perf_counter()
        resp = client.post("/api/analyze",json={"question":question,"glm":cloud})
        elapsed = round((perf_counter()-start)*1000,2)
        payload = resp.get_json() or {}
        message = payload.get("markdown", payload.get("error",""))
        mode = next((s[5:] for s in message.splitlines() if s.startswith("分析模式　")), "拒绝或报错")
        plan = payload.get("plan")
        actual = " ".join(plan[k] for k in ["action","mail","split","goal"]) if plan else None
        missing = [key for key in reference[name] if key not in message]
        ok = actual == goal and not missing and resp.status_code == (200 if goal else 400)
        rows.append(dict(q=question,correct=ok,expected=goal,actual=actual,mode=mode,
                         evidence=reference[name],missing=missing,ms=elapsed,code=resp.status_code))
        print(name,ok,mode,missing,flush=True)
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        if cloud and goal:
            failures = failures+1 if "接管" in mode else 0
            if failures >= 3 or any(x in mode for x in ["401","403","1302","1308","1113"]):
                print("请求失败，暂停云端部分")
                break
            sleep(8)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--cloud",action="store_true")
    run(parser.parse_args().cloud)
