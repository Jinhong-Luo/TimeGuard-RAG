"""从本批逐题答案、裁判和模型桥审计重算验收、配对差异与分账。"""
import argparse
import json
from pathlib import Path
from random import Random
import statistics
import subprocess

from five62_bridge import CONFIG as C
from timeguard.common import digest, read_json, read_jsonl, write_json

PAIRS = ("DR", "AR", "BA", "CA", "DB", "DC")


def freeze_inputs(root):
    from five62_outcomes import AUDIT, JUDGE_EXTRA
    from timeguard.evals import judge
    from timeguard.evidence.fact_selection import PROMPT
    from timeguard.research.live_finance import FEEDBACK
    from timeguard.research.note_review import FINAL_DEFINITIONS
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    files = ["configs/financebench-five62.json", C["question_schedule"], "model_bridge/codex_bridge.py",
             "data/financebench/queries.jsonl", "data/financebench/gold.jsonl"]
    return {"code": sha, "setup": read_json(root / "setup.json")["freeze"], "config": digest(C),
            "files": {f: digest(Path(f).read_bytes()) for f in files}, "prompts": digest([
                AUDIT, FEEDBACK, PROMPT, FINAL_DEFINITIONS, judge.INSTRUCTIONS.removesuffix(JUDGE_EXTRA) + JUDGE_EXTRA,
                judge.SCHEMA])}


def read_positions(root):
    audit = read_jsonl(root / "bridge-audit.jsonl")
    by_id = {r["request_id"]: r for r in audit}
    by_client = {r["audit_id"]: r for r in audit if r.get("audit_id")}
    positions = {}
    for path in sorted(root.glob("generation/*/results.jsonl")):
        with path.open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["status"] != "ok":
                    continue
                ident, prefix = row["id"], row["prefix"]
                trace = row["native_trace"]
                folder = root / "branches" / ident / prefix
                branch = read_json(folder / "outcomes.json")
                if branch["prefix_hash"] != digest(row):
                    raise ValueError("终答分支的前缀指纹不符")
                actions = branch["actions"]
                nodes = [e["node"] for e in trace["events"] if e["kind"] == "graph_node"]
                calls = [e for e in trace["events"] if e["kind"] == "bridge_request"]
                native_cost = []
                for e in calls:
                    match = by_client.get(e.get("audit_id")) or by_id.get(e.get("request_id"))
                    if match and match["success"] and (match["actual_model"], match["reasoning_effort"]) != (
                            C["model"], C["generation_effort"]):
                        raise ValueError("研究阶段回包模型与配置不符")
                    if not match and e.get("http_status") == 200:
                        raise ValueError("成功响应缺少桥端记录")
                    native_cost.append(match)
                layers = trace["evidence_layers"]["answers"]
                answer_layer = layers[0] if layers else {}
                enh = answer_layer.get("enhancement", {})
                for arm, ref in branch["outcomes"].items():
                    if (ident, arm) in positions:
                        raise ValueError("五组正式位置重复")
                    grading = root / "judging" / ident
                    pointer = read_json(grading / (arm + ".json"))
                    judge = read_json(grading / pointer["judge"])
                    answer = row["answer"] if ref.get("from_prefix") else ref["answer"]
                    if digest(answer) != pointer["answer_sha256"]:
                        raise ValueError("评分指向了不同作答")
                    if judge["judge_status"] == "ok":
                        meta = judge["bridge_metadata"]
                        if (meta["actual_model"], meta["reasoning_effort"]) != (C["model"], C["judge_effort"]):
                            raise ValueError("裁判身份错误")
                    route = C["arms"][arm]
                    calls_arm = list(native_cost)
                    shared_model_time = pdf_model_time = recheck_time = 0
                    for label in ("draft-audit", "search-select", "search-answer", "pdf-audit", "pdf-answer"):
                        uses = (route["pdf"] or label in ("search-select", "search-answer") or
                                (label == "draft-audit" and actions.get("shared_audit")))
                        request = folder / (label + ".json")
                        if uses and request.exists():
                            completed = read_json(request)
                            response = completed["response"]
                            shared = label.startswith("search-") or (label == "draft-audit" and actions.get("shared_audit"))
                            if shared:
                                shared_model_time += completed["seconds"]
                            else:
                                pdf_model_time += completed["seconds"]
                            record = by_id[response["id"]]
                            if record["actual_model"] != C["model"] or record["reasoning_effort"] != C["generation_effort"]:
                                raise ValueError("分支调用身份错误")
                            calls_arm.append(record)
                    usage = [r.get("usage") for r in calls_arm if r and r.get("usage")]
                    judge_usage = judge.get("usage") or {}
                    cost = {"input": sum(u["inputTokens"] for u in usage), "output": sum(u["outputTokens"] for u in usage),
                            "unknown": len(calls_arm) - len(usage), "requests": len(calls_arm),
                            "judge_input": judge_usage.get("prompt_tokens"), "judge_output": judge_usage.get("completion_tokens"),
                            "judge_seconds": judge["elapsed_seconds"], "judge_signature": pointer["signature"]}
                    # 草稿补搜后用于决定是否读页的二次审查只计入 PDF 分支。
                    recheck_path = folder / "pdf-audit.json"
                    if actions.get("shared_audit") and recheck_path.is_file():
                        recheck_time = read_json(recheck_path)["seconds"]
                    shared_seconds = max(actions.get("shared_seconds", 0) - recheck_time, shared_model_time)
                    seconds = row["elapsed_seconds"] + shared_seconds
                    if route["pdf"]:
                        seconds += max(actions.get("pdf_seconds", 0) + recheck_time, pdf_model_time)
                    value = {"id": ident, "arm": arm, "split": row["split"], "pilot": ident in C["pilot"],
                             "answer_correct": judge["answer_correct"], "citation_support": judge["citation_support"],
                             "joint": judge["answer_correct"] is True and judge["citation_support"] is True,
                             "answer_status": row.get("answer_status") if ref.get("from_prefix") else ref["answer_status"],
                             "search": enh.get("supplement_calls", 0) + actions["draft_search"],
                             "pdf_trigger": route["pdf"] and actions["pdf_trigger"],
                             "pdf_pages": [[p["文件"], p["物理页"]] for p in branch.get("pages", [])] if route["pdf"] else [],
                             "pages": actions["delivered_pages"] if route["pdf"] else 0, "seconds": seconds, **cost}
                    if row.get("retained_graph_error"):
                        value["retained_graph_error"] = row["retained_graph_error"]
                        if answer == row["answer"]:
                            value["answer_status"] = "upstream_error"
                    if value["search"] > int(route["selection"]) or (prefix == "R" and ("plan" in trace or enh)):
                        raise ValueError("有位置跨越项目开关或补搜预算")
                    if prefix == "R" and "rag_agent" not in nodes:
                        raise ValueError("上游未进入原生研究图")
                    if prefix in "AB" and row.get("answer_status") == "completed" and "calculation" not in enh:
                        raise ValueError("项目组缺少公共计算核验记录")
                    positions[ident, arm] = value
    return positions


def bootstrap(values):
    rng = Random(620150)
    sample = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(4000))
    return [round(100 * sample[i], 2) for i in (99, 3899)]


def summary(rows):
    ids = sorted({i for i, _ in rows})
    arms, pairs = {}, {}
    for arm in C["arms"]:
        vals = [rows[i, arm] for i in ids]
        times = sorted(v["seconds"] for v in vals)
        judge_times = sorted(v["judge_seconds"] for v in vals)
        p95 = (95 * len(vals) + 99) // 100 - 1
        arms[arm] = {"题数": len(vals), "联合达标": sum(v["joint"] for v in vals),
                     "答对": sum(v["answer_correct"] is True for v in vals),
                     "引用支持": sum(v["citation_support"] is True for v in vals),
                     "澄清": sum(v.get("answer_status") == "clarification" for v in vals),
                     "原生无证据且未重答": sum(v.get("answer_status") == "no_evidence" for v in vals),
                     "答案未知": sum(v["answer_correct"] is None for v in vals),
                     "引用未知": sum(v["citation_support"] is None for v in vals),
                     "耗时中位秒": round(statistics.median(times), 2),
                     "耗时P95秒": round(times[p95], 2),
                     "裁判耗时中位秒": round(statistics.median(judge_times), 2),
                     "裁判耗时P95秒": round(judge_times[p95], 2),
                     "回读成功题": sum(v["pages"] > 0 for v in vals),
                     **{k: sum(v[k] or 0 for v in vals) for k in
                        ("search", "pdf_trigger", "pages", "input", "output", "unknown", "judge_input", "judge_output")}}
    for pair in PAIRS:
        x, y = pair
        metrics = {}
        for metric in ("joint", "answer_correct"):
            diffs = [int(rows[i, x][metric] is True) - int(rows[i, y][metric] is True) for i in ids]
            metrics[metric] = {"救回": diffs.count(1), "退步": diffs.count(-1), "净增": sum(diffs),
                               "百分点区间": bootstrap(diffs)}
            if metric == "answer_correct":
                for old, new, name in ((False, True, "错到对"), (True, False, "对到错"),
                                       (None, True, "未知到对"), (True, None, "对到未知")):
                    metrics[metric][name] = sum(rows[i, y][metric] is old and rows[i, x][metric] is new for i in ids)
        pairs[pair] = metrics
    interaction, combinations = [], {}
    for i in ids:
        a, b, c, d = (int(rows[i, arm]["joint"]) for arm in "ABCD")
        change = (d - c) - (b - a)
        interaction.append(change)
        pattern = f"{a}{b}{c}{d}"
        group = combinations.setdefault(pattern, {"每题贡献": change, "题号": []})
        group["题号"].append(i)
    return {"各组": arms, "配对": pairs, "交互": {"题数差": sum(interaction), "百分点区间": bootstrap(interaction),
             "按四组达标组合": combinations}}


def physical_cost(root):
    records = read_jsonl(root / "bridge-audit.jsonl")
    result = {}
    for effort, name in ((C["generation_effort"], "作答与连通探测"), (C["judge_effort"], "评分与连通探测")):
        items = [r for r in records if r["requested_effort"] == effort]
        usage = [r["usage"] for r in items if r.get("usage")]
        result[name] = {"桥已结束请求": len(items), "成功": sum(r["success"] for r in items),
                        "用量未知": len(items) - len(usage), "输入token": sum(u["inputTokens"] for u in usage),
                        "输出token": sum(u["outputTokens"] for u in usage)}
    return result


def compare_pdf_routes(rows):
    groups = {}
    for ident in sorted({i for i, _ in rows}):
        c, d = rows[ident, "C"], rows[ident, "D"]
        cp, dp = c.get("pdf_pages", []), d.get("pdf_pages", [])
        if cp and dp:
            route = "送达相同原页" if cp == dp else "送达不同原页"
        elif cp:
            route = "仅 C 送达原页"
        elif dp:
            route = "仅 D 送达原页"
        else:
            route = "两组均未送达原页"
        totals = groups.setdefault(route, {"题数": 0, "救回": 0, "退步": 0})
        totals["题数"] += 1
        totals["救回"] += d["joint"] and not c["joint"]
        totals["退步"] += c["joint"] and not d["joint"]
    return groups


def publish(root, rows, results):
    # 可公开的变化表只存题号、开关动作和判断，不包含模型输入、财报正文或参考答案。
    from timeguard.common import write_jsonl
    ids = sorted({i for i, _ in rows})
    changes = []
    for i in ids:
        for pair in PAIRS:
            x, y = (rows[i, a] for a in pair)
            changes.append({"题号": i, "历史集合": x["split"], "验收": x["pilot"], "比较": pair,
                            "联合变化": int(x["joint"]) - int(y["joint"]),
                            "答案原判": y["answer_correct"], "答案新判": x["answer_correct"],
                            "引用原判": y["citation_support"], "引用新判": x["citation_support"],
                            "补搜变化": x["search"] - y["search"], "送达页变化": x["pages"] - y["pages"]})
    write_jsonl(root / "逐题变化.jsonl", changes)
    report = ["# FinanceBench 五组配对实验", "",
              "150 道公开题使用同一版 84 份财报索引。生成使用 gpt-6.2-sol / low，独立评分使用同模型 medium。",
              "以下是模型裁判结果。未知保留在分母中。人工复核单列，当前已登记 0 份人工判定。", ""]
    for name, section in results.items():
        if name == "实际桥接用量":
            continue
        report.extend(["## " + {"test": "历史跨公司保留子集", "dev": "历史开发子集", "tune": "历史调优子集"}.get(name, name),
                       "", "| 组别 | 题数 | 答对且引用支持 | 答对 | 引用支持 | 答案未知 | 引用未知 | 澄清 | 原生无证据且未重答 |",
                       "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for arm, data in section["各组"].items():
            report.append("| " + " | ".join(map(str, [arm, *[data[k] for k in
                          ("题数", "联合达标", "答对", "引用支持", "答案未知", "引用未知", "澄清", "原生无证据且未重答")]])) + " |")
        report.extend(["", "| 配对 | 联合救回 | 联合退步 | 净增 | 95% 配对区间（百分点）| 错到对 | 对到错 |",
                       "| --- | ---: | ---: | ---: | --- | ---: | ---: |"])
        for pair, stat in section["配对"].items():
            j, a = stat["joint"], stat["answer_correct"]
            report.append(f"| {pair[0]}−{pair[1]} | {j['救回']} | {j['退步']} | {j['净增']} | "
                          f"{j['百分点区间']} | {a['错到对']} | {a['对到错']} |")
        delta = section["交互"]
        report.extend(["", f"交互 (D−C)−(B−A) 为 {delta['题数差']} 题，配对区间为 {delta['百分点区间']} 个百分点。", ""])
        if name == "全部":
            patterns = delta["按四组达标组合"]
            overlap = len(patterns.get("0111", {}).get("题号", []))
            joint_only = len(patterns.get("0001", {}).get("题号", []))
            report.extend([f"A 未达标的题中，有 {overlap} 题在 B、C、D 均达标，两个单开策略都救回了同一题。"
                           f"另有 {joint_only} 题仅 D 达标。其余组合也逐题计入交互差。", "",
                           "| A | B | C | D | 题数 | 交互贡献（题） |", "| --- | --- | --- | --- | ---: | ---: |"])
            for pattern, group in sorted(patterns.items()):
                n = len(group["题号"])
                flags = " | ".join("达标" if bit == "1" else "未达标" for bit in pattern)
                report.append(f"| {flags} | {n} | {n * group['每题贡献']} |")
            report.append("")
            report.extend(["### D 与 C 的原页定位", "",
                           "| 回读结果 | 题数 | D 相比 C 救回 | D 相比 C 退步 |",
                           "| --- | ---: | ---: | ---: |"])
            for route, numbers in sorted(compare_pdf_routes(rows).items()):
                report.append(f"| {route} | {numbers['题数']} | {numbers['救回']} | {numbers['退步']} |")
            report.append("")
    report.extend(["## 各策略作答和裁判成本", "",
                   "按各策略单独运行时可归属的请求统计。共享前缀和复用评分在各自策略中均体现。"
                   "输入与输出仅累加已知用量，缺少回执的请求单列。耗时单位为秒，P95 采用最近秩。",
                   "", "| 组 | 补搜 | PDF 触发 | 送达题 | 送达页 | 作答输入 | 作答输出 | 用量未知请求 | 作答中位秒 | 作答P95秒 |",
                   "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for arm, data in results["全部"]["各组"].items():
        report.append("| " + " | ".join(map(str, [arm, *[data[k] for k in (
            "search", "pdf_trigger", "回读成功题", "pages", "input", "output", "unknown", "耗时中位秒",
            "耗时P95秒")]])) + " |")
    report.extend(["", "| 组 | 裁判输入 | 裁判输出 | 裁判中位秒 | 裁判P95秒 |",
                   "| --- | ---: | ---: | ---: | ---: |"])
    for arm, data in results["全部"]["各组"].items():
        report.append("| " + " | ".join(map(str, [arm, *[data[k] for k in (
            "judge_input", "judge_output", "裁判耗时中位秒", "裁判耗时P95秒")]])) + " |")
    report.extend(["", "## 实际桥接用量", "", "本批桥全部已结束请求按实际执行一次计入，含开跑连通探测和传输故障。"])
    for phase, values in results["实际桥接用量"].items():
        report.append(f"\n{phase}共 {values['桥已结束请求']} 次，输入 {values['输入token']}，输出 "
                      f"{values['输出token']}，用量未知 {values['用量未知']} 次。")
    report.extend(["", "以上区间按题号配对重采样 4000 次。联合救回与退步按是否达标计数，"
                   "答案错到对与对到错只统计两端均有明确判断的题。跨公司子集来自这套公开回归题，"
                   "对新公司的泛化仍需独立未见语料检验。"])
    (root / "实验报告.md").write_text("\n".join(report) + "\n", encoding="utf8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--accept-pilot", action="store_true")
    args = p.parse_args()
    rows = read_positions(args.root)
    ids = set(C["pilot"]) if args.accept_pilot else {r[2] for r in read_json(C["question_schedule"])["TimeGuard-RAG"]["答题及评分位置"]}
    if set(rows) != {(i, a) for i in ids for a in C["arms"]}:
        raise ValueError("逐题位置不完整")
    for ident in ids:
        for draft_arm, pdf_arm in (("A", "C"), ("B", "D")):
            draft, pdf = rows[ident, draft_arm], rows[ident, pdf_arm]
            if not pdf["pages"] and pdf["judge_signature"] != draft["judge_signature"]:
                raise ValueError("未送达新页的两臂评分指纹不一致：" + ident)
    if args.accept_pilot:
        if not any(v["answer_status"] == "clarification" for v in rows.values()):
            raise ValueError("未验证公司不明时的澄清路径")
        freeze = {"identity": freeze_inputs(args.root), "positions": sorted(f"{i}-{a}" for i, a in rows),
                  "supplement_positions": sum(v["search"] for v in rows.values()),
                  "pdf_delivered_positions": sum(v["pages"] > 0 for v in rows.values())}
        write_json(args.root / "pilot-accepted.json", freeze)
        return
    write_json(args.root / "positions.json", list(rows.values()))
    results = {"全部": summary(rows), "剔除验收题": summary({k:v for k,v in rows.items() if not v["pilot"]})}
    for split in ("tune", "dev", "test"):
        results[split] = summary({k:v for k,v in rows.items() if v["split"] == split})
    results["实际桥接用量"] = physical_cost(args.root)
    write_json(args.root / "summary.json", results)
    publish(args.root, rows, results)


if __name__ == "__main__":
    main()
