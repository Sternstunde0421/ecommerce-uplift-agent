"""在本文件所在目录运行 python -B -m unittest -v。联网调用全部模拟。"""
import csv
from dataclasses import asdict
import json
from math import sqrt
from statistics import mean, variance, NormalDist
from unittest import TestCase, main
from unittest.mock import Mock, patch

from app import app, experiment as exp
from adviser import run_agent, markdown
from metrics import CSV, Scenario, compare
from planner import Plan, parse_scenario, local_plan, route, MODEL

BASIC = Scenario()
QUESTIONS = [
    ("两种邮件选哪款更划算？", Plan()),
    ("下一轮怎么投？", Plan()),
    ("男装邮件值不值得发？", Plan(mail="men")),
    ("发女装给谁能增加购买人数", Plan("audience", "women", "history", "buyers")),
    ("女装按渠道比较贡献", Plan("audience", "women", "channel")),
    ("男装对新老用户效果如何？", Plan("audience", "men", "newbie")),
    ("女装的增长来自哪个环节", Plan("funnel", "women", "all", "buyers")),
    ("男装和女装哪个带来更多买家", Plan(goal="buyers")),
    ("女装覆盖30%，比较Uplift和购买概率", Plan("targeting", "women", "all", "buyers")),
    ("男装的Uplift策略可以替换吗", Plan("clarify")),
    ("查女装邮件打开率", Plan("clarify")),
    ("昨天的退款是多少？", Plan("clarify")),
]


class AgentTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = app.test_client()
        with CSV.open(encoding="utf-8") as source:
            cls.data = list(csv.DictReader(source))

    def test_01_independent_raw_check(self):
        self.assertEqual((exp.n, exp.duplicates), (64000, 6562))
        self.assertAlmostEqual(exp.srm, .90369, places=4)
        rows, gaps, _, family = compare(exp, "both", "all", "profit", BASIC)
        self.assertEqual(family, 3)
        groups = {s: [float(d["spend"]) for d in self.data if d["segment"] == s]
                  for s in ["No E-Mail", "Mens E-Mail", "Womens E-Mail"]}
        for row, group in zip(rows, ["Mens E-Mail", "Womens E-Mail"]):
            values = groups[group]
            self.assertEqual(row["test"].n, len(values))
            self.assertEqual(row["test"].buyers, sum(v > 0 for v in values))
            self.assertAlmostEqual(row["profit"].value,
                                   4000 * (mean(values) - mean(groups["No E-Mail"])) - 500)
        # 两款邮件直接做差时，共用对照不应重复计入方差。
        a, b = groups["Mens E-Mail"], groups["Womens E-Mail"]
        z = NormalDist().inv_cdf(1 - .025/3)
        gap = gaps[0]["estimate"]
        self.assertAlmostEqual(gap.value, 4000 * (mean(a) - mean(b)))
        self.assertAlmostEqual(gap.high-gap.value, 4000*z*sqrt(variance(a)/len(a)+variance(b)/len(b)))
        self.assertLess(gap.low, 0)
        self.assertGreater(gap.high, 0)

    def test_02_increment_not_group_level(self):
        rows, gaps, _, _ = compare(exp, "women", "history", "buyers", BASIC)
        def rate(arm, flag):
            return mean(int(d["conversion"]) for d in self.data
                        if d["segment"] == arm and d["womens"] == flag)
        lift = [rate("Womens E-Mail", i) - rate("No E-Mail", i) for i in ("1", "0")]
        self.assertAlmostEqual(gaps[0]["estimate"].value, 10000 * (lift[0] - lift[1]))
        self.assertGreater(gaps[0]["estimate"].low, 0)
        self.assertEqual(rows[0]["name"], "买过女装")
        self.assertLess(compare(exp, "women", "history", "profit", BASIC)[1][0]["estimate"].low, 0)

    def test_03_funnel_all_splits(self):
        for key in ["men", "women"]:
            for split in ["all", "history", "channel", "newbie"]:
                rows, _, _, _ = compare(exp, key, split, "buyers", BASIC)
                self.assertEqual(sum(r["base"].n for r in rows), 21306)
                for r in rows:
                    self.assertAlmostEqual(r["traffic"]+r["conversion"], r["buyers"].value)
                    a, b = r["test"], r["base"]
                    self.assertAlmostEqual(r["conversion"], (a.visit_rate+b.visit_rate) * 5000 *
                                           (a.conversion_given_visit-b.conversion_given_visit))

    def test_04_scenario_and_stop(self):
        s = parse_scenario("发2万封，每封0.18美元，毛利率改为35%", BASIC)
        self.assertEqual(s, Scenario(20000, .18, .35))
        self.assertEqual(parse_scenario("五千封，成本调到0.18，毛利率只有25%", BASIC),
                         Scenario(5000, .18, .25))
        r = run_agent(exp, "单封成本涨到0.18美元呢", Plan(), BASIC)
        self.assertIn("−$102.35", markdown(r, exp))
        self.assertIn("检验同品类历史分群", r["trace"])
        r = run_agent(exp, "每封成本1美元", Plan(), BASIC)
        self.assertIn("暂停", r["title"])
        self.assertNotIn("检验同品类历史分群", r["trace"])

    def test_05_fixed_questions(self):
        for text, expected in QUESTIONS:
            with self.subTest(question=text):
                self.assertEqual(local_plan(text, Plan()), expected)

    def test_06_follow_up_web(self):
        first = self.http.post("/api/analyze", json={"question": "女装按渠道比较贡献"}).get_json()
        follow = self.http.post("/api/analyze", json={
            "plan": first["plan"], "scenario": first["scenario"], "question": "每封0.18美元呢？"})
        self.assertEqual(follow.status_code, 200)
        self.assertEqual(follow.json["plan"], first["plan"])
        self.assertEqual(follow.json["scenario"]["cost"], .18)
        self.assertIn("多渠道", follow.json["markdown"])
        self.assertIn("GROUP BY", follow.json["html"])
        self.assertEqual(self.http.get("/").status_code, 200)

    def test_07_reject_unsupported(self):
        for payload in [{"question": q} for q in ["退货率呢", "每封0.5元", "总成本500美元发1万封",
                         "毛利率120%", "单价-1", "每封0.1美元和每封0.2美元", "毛利率40",
                         "模型覆盖25%和30%哪个更好", "发2万封，成本提高0.15", "发五十万封"]] + [
                {"plan": {"action": "sql"}}, {"scenario": {"volume": 0}}, {"scenario": {"cost": True}}]:
            with self.subTest(payload=payload):
                self.assertEqual(self.http.post("/api/analyze", json=payload).status_code, 400)
        with patch.object(exp, "srm", .0001):
            self.assertRaises(ValueError, run_agent, exp, "女装邮件值得发吗", Plan(), BASIC)

    @patch.dict("os.environ", {"GLM_API_KEY": "simulated"})
    @patch("planner.requests.post")
    def test_08_glm_contract_mock_only(self, post):
        args = {"mail":"women", "split":"channel", "goal":"profit"}
        tool = {"function":{"name":"audience", "arguments":json.dumps(args)}}
        reply = Mock(status_code=200)
        reply.json.return_value = {"choices":[{"message":{"tool_calls":[tool]}}]}
        post.return_value = reply
        q = "女装按渠道比较贡献"
        expected = Plan("audience", **args)
        self.assertEqual(route(q, Plan(), True), (expected, MODEL))
        request = post.call_args.kwargs["json"]["messages"][1]["content"]
        self.assertEqual(json.loads(request), {"question": q, "previous": asdict(Plan())})
        tool["function"]["arguments"] = json.dumps({**args, "sql": "custom query"})
        self.assertIn("本地", route(q, Plan(), True)[1])
        reply.status_code = 429
        reply.headers = {"Content-Type":"application/json"}
        reply.json.return_value = {"error":{"code":1305}}
        plan, mode = route(q, Plan(), True)
        self.assertEqual(plan, expected)
        self.assertIn("429 / 1305", mode)
        post.reset_mock()
        self.assertEqual(route("退款率", Plan(), True)[0].action, "clarify")
        post.assert_not_called()

    def test_09_reproduce_holdout(self):
        from targeting import evaluate_policy
        _, _, gap, n, k, overlap = evaluate_policy(exp.path, exp.digest)
        self.assertEqual((n, k), (8538, 2561))
        self.assertTrue(0 < overlap < k)
        self.assertAlmostEqual(gap.value, -3.70, places=2)
        self.assertAlmostEqual(gap.low, -10.58, places=2)
        self.assertAlmostEqual(gap.high, 3.25, places=2)

    def test_10_scenario_audit(self):
        from audit_questions import audit
        for _, question, passed, expected, actual, params, found in audit():
            with self.subTest(question=question):
                self.assertTrue(passed, (expected, actual, params, found))


if __name__ == "__main__":
    main()
