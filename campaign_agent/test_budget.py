"""独立算术检查、云端失败处理及选人交互回归。离线运行，无需密钥。"""
import json
import os
from dataclasses import asdict
from unittest import TestCase, main
from unittest.mock import Mock, patch

import numpy as np
import requests
from scipy.integrate import trapezoid

from app import app, experiment
from evaluate_agent import DATA, held_out, signature
from metrics import COVERAGES, Scenario
from planner import Plan, MODELS, parse_scenario, route
from targeting import budget_analysis, holdout, ranking_curve, NAMES


class BudgetTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()
        cls.grid, cls.curves = budget_analysis(experiment.path, experiment.digest)
        cls.samples = holdout(experiment.path, experiment.digest)

    def test_tied_toy_curve(self):
        # 两对同分，前两人中发信 1/1、对照 0/1。全体两臂购买率相等。
        c = ranking_curve(np.array([True,False,True,False]), np.array([1,0,0,1]), np.array([4,4,3,3]))
        np.testing.assert_allclose(c.x, [0,.5,1])
        np.testing.assert_allclose(c.uplift, [0,2,0])
        np.testing.assert_allclose(c.qini, [0,1,0])
        np.testing.assert_allclose(c.areas, [1,.5])

    def test_all_cutoffs_from_raw_lists(self):
        treated, y, spend, prob, lift = self.samples
        self.assertEqual((len(y),sum(y)),(8538,72))
        self.assertEqual(tuple(self.grid), COVERAGES)
        for p,b in self.grid.items():
            k = int(len(y)*p/100)
            top = []
            self.assertEqual(b.k,k)
            for name,scores in zip(NAMES[1:],(prob,lift)):
                ix = np.argsort(-scores, kind="stable")[:k]
                top.append(set(ix))
                t,c = ix[treated[ix]], ix[~treated[ix]]
                delta = np.sum(y[t])/len(t) - np.sum(y[c])/len(c)
                sales = np.sum(spend[t])/len(t) - np.sum(spend[c])/len(c)
                self.assertAlmostEqual(b.effects[name].value,1000*delta)
                self.assertAlmostEqual(b.contribution(Scenario())[name].value,k*(sales*.40-.05))
                self.assertAlmostEqual(b.contribution(Scenario(cost=.18))[name].value,k*(sales*.40-.18))
            self.assertEqual(b.overlap,len(top[0]&top[1]))
            self.assertAlmostEqual(b.gap.value,b.effects[NAMES[2]].value-b.effects[NAMES[1]].value)
            self.assertLessEqual(b.adjusted.low,b.gap.low)
            self.assertGreaterEqual(b.adjusted.high,b.gap.high)
        self.assertEqual(self.grid[30].overlap,1710)
        self.assertEqual(self.grid[100].gap.high,0)
        self.assertEqual(self.grid[100].gap.low,0)

    def test_area_and_endpoint(self):
        t, y, spend, prob, lift = self.samples
        overall = y[t].mean()-y[~t].mean()
        for name,curve in self.curves.items():
            self.assertTrue((np.diff(curve.x)>0).all())
            self.assertEqual(curve.x[-1],1)
            self.assertAlmostEqual(curve.uplift[-1],len(t)*overall)
            self.assertAlmostEqual(curve.qini[-1],t.sum()*overall)
            np.testing.assert_allclose(curve.areas,[trapezoid(curve.uplift,curve.x),trapezoid(curve.qini,curve.x)])
        for name, score in zip(NAMES[1:], [prob,lift]):
            c = self.curves[name]
            # 独立选择每个检查点的名单，复算两种缩放方式。
            order = np.argsort(-score, kind="stable")
            for i in range(1,len(c.x),139):
                ix = order[:int(round(c.x[i]*len(t)))]
                a, b = ix[t[ix]], ix[~t[ix]]
                self.assertAlmostEqual(c.qini[i], y[a].sum()-y[b].sum()*len(a)/len(b))
                self.assertAlmostEqual(c.uplift[i], c.qini[i]*len(ix)/len(a))

    def test_budget_followup_and_markdown(self):
        first = self.client.post("/api/analyze",json={"question":"女装 Uplift 曲线，覆盖20%到70%，每封0.12美元，毛利率35%"}).json
        self.assertEqual(first["scenario"]["coverage"],20)
        self.assertIn("<svg",first["html"])
        self.assertIn("Qini 面积",first["markdown"])
        second = self.client.post("/api/analyze",json=dict(question="改成覆盖70%呢？",plan=first["plan"],scenario=first["scenario"])).json
        self.assertEqual(second["scenario"],asdict(Scenario(cost=.12,margin=.35,coverage=70)))
        self.assertIn("5,976",second["markdown"])
        self.assertIn("$717.12",second["markdown"])
        self.assertIn("5,976 人",second["markdown"])
        self.assertIn("1.24 人",second["markdown"])
        response = self.client.post("/api/analyze", json={"question":"如果优先考虑买家的增长，男装跟女装应该先发哪个？"})
        self.assertEqual(response.json["plan"],asdict(Plan(goal="buyers")))
        for q in ["男装 Uplift", "女装模型覆盖15%", "覆盖-30%", "女装选人覆盖120%"]:
            self.assertEqual(self.client.post("/api/analyze",json={"question":q}).status_code,400)

    def test_first_run_integrity(self):
        cases = held_out()
        self.assertEqual(len(cases),24)
        for mode in ("local","cloud"):
            result=json.loads((DATA/f"first_{mode}.json").read_text(encoding="utf8"))
            self.assertEqual(result["cases_sha256"],signature(DATA/"holdout.json"))
            self.assertEqual([r["id"] for r in result["records"]],[x["id"] for x in cases])
            for row,case in zip(result["records"],cases):
                expected = case["answer"]
                actual = row["actual"]
                if expected is None:
                    correct = actual is None
                else:
                    correct = (actual == asdict(Plan(*expected)) and row["scenario"] == asdict(Scenario(**case["updates"])))
                self.assertEqual(correct,row["passed"])


def busy(code):
    reply=Mock(status_code=429,headers={"Content-Type":"application/json"})
    reply.json.return_value={"error":{"code":code}}
    return reply


@patch.dict(os.environ,{"GLM_API_KEY":"test-key"})
@patch("planner._cooldown_until",0.0)
class CloudTests(TestCase):
    @patch("planner.requests.post", side_effect=AssertionError("边界题不应发出模型请求"))
    def test_cloud_enabled_guard_questions(self, post):
        from check_delivery import CHECKS
        guards = [q for q, expected, _ in CHECKS if expected is None]
        self.assertEqual(len(guards), 2)
        with app.test_client() as client:
            for q in guards:
                with self.subTest(question=q):
                    r = client.post("/api/analyze", json={"question": q, "glm": True})
                    self.assertEqual(r.status_code, 400)
                    self.assertIn("暂不支持", r.json["error"])
        post.assert_not_called()

    @patch("planner.requests.post")
    def test_busy_can_switch_once(self,post):
        reply=Mock(status_code=200)
        call={"name":"targeting","arguments":json.dumps(dict(mail="women",split="all",goal="buyers"))}
        reply.json.return_value={"choices":[{"message":{"tool_calls":[{"function":call}]}}]}
        post.side_effect=[busy(1305),reply]
        trace={}
        p,mode=route("比较女装 Uplift 和购买概率",Plan(),True,trace)
        self.assertEqual(p.action,"targeting")
        self.assertEqual(trace["attempts"],list(MODELS))
        self.assertEqual(trace["source"],"glm")
        self.assertIn(MODELS[1],mode)
        self.assertEqual([c.kwargs["json"]["model"] for c in post.call_args_list],list(MODELS))

    @patch("planner.requests.post")
    def test_rate_limit_cools_down(self,post):
        post.return_value=busy(1302)
        for _ in range(2):
            trace={}
            p,mode=route("女装邮件按渠道比较收益",Plan(),True,trace)
            self.assertEqual(p,Plan("audience","women","channel"))
            self.assertEqual(trace["source"],"fallback")
        self.assertEqual(post.call_count,1)
        self.assertEqual(trace["attempts"],[])

    @patch("planner.requests.post")
    def test_timeout_or_contradiction(self,post):
        reply=Mock(status_code=200)
        tool={"name":"evaluate","arguments":json.dumps(dict(mail="men",split="all",goal="profit"))}
        reply.json.return_value={"choices":[{"message":{"tool_calls":[{"function":tool}]}}]}
        post.side_effect=[requests.Timeout(),reply]
        for _ in range(2):
            p,mode=route("女装邮件测算利润",Plan(),True)
            self.assertIn("本地",mode)
            self.assertEqual(p.mail,"women")


if __name__ == "__main__":
    main()
