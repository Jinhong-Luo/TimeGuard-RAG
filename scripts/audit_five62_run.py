"""用容器内原生分词器逐份核验证据预算，并按时间戳重建实际并发峰值。"""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import subprocess

from five62_bridge import CONFIG
from timeguard.common import digest, read_json, read_jsonl, write_json
from timeguard.evals.baselines.native_baseline import CONTAINER


def peak(intervals):
    events = sorted((t, change, key) for key, start, seconds in intervals if seconds > 0
                    for t, change in ((start, 1), (start + seconds, -1)))
    active = Counter()
    maximum = 0
    for _, change, key in events:
        active[key] += change
        if not active[key]:
            del active[key]
        maximum = max(maximum, len(active))
    return maximum


def audit(root):
    inputs, intervals, no_clock = {}, [], []
    links = {v["audit_id"]: v for v in read_jsonl(root / "bridge-audit.jsonl") if v.get("audit_id")}
    def evidence(key, body):
        messages = body["messages"]
        _, sep, text = messages[-1]["content"].partition("\nEvidence:\n")
        if not sep:
            raise ValueError("终答请求缺少证据边界：" + key)
        inputs[key] = text
    unidentified = Counter()
    original_errors = {}
    native = {prefix: {"成功研究前缀": 0, "到过节点的题数": Counter(), "调用过工具的题数": Counter(),
                       "进入第二轮或以后研究的题数": 0, "检索事件": 0,
                       "桥请求按节点及HTTP状态": {}} for prefix in "RAB"}
    for p in sorted(root.glob("generation/*/results.jsonl")):
        with p.open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                pos = row["position"]
                if row.get("retained_graph_error"):
                    source = row["retained_graph_error"]
                    if original_errors.get((pos, source["source"])) != source["sha256"]:
                        raise ValueError("保留的上游终态错误与原轨迹不符")
                elif row["status"] != "ok":
                    original_errors[pos, str(p.relative_to(root))] = digest(row)
                counts_for_prefix = native[row["prefix"]]
                if row["status"] == "ok":
                    if row.get("retained_graph_error"):
                        counts_for_prefix["实际交付上游错误文本"] = counts_for_prefix.get("实际交付上游错误文本", 0) + 1
                    else:
                        counts_for_prefix["成功研究前缀"] += 1
                    trace = row["native_trace"]
                    counts_for_prefix["到过节点的题数"].update({e["node"] for e in trace["events"]
                                                       if e["kind"] == "graph_node"})
                    counts_for_prefix["调用过工具的题数"].update({e["name"] for e in trace["events"]
                                                       if e["kind"] == "agent_tool"})
                    counts_for_prefix["进入第二轮或以后研究的题数"] += any(
                        e["kind"] == "graph_node" and e["node"] == "rag_agent" and (e.get("round") or 0) >= 1
                        for e in trace["events"])
                    counts_for_prefix["检索事件"] += len(trace["evidence_layers"]["retrievals"])
                if row.get("retained_graph_error"):
                    pass
                elif row.get("started_at"):
                    intervals.append((row["id"], datetime.fromisoformat(row["started_at"]).timestamp(), row["elapsed_seconds"]))
                else:
                    no_clock.append(pos)
                for event in row["native_trace"]["events"]:
                    if event["kind"] != "bridge_request":
                        continue
                    if row["status"] == "ok":
                        node = event.get("node") or "图节点外"
                        code = str(event["http_status"]) if event.get("http_status") is not None else "无HTTP状态"
                        counts_for_prefix["桥请求按节点及HTTP状态"].setdefault(node, Counter())[code] += 1
                    if row.get("retained_graph_error"):
                        continue
                    rid = event.get("audit_id")
                    if rid and rid not in links:
                        unidentified["发包后尚无桥端结束记录"] += 1
                    if not rid and not event.get("request_id"):
                        unidentified["验收期间上游提前取消且无返回编号"] += 1
                if row.get("retained_graph_error"):
                    continue
                for node, layer in enumerate(row["native_trace"]["evidence_layers"]["answers"]):
                    for n, req in enumerate(layer["requests"]):
                        if req["status"] == 200:
                            evidence(f"{p.parent.name}/{pos}/{node}/{n}", req["body"])
    for label in ("search-answer", "pdf-answer"):
        for p in root.glob("branches/*/*/" + label + "-request.json"):
            if (p.parent / (label + ".json")).is_file():
                evidence(str(p.relative_to(root)), read_json(p))
    program = ("import json,sys; from common.token_utils import num_tokens_from_string as count; "
               "print(json.dumps({k:count(v) for k,v in json.load(sys.stdin).items()}))")
    result = subprocess.run(["docker", "exec", "-i", "-w", "/ragflow", CONTAINER, "python", "-c", program],
                            input=json.dumps(inputs), capture_output=True, text=True, check=True)
    counts = json.loads(result.stdout)
    audit_rows = read_jsonl(root / "bridge-audit.jsonl")
    identity = read_json(root / "pilot-accepted.json")["identity"]
    frozen = {"生成代码": identity["code"], "上游代码": identity["setup"]["upstream"],
              "CLI": identity["setup"]["cli"], "配置": identity["config"], "提示词": identity["prompts"],
              "索引": identity["setup"]["index"], "输入文件": identity["files"],
              "上游文件": identity["setup"]["upstream_files"]}
    models = Counter()
    for record in audit_rows:
        if record["success"]:
            effort = record["requested_effort"]
            if ((record["actual_model"], record["reasoning_effort"]) != (CONFIG["model"], effort)
                    or effort not in (CONFIG["generation_effort"], CONFIG["judge_effort"])):
                raise ValueError("桥端成功回包的实际模型或强度不符合冻结配置")
            models[f'{record["actual_model"]} / {effort}'] += 1
    requests = [(r["request_id"], datetime.fromisoformat(r["timestamp_utc"]).timestamp(),
                 r["elapsed_seconds"]) for r in audit_rows]
    excess = {k: v for k, v in counts.items() if v > CONFIG["evidence_tokens"]}
    values = {"已测终答证据数": len(counts), "最大证据token": max(counts.values(), default=0),
              "超过预算": excess, "原生研究同时活跃不同题峰值": peak(intervals),
              "无起始时间戳的验收前缀": no_clock, "桥已受理且未结束请求峰值": peak(requests),
              "关联限制": dict(unidentified), "原生图执行": native, "冻结指纹": frozen,
              "实际成功回包": dict(models), "逐份证据token": counts}
    write_json(root / "运行核验.json", values)
    if excess:
        raise ValueError("实际终答材料超过冻结预算")
    return values


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    result = audit(parser.parse_args().root)
    print({k: v for k, v in result.items() if k not in ("逐份证据token", "无起始时间戳的验收前缀")})
