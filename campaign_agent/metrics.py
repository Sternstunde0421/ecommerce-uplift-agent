"""Hillstrom 公开随机实验。SQL 核对原始分母，Python 计算区间和投放情景。"""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from itertools import combinations
from math import sqrt
from pathlib import Path
import sqlite3

import pandas as pd
from scipy.stats import chisquare, norm


CSV = Path(__file__).resolve().parents[1] / "hillstrom.csv"
CONTROL = "No E-Mail"
MAIL = {"men": "Mens E-Mail", "women": "Womens E-Mail"}
LABEL = {"men": "男装邮件", "women": "女装邮件", "both": "两种邮件"}
SPLIT = {"all": "全体顾客", "history": "历史购买", "channel": "购物渠道", "newbie": "新老顾客"}
GOAL = {"profit": "增量贡献", "buyers": "新增购买人数"}
COVERAGES = tuple(range(10, 101, 10))
AGGREGATE = """SELECT {dimension} AS cohort, segment,
       COUNT(*) AS n, SUM(visit) AS visitors,
       SUM(conversion) AS buyers, SUM(spend) AS sales,
       SUM(spend * spend) AS sum_sq
FROM customers
GROUP BY cohort, segment
ORDER BY cohort, segment"""


@dataclass(frozen=True)
class Scenario:
    volume: int = 10000
    cost: float = 0.05
    margin: float = 0.4
    coverage: int = 30

    def __post_init__(self):
        if type(self.coverage) is not int or self.coverage not in COVERAGES:
            raise ValueError("模型选人的覆盖率可选 10% 到 100%，每档 10 个百分点。")
        if type(self.volume) is not int or not 1 <= self.volume <= 10_000_000:
            raise ValueError("请用 1 到 1000 万之间的整数表示投放封数。")
        if not 0 <= self.cost <= 1000 or not 0 <= self.margin <= 1:
            raise ValueError("每封成本需在 0–1000 美元，毛利率需在 0%–100%。")


@dataclass(frozen=True)
class Group:
    n: int
    visitors: int
    buyers: int
    sales: float
    sum_sq: float

    @property
    def rate(self):
        return self.buyers / self.n

    @property
    def arpu(self):
        return self.sales / self.n

    @property
    def visit_rate(self):
        return self.visitors / self.n

    @property
    def conversion_given_visit(self):
        return self.buyers / self.visitors if self.visitors else 0

    def variance(self, metric):
        """顾客独立，返回样本均值的方差。"""
        if metric == "buyers":
            return self.rate * (1 - self.rate) / (self.n - 1)
        return max(0, self.sum_sq - self.sales**2 / self.n) / ((self.n - 1) * self.n)


def dimension_sql(split, mail):
    if split == "history":
        col, item = ("womens", "女装") if mail == "women" else ("mens", "男装")
        return f"CASE WHEN {col}=1 THEN '买过{item}' ELSE '未买过{item}' END"
    return {
        "all": "'全体顾客'",
        "channel": "CASE channel WHEN 'Web' THEN '网络' WHEN 'Phone' THEN '电话' ELSE '多渠道' END",
        "newbie": "CASE WHEN newbie=1 THEN '新顾客' ELSE '老顾客' END",
    }[split]


class Experiment:
    def __init__(self, path=CSV):
        self.path = path
        data = path.read_bytes()
        self.digest = sha256(data).hexdigest()
        df = pd.read_csv(BytesIO(data))
        flags = ["conversion", "visit", "womens", "mens", "newbie"]
        if (df.empty or df.isna().any().any() or not df[flags].isin([0, 1]).all().all()
                or set(df.segment) != {CONTROL, *MAIL.values()}
                or set(df.channel) != {"Web", "Phone", "Multichannel"}
                or (df.conversion > df.visit).any() or (df.spend < 0).any()
                or not df.spend.gt(0).equals(df.conversion.eq(1))):
            raise ValueError("请核查 CSV 的缺失、分组、购买与金额字段。")
        self.n = len(df)
        self.duplicates = int(df.duplicated().sum())
        self.counts = {k: int(v) for k, v in df.segment.value_counts().items()}
        self.srm = float(chisquare(list(self.counts.values())).pvalue)
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        df.to_sql("customers", self.db, index=False)
        self.db.execute("PRAGMA query_only=ON")

    @lru_cache(maxsize=12)
    def table(self, split, mail):
        sql = AGGREGATE.format(dimension=dimension_sql(split, mail))
        groups = {}
        for cohort, arm, *values in self.db.execute(sql):
            groups.setdefault(cohort, {})[arm] = Group(*values)
        return groups, sql

    def candidates(self, split, mail):
        if split != "all" and mail == "both":
            raise ValueError("分群时请选择男装或女装其中一种邮件。")
        groups, sql = self.table(split, mail)
        rows = []
        for cohort, arms in groups.items():
            for key in (MAIL if mail == "both" else [mail]):
                if not {CONTROL, MAIL[key]} <= arms.keys():
                    raise ValueError("该人群缺少相应对照或发信组，无法估计增量。")
                treatment, base = arms[MAIL[key]], arms[CONTROL]
                if min(treatment.buyers, base.buyers) < 10:
                    raise ValueError("该分组购买事件不足 10 个，当前近似区间不可靠，建议扩大分组。")
                name = LABEL[key] if split == "all" else cohort
                rows.append({"name": name, "key": key, "test": treatment, "base": base})
        return rows, sql


@dataclass(frozen=True)
class Estimate:
    value: float
    low: float
    high: float

    def scale(self, factor, offset=0):
        return Estimate(*(x * factor + offset for x in (self.value, self.low, self.high)))

    @property
    def status(self):
        if self.low > 0:
            return "区间为正"
        if self.high < 0:
            return "区间为负"
        return "方向待确认"


def contrast(terms, metric, critical):
    """terms 为独立实验单元均值及其正负号。共用的对照在传入前抵消。"""
    value = sum(sign * (g.rate if metric == "buyers" else g.arpu) for sign, g in terms)
    variance = sum(g.variance(metric) for _, g in terms)
    half_width = critical * sqrt(variance)
    return Estimate(value, value - half_width, value + half_width)


def compare(experiment, mail, split, goal, scenario):
    if experiment.srm < 0.01:
        raise ValueError("实际分流与 1∶1∶1 显著不符，请先核对实验分配和入组日志。")
    rows, sql = experiment.candidates(split, mail)
    # 同一指标同时覆盖每组对照差与所有两两差，避免只检验事后挑出的第一名。
    family = len(rows) * (len(rows) + 1) // 2
    z = float(norm.isf(0.025 / family))
    n = scenario.volume
    for row in rows:
        a, b = row["test"], row["base"]
        terms = [(1, a), (-1, b)]
        sales = contrast(terms, "sales", z)
        row["sales"] = sales.scale(n)
        row["buyers"] = contrast(terms, "buyers", z).scale(n)
        row["profit"] = sales.scale(n * scenario.margin, -n * scenario.cost)
        row["break_even"] = sales.value * scenario.margin
        row["result"] = row[goal]
        # 对称分解 Δ(访问率 × 访客购买率)，交叉项各分一半，仅描述漏斗。
        row["traffic"] = (a.visit_rate - b.visit_rate) * (
            a.conversion_given_visit + b.conversion_given_visit) / 2 * n
        row["conversion"] = row["buyers"].value - row["traffic"]

    rows.sort(key=lambda r: r["result"].value, reverse=True)
    differences = []
    for first, second in combinations(rows, 2):
        terms = [(1, first["test"]), (-1, second["test"])]
        if split != "all":
            terms.extend([(-1, first["base"]), (1, second["base"])])
        if goal == "profit":
            # 在相同封数和相同单价下，相减时邮件费用抵消。
            diff = contrast(terms, "sales", z).scale(n * scenario.margin)
        else:
            diff = contrast(terms, "buyers", z).scale(n)
        differences.append({"a": first["name"], "b": second["name"], "estimate": diff})
    return rows, differences, sql, family
