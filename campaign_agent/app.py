"""本地交互入口。运行 python app.py --open，在浏览器里进行情景分析。"""
import argparse
from dataclasses import asdict
import os
from threading import Timer
from urllib.request import build_opener, ProxyHandler
import webbrowser

from flask import Flask, jsonify, render_template, request
from werkzeug.serving import make_server

from adviser import SOURCE, markdown, run_agent
from metrics import Experiment, GOAL, LABEL, SPLIT, Scenario, COVERAGES
from planner import Plan

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=16384, TRUSTED_HOSTS=["127.0.0.1", "localhost"])
experiment = Experiment()


@app.get("/health")
def health():
    return "hillstrom-agent:" + experiment.digest


def response_data(report):
    return dict(
        html=render_template("report.html", r=report, exp=experiment, source=SOURCE),
        plan=asdict(report["plan"]), scenario=asdict(report["scenario"]),
        markdown=markdown(report, experiment),
    )


@app.get("/")
def index():
    report = run_agent(experiment, "", Plan(), Scenario(), explicit=Plan())
    return render_template("index.html", initial=response_data(report), exp=experiment,
                           configured=bool(os.getenv("GLM_API_KEY")), labels=LABEL,
                           splits=SPLIT, goals=GOAL, coverages=COVERAGES)


@app.post("/api/analyze")
def analyze():
    data = request.get_json()
    try:
        if not isinstance(data, dict):
            raise ValueError("请发送分析问题或选择分析任务。")
        plan = Plan(**data.get("plan", {}))
        params = data.get("scenario", {})
        if any(type(value) not in (float, int) for value in params.values()):
            raise ValueError("投放参数需填写数字。")
        scenario = Scenario(**params)
        question = data.get("question", "")
        if not isinstance(question, str) or len(question) > 300:
            raise ValueError("请输入 300 字以内的运营问题。")
        question = question.strip()
        report = run_agent(experiment, question, plan, scenario, data.get("glm") is True,
                           explicit=None if question else plan)
        return jsonify(response_data(report))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except (AttributeError, TypeError):
        return jsonify(error="请检查分析条件。"), 400


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.open and args.port:
        url = f"http://127.0.0.1:{args.port}"
        try:
            with build_opener(ProxyHandler({})).open(url + "/health", timeout=1) as response:
                if response.read(100).decode("ascii", "ignore") == health():
                    webbrowser.open(url)
                    raise SystemExit(0)
        except OSError:
            pass
    server = make_server("127.0.0.1", args.port, app, threaded=True)
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"投放分析台  {url}", flush=True)
    if args.open:
        Timer(0.4, webbrowser.open, args=(url,)).start()
    server.serve_forever()
