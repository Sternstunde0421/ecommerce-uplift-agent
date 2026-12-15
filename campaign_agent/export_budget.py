"""导出预算选择的完整数值、曲线与静态预览。"""
from pathlib import Path
import argparse
import pandas as pd
from adviser import run_agent, markdown
from metrics import Experiment, Scenario
from planner import Plan
from targeting import budget_analysis, NAMES


def export(exp, s, folder):
    folder.mkdir(parents=True, exist_ok=True)
    policy = Plan("targeting", "women", "all", "buyers")
    report = run_agent(exp, "", policy, s, explicit=policy)
    grid, curves = budget_analysis(exp.path, exp.digest)
    (folder / "选人策略评估.md").write_text(markdown(report, exp), encoding="utf8")
    (folder / "Uplift与Qini.svg").write_text(report["curve_svg"], encoding="utf8")
    records = []
    for b in grid.values():
        for name, contribution in b.contribution(s).items():
            effect = b.effects[name]
            records.append({
                "覆盖率百分数":b.pct, "策略":name, "池人数":b.n, "名单人数":b.k, "每封美元":s.cost,
                "毛利率":s.margin, "预算美元":b.k*s.cost, "每千封新增买家":effect.value,
                "单档下限":effect.low, "单档上限":effect.high, "名单新增买家":effect.value*b.k/1000,
                "名单贡献美元":contribution.value, "贡献下限":contribution.low, "贡献上限":contribution.high,
                "两排序名单重合数": b.overlap,"两排序每千封差_增量减概率":b.gap.value,
                "策略差单档下限":b.gap.low,"策略差单档上限":b.gap.high,
                "策略差校正下限":b.adjusted.low, "策略差校正上限":b.adjusted.high})
    pd.DataFrame(records).to_csv(folder/"预算敏感性.csv",index=False,encoding="utf-8-sig",float_format="%.8f")
    pd.concat([pd.DataFrame(dict(策略=name, 覆盖比例=c.x, Uplift=c.uplift, Qini=c.qini)) for name,c in curves.items()]
              ).to_csv(folder/"曲线坐标.csv",index=False,encoding="utf-8-sig",float_format="%.10f")
    print(report["reason"])
    for name in NAMES:
        print(name, "AUUC、Qini 面积", tuple(round(a,4) for a in curves[name].areas))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cost", type=float, default=.05)
    p.add_argument("--margin", type=float, default=.4)
    p.add_argument("--coverage", type=int, default=30)
    p.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1]/"output"/"预算分析")
    args = p.parse_args()
    export(Experiment(), Scenario(cost=args.cost, margin=args.margin, coverage=args.coverage), args.out)
