"""按第 08 节的固定切分重新训练，使用重叠名单的配对重抽样。"""
from functools import lru_cache
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from metrics import CONTROL, MAIL, COVERAGES, Estimate

ROUNDS = 5000
NAMES = ("随机选取的期望", "按购买概率", "按预测增量")


FEATURES = ["recency", "history", "mens", "womens", "newbie", "zip_code", "channel"]


def fit(arm):
    features = ColumnTransformer([
        ("months", StandardScaler(), ["recency"]),
        ("amount", make_pipeline(FunctionTransformer(np.log1p), StandardScaler()), ["history"]),
        ("flags", "passthrough", ["mens", "womens", "newbie"]),
        ("group", OneHotEncoder(handle_unknown="ignore", sparse_output=False), ["zip_code", "channel"]),
    ])
    model = make_pipeline(features, LogisticRegression(C=0.1, max_iter=1000))
    return model.fit(arm[FEATURES], arm.conversion)


@lru_cache(maxsize=1)
def holdout(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("数据已更新，请重启应用以同步实验和模型。")
    df = pd.read_csv(BytesIO(data))
    train, test = train_test_split(df, test_size=.2, random_state=42, stratify=df.segment)
    test = test[test.segment.isin([MAIL["women"], CONTROL])]
    scores = {}
    for arm in (CONTROL, MAIL["women"]):
        scores[arm] = fit(train[train.segment == arm]).predict_proba(test[FEATURES])[:, 1]
    probability = scores[MAIL["women"]]
    return (test.segment.eq(MAIL["women"]).to_numpy(), test.conversion.to_numpy(),
            test.spend.to_numpy(), probability, probability - scores[CONTROL])


@dataclass(frozen=True)
class Curve:
    x: np.ndarray
    uplift: np.ndarray
    qini: np.ndarray

    @property
    def areas(self):
        """x 是 0–1 覆盖比例，面积未除以完美模型面积。"""
        def integrate(y):
            return float(np.sum(np.diff(self.x) * (y[:-1]+y[1:]) / 2))
        return integrate(self.uplift), integrate(self.qini)


def ranking_curve(treated, outcome, scores):
    """曲线上合并相同预测分数，跳过尚不同时包含两臂的前缀。"""
    order = np.argsort(-scores, kind="stable")
    t, y = treated[order], outcome[order]
    nt, yt, yc = t.cumsum(), (t*y).cumsum(), ((~t)*y).cumsum()
    k = np.arange(1, len(t)+1)
    nc = k-nt
    valid = np.r_[np.diff(scores[order]) != 0, True] & (nt>0) & (nc>0)
    delta = yt[valid]/nt[valid] - yc[valid]/nc[valid]
    return Curve(np.r_[0., k[valid]/len(t)], np.r_[0., k[valid]*delta],
                 np.r_[0., nt[valid]*delta])


def curve_set(treated, outcome, prob, lift):
    a, b = [ranking_curve(treated, outcome, scores) for scores in (prob, lift)]
    baseline = Curve(np.array([0., 1.]), np.array([0., a.uplift[-1]]), np.array([0., a.qini[-1]]))
    return dict(zip(NAMES, (baseline, a, b)))


@dataclass(frozen=True)
class Budget:
    pct: int
    n: int
    k: int
    overlap: int
    evidence: list
    effects: dict
    gap: Estimate
    adjusted: Estimate
    sales: dict

    def contribution(self, scenario):
        return {name: value.scale(self.k*scenario.margin, -self.k*scenario.cost)
                for name, value in self.sales.items()}


def estimate(point, draws, tests=1):
    tail = .025 / tests
    lo, hi = np.quantile(draws, [tail, 1-tail])
    return Estimate(float(point), float(lo), float(hi))


def rank_positions(scores):
    # 固定预算时不能超发，同分按原留出表的稳定次序截断。
    pos = np.empty(len(scores), dtype=int)
    pos[np.argsort(-scores, kind="stable")] = np.arange(1, len(scores)+1)
    return pos


def paired_draws(ix, bins, outcome, spend, rng):
    """每轮在同一臂抽一次顾客；按两个排名所在十分位累加，复用到所有覆盖档。"""
    m, n = len(COVERAGES), len(ix)
    out = np.empty((ROUNDS, 2, m, 2))
    for start in range(0, ROUNDS, 64):
        size = min(64, ROUNDS-start)
        sample = rng.choice(ix, size=(size, n), replace=True)
        y, amount = outcome[sample].ravel(), spend[sample].ravel()
        for j, group in enumerate(bins):
            keys = (group[sample]+m*np.arange(size)[:, None]).ravel()
            def counts(weights=None):
                return np.bincount(keys, weights=weights, minlength=size*m).reshape(size, m).cumsum(1)
            total = counts()
            if not total.all():
                raise ValueError("部分预算档缺少实验组或对照组，请扩大样本。")
            out[start:start+size, j, :, 0] = counts(y)/total
            out[start:start+size, j, :, 1] = counts(amount)/total
    return out


@lru_cache(maxsize=1)
def budget_analysis(path, digest):
    treated, y, spent, prob, lift = holdout(path, digest)
    n = len(y)
    cutoffs = n*np.array(COVERAGES)//100
    ranks = [rank_positions(s) for s in (prob, lift)]
    bins = [np.searchsorted(cutoffs, rank) for rank in ranks]
    rng = np.random.default_rng(42)
    draws = paired_draws(np.flatnonzero(treated), bins, y, spent, rng)
    draws -= paired_draws(np.flatnonzero(~treated), bins, y, spent, rng)
    by_budget = {}
    for idx, (pct, k) in enumerate(zip(COVERAGES, cutoffs)):
        masks = [np.ones(n, dtype=bool), *(rank <= k for rank in ranks)]
        evidence, effects, sales = [], {}, {}
        for j, (name, mask) in enumerate(zip(NAMES, masks)):
            t, c = mask & treated, mask & ~treated
            if min(t.sum(), c.sum()) == 0:
                raise ValueError("该覆盖率下没有可比较的实验组和对照组。")
            evidence.append([name, f"{y[t].sum()} / {t.sum():,}", f"{y[c].sum()} / {c.sum():,}"])
            sample = draws[:, j-1, idx] if j else draws[:, 0, -1]
            effects[name] = estimate(1000*(y[t].mean()-y[c].mean()), 1000*sample[:, 0])
            sales[name] = estimate(spent[t].mean()-spent[c].mean(), sample[:, 1])
        point = effects[NAMES[2]].value - effects[NAMES[1]].value
        differences = 1000*(draws[:, 1, idx, 0] - draws[:, 0, idx, 0])
        by_budget[pct] = Budget(pct, n, int(k), int((masks[1]&masks[2]).sum()),
            evidence, effects, estimate(point,differences), estimate(point,differences,len(COVERAGES)), sales)
    return by_budget, curve_set(treated, y, prob, lift)


def evaluate_policy(path, digest, coverage=30):
    """兼容第 08、09 节的原始六项返回值。"""
    r = budget_analysis(path, digest)[0][coverage]
    return r.effects, r.evidence, r.gap, r.n, r.k, r.overlap
