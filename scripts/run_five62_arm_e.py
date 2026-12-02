"""从锁定输入运行 E 组计算图，并使用冻结裁判单独评分。"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
import fcntl
import json
import os
from pathlib import Path
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from five62_outcomes import C, JUDGE_EXTRA, call
from replay_two_table_cases import evidence_tokens
from timeguard.common import digest, read_json, read_jsonl
from timeguard.evals import judge
from timeguard.evidence.arm_e_calculation import calculate, verify
from timeguard.research.financial_agent import Operand


PROMPT = """判断题目是否需要从财报数字按公式计算。定性判断、直接摘取已披露的数值均选 skip。
需要运算时选 calculate，并只从给定的 Evidence 取值。无证据的计算仍选 calculate，可提交空操作数。
metric 可选 growth、margin、ratio、percentage_point_change、period_sum、difference、average_turnover、
quick_ratio、quick_assets_ratio、average、cagr。前者减后者，增长率和 CAGR 依次为本期和基期。
周转率依次为分子、期初和期末余额。quick_ratio 依次为流动资产、存货、流动负债；
quick_assets_ratio 为速动资产各项，最后一项为流动负债。不能用这些算子的计算题填 unsupported。
每个操作数的 chunk_id 用实收段的数字 ID 字符串。quote 须逐字引用完整数值行，保留 PDF 布局空格。
行号不确定时填写 null。HTML 表引用由竖线分隔的完整数据行。PDF 年份为列时 row_label 填行名，年份为行时填指标列表头。
currency 用明示币种，只有美元符号而没有明确国家用 XXX。给出准确的 FY 或季度及数量级。"""
operand_props = {"chunk_id":{"type":"string"}, "line_number":{"type":["integer","null"]},
                 "quote":{"type":"string"},"number":{"type":"string"},"year":{"type":"integer"},
                 "period":{"type":"string","enum":["FY","Q1","Q2","Q3","Q4"]},"currency":{"type":"string"},
                 "scale":{"type":"string","enum":["ones","thousands","millions","billions"]},
                 "kind":{"type":"string","enum":["money","percentage"]},"row_label":{"type":"string"}}
SCHEMA = {"type":"object","additionalProperties":False,"required":["action","metric","operands"],
          "properties":{"action":{"type":"string","enum":["skip","calculate"]},"metric":{"type":"string"},
                        "operands":{"type":"array","items":{"type":"object","additionalProperties":False,
                        "properties":operand_props,"required":list(operand_props)}}}}


class State(TypedDict, total=False):
    choice: dict
    attempt: int
    errors: list
    calculation: str
    answer: str
    status: str


def atomic(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


def generate(row, folder, rt):
    def classify(state):
        attempt = state["attempt"] + 1
        text = row["body"]["messages"][-1]["content"] if row["body"] else row["question"]
        system = PROMPT
        if state["errors"]:
            system += "\n上次核验未通过。请依据原文修正一次。错误：" + state["errors"][-1]
        body = {"model":C["model"],"reasoning_effort":"low","stream":False,
                "messages":[{"role":"system","content":system},{"role":"user","content":text}],
                "response_format":{"type":"json_schema","json_schema":{"name":"financial_selection","strict":True,"schema":SCHEMA}}}
        response = call(folder, f"选择{attempt}", body, rt, "low")
        try:
            choice = json.loads(response["choices"][0]["message"]["content"])
        except (ValueError, TypeError):
            choice = {}
        return {"choice":choice,"attempt":attempt}

    def check(state):
        choice = state["choice"]
        if choice.get("action") == "skip" and not state["errors"]:
            return {"status":"非计算题复用"}
        try:
            if choice.get("action") != "calculate":
                raise ValueError("计算修正未给出可核验公式")
            ops = [Operand.model_validate(x) for x in choice["operands"]]
            for op in ops:
                verify(op, row["chunks"])
            result = calculate(choice["metric"], ops)
            note = choice["metric"] + "(" + ", ".join(f"{op.number} [ID:{op.chunk_id}]" for op in ops) + ") = " + result
            evidence_tokens(row["body"]["messages"][-1]["content"].partition("\nEvidence:\n")[2] + "\n" + note)
            return {"calculation":note,"status":"计算通过"}
        except (ValueError, KeyError, ArithmeticError, TypeError) as exc:
            return {"errors":[*state["errors"],str(exc)[:400]],"status":"核验回退" if state["attempt"]==2 else "待修正"}

    def finalize(state):
        body = deepcopy(row["body"])
        body["messages"][0]["content"] += "\n已用 Decimal 核验的算式和来源：" + state["calculation"]
        body["stream"] = False
        reply = call(folder, "终答", body, rt, "low")
        return {"answer":reply["choices"][0]["message"]["content"],"status":"计算重答"}

    graph = StateGraph(State)
    graph.add_node("classify_and_select", classify)
    graph.add_node("verify_and_calculate", check)
    graph.add_node("finalize_answer", finalize)
    graph.add_edge(START,"classify_and_select")
    graph.add_edge("classify_and_select","verify_and_calculate")
    graph.add_conditional_edges("verify_and_calculate", lambda s:
        {"计算通过":"finalize_answer","待修正":"classify_and_select"}.get(s["status"],END))
    graph.add_edge("finalize_answer",END)
    return graph.compile().invoke({"attempt":0,"errors":[]})


def run(args):
    ids = read_json(args.root/"inputs.json")
    scores = {r["id"]:r for r in read_json(args.source/"positions.json") if r["arm"]=="D"}
    gold = {r["id"]:r for r in read_jsonl(args.gold)}
    rt = read_json(args.root/"bridge.runtime.json")
    judge.MODEL, judge.EFFORT = C["model"], "medium"
    if not judge.INSTRUCTIONS.endswith(JUDGE_EXTRA):
        judge.INSTRUCTIONS += JUDGE_EXTRA
    def one(q):
        folder = args.root/"E"/q
        folder.mkdir(parents=True, exist_ok=True)
        row = read_json(args.root/"inputs"/(q+".json"))
        if digest(row) != ids[q]:
            raise ValueError("冻结输入指纹改变")
        done = folder/"结果.json"
        if done.exists():
            old = read_json(done)
            if old["输入指纹"] != ids[q] or old["id"] != q:
                raise ValueError("断点身份不符")
            return
        gen = folder/"生成.json"
        if not gen.exists():
            atomic(gen, generate(row, folder, rt))
        state = read_json(gen)
        answer = state.get("answer",row["answer"])
        if state["status"] == "计算重答":
            chunks = row["chunks"]
            refs = [chunks.get(str(n)) for n in range(max(map(int,chunks))+1)]
            obj = {"id":q,"status":"ok","answer_status":"completed","answer":answer,"reference":{"chunks":refs}}
            signature = digest([judge.build_request(gold[q], obj),ids[q]])
            grade = judge.judge_one(gold[q],obj,signature,rt["base_url"],rt["token"],480,
                                    lambda url,body,token,timeout:call(folder,"独立评分",body,rt,"medium"))
            if grade.get("judge_status") == "failed":
                raise RuntimeError("评分调用失败：" + str(grade.get("error",""))[:300])
            atomic(folder/"裁判.json",grade)
        else:
            grade = scores[q]
        atomic(done, {"id":q,"输入指纹":ids[q],"origin":row["origin"],"status":state["status"],
                      "attempt":state["attempt"],"errors":state["errors"],"answer_sha256":digest(answer),
                      "answer_correct":grade["answer_correct"],"citation_support":grade["citation_support"],
                      "joint":grade["answer_correct"] is True and grade["citation_support"] is True})
    failures = []
    selected = args.ids or sorted(ids)
    if len(selected) != len(set(selected)) or not 1 <= args.workers <= 50:
        raise ValueError("题号重复或并发数不合规")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(one,q):q for q in selected}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                err = {"id":futures[future],"类型":type(exc).__name__,"原因":str(exc)[:600]}
                failures.append(err)
                print(err,flush=True)
    print("本轮完成",len(selected)-len(failures),"异常",len(failures),flush=True)
    if failures:
        atomic(args.root/f"异常-{time.time_ns()}.json", failures)
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root","source","gold"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--workers",type=int,default=50)
    parser.add_argument("--ids",nargs="+")
    args = parser.parse_args()
    os.umask(0o077)
    with (args.root/"E.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(args)
