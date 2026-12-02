"""用逐题冻结结果独立验收 E 组，并与原五组配对合表。"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import subprocess

from five62_report import bootstrap
from timeguard.common import digest, read_json, read_jsonl, write_json


def audit_requests(root, ids):
    evidence = {}
    owners = {}
    for q in ids:
        item = read_json(root/"inputs"/(q+".json"))
        current = item["body"]
        evidence[q] = current["messages"][-1]["content"].partition("\nEvidence:\n")[2] if current else ""
        gen = read_json(root/"E"/q/"生成.json")
        if gen.get("calculation"):
            evidence[q] += "\n" + gen["calculation"]
        for path in (root/"E"/q).glob("*.json"):
            row = read_json(path)
            if not isinstance(row.get("response"),dict):
                continue
            rid = row["response"]["id"]
            if rid in owners:
                raise ValueError("多个实验位置引用同一新增回包")
            owners[rid] = q
    command = ["docker","exec","-i","timeguard_ljh-ragflow-cpu-1","python","-c",
               "import sys,json; from common.token_utils import num_tokens_from_string as n; "
               "print(json.dumps({k:n(v) if v else 0 for k,v in json.load(sys.stdin).items()}))"]
    counts = json.loads(subprocess.check_output(command,input=json.dumps(evidence).encode()))
    if set(counts)!=set(ids) or max(counts.values())>8000:
        raise ValueError("证据 token 边界核验失败")
    audit = read_jsonl(root/"bridge-audit.jsonl")
    times, used, confirmed = [], Counter(), set()
    for a in audit:
        rid = a["request_id"]
        if rid not in owners:
            continue
        if rid in confirmed or not a["success"] or a["actual_model"] != "gpt-6.2-sol":
            raise ValueError("模型桥回包身份不符")
        confirmed.add(rid)
        start = datetime.fromisoformat(a["timestamp_utc"]).timestamp()
        times.extend([(start,1,owners[rid]),(start+a["elapsed_seconds"],-1,owners[rid])])
        used[a["reasoning_effort"]+"请求"] += 1
        usage = a.get("usage") or {}
        for key in ("inputTokens","outputTokens","cachedInputTokens","reasoningOutputTokens"):
            if isinstance(usage.get(key),int):
                used[key] += usage[key]
        if not usage:
            used["用量未知"] += 1
    if set(owners)!=confirmed:
        raise ValueError("部分正式回包没有模型桥审计")
    active,peak = Counter(),0
    for _,difference,q in sorted(times):
        active[q] += difference
        peak=max(peak,sum(n>0 for n in active.values()))
    if peak>50:
        raise ValueError("实测模型在途题号超出上限")
    return {"逐题证据token":counts,"最大证据token":max(counts.values()),"实测模型在途不同题号峰值":peak,
            "正式回包":dict(used),"其他桥记录数":len(audit)-len(confirmed)}


def report(root, source, gold):
    inputs = read_json(root/"inputs.json")
    old = read_json(source/"positions.json")
    base = {(r["id"],r["arm"]):r for r in old}
    assert len(base) == len(old) == 750
    types = {r["id"]:r["question_type"] for r in read_jsonl(gold)}
    merged = list(old)
    cuts = defaultdict(list)
    states, errors = Counter(), Counter()
    changes = {"救回":[],"退步":[]}
    retries = recoveries = 0
    for q, identity in sorted(inputs.items()):
        e = read_json(root/"E"/q/"结果.json")
        packet = read_json(root/"inputs"/(q+".json"))
        assert e["id"] == q and e["输入指纹"] == identity == digest(packet)
        d = base[q,"D"]
        if e["status"] != "计算重答":
            assert e["answer_sha256"] == digest(packet["answer"])
            assert all(e[k] == d[k] for k in ("answer_correct","citation_support","joint"))
        else:
            g = read_json(root/"E"/q/"裁判.json")
            assert all(e[k] == g[k] for k in ("answer_correct","citation_support"))
        delta = int(e["joint"])-int(d["joint"])
        if delta:
            changes["救回" if delta>0 else "退步"].append(q)
        cuts["全量"].append(q)
        cuts[types[q]].append(q)
        states[e["status"]] += 1
        retries += e["attempt"] > 1
        recoveries += e["attempt"] > 1 and e["status"] == "计算重答"
        errors.update(err.splitlines()[0] for err in e["errors"])
        item = {"id":q,"arm":"E",**{k:e[k] for k in ("answer_correct","citation_support","joint")}}
        base[q,"E"] = item
        merged.append(item)
    assert len(inputs) == 150 and len(merged) == len(base) == 900
    matrix = {}
    for name, ids in cuts.items():
        counts = {arm:{m:sum(base[q,arm][m] is True for q in ids) for m in ("answer_correct","citation_support","joint")}
                  for arm in "RABCDE"}
        deltas = [int(base[q,"E"]["joint"])-int(base[q,"D"]["joint"]) for q in ids]
        matrix[name] = {"题数":len(ids),"各组":counts,"E减D净增题数":sum(deltas),"配对95%区间_百分点":bootstrap(deltas)}
    summary = {"位置数":len(merged),"人工盲审":"按用户决定跳过","分层":matrix,"计算分支":dict(states),
               "修正题数":retries,"修正后重答题数":recoveries,"核验拦截":dict(errors),"逐题变化":changes,
               "模型与证据核验":audit_requests(root,inputs)}
    write_json(root/"arm_e_summary.json",summary)
    write_json(root/"six_arm_positions.json",merged)
    return summary


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("root","source","gold"):
        p.add_argument(arg,type=Path)
    opt=p.parse_args()
    print(report(opt.root,opt.source,opt.gold)["分层"]["全量"])
