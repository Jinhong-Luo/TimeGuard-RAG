"""从 five62 的冻结答卷和评分指针重建历史结果。仅做只读校验。"""
from collections import Counter
import json
from statistics import median

from timeguard.common import digest, read_json, read_jsonl
from timeguard.evidence.citations import visible_answer

ARMS = "RABCD"
PINS = {
    "gold": "748fbd2e54de5ea6edc937f8493fba6f87cba6134e9e580b34cdd1c92a56bb0c",
    "positions": "5add81315c54559bd6e1eae02560cdba3dfd732adabde9ffaf0e9b63719fa6b6",
    "summary": "b9be8b738825b4158a0fae62e42ae9e0412c62b2ccad0267bb5165aa30742528",
}


def require(test, message):
    if not test:
        raise ValueError(message)


def load_frozen(root, gold_path):
    files = {"gold": gold_path, "positions": root / "positions.json", "summary": root / "summary.json"}
    require({k: digest(v.read_bytes()) for k, v in files.items()} == PINS, "冻结来源变动")
    questions = {g["id"]: g for g in read_jsonl(gold_path)}
    rows = read_json(files["positions"])
    by_key = {(v["id"], v["arm"]): v for v in rows}
    expected = {(q, a) for q in questions for a in ARMS}
    require(len(questions) == 150 and len(rows) == 750 and set(by_key) == expected, "位置不全或重复")
    splits = {(g["company"], g["split"]) for g in questions.values()}
    require(len(splits) == len({c for c, _ in splits}) == 32, "公司跨分区")
    seen, grades, materials, source = set(), {}, {}, []
    for path in sorted((root / "generation").glob("*/results.jsonl")):
        with path.open(encoding="utf8") as lines:
            for line in lines:
                row = json.loads(line)
                if row["status"] != "ok":
                    continue
                q, prefix = row["id"], row["prefix"]
                branch = read_json(root / "branches" / q / prefix / "outcomes.json")
                require(branch["prefix_hash"] == digest(row), "研究前缀指纹不同")
                for arm, ref in branch["outcomes"].items():
                    key = (q, arm)
                    require(key not in seen and key in expected, "额外或重复答卷")
                    seen.add(key)
                    folder = root / "judging" / q
                    ptr = read_json(folder / (arm + ".json"))
                    answer = row["answer"] if ref.get("from_prefix") else ref["answer"]
                    pos = by_key[key]
                    sig = pos["judge_signature"]
                    require((ptr["id"], ptr["arm"], ptr["prefix"], ptr["answer_sha256"], ptr["signature"],
                             ptr["judge"]) == (q, arm, prefix, digest(answer), sig, sig + "-grade.json"), "答卷错位")
                    grade = read_json(folder / ptr["judge"])
                    require((grade["id"], grade["judge_status"], grade["judge_model"], grade["judge_effort"],
                             grade["judge_run_signature"]) == (q, "ok", "gpt-6.2-sol", "medium", sig), "评分身份")
                    for name in ("answer_correct", "citation_support"):
                        require(grade[name] is ptr[name] is pos[name], "评分不符")
                    joint = grade["answer_correct"] is True and grade["citation_support"] is True
                    require(joint is pos["joint"] and pos["split"] == questions[q]["split"], "联合指标或分区")
                    grades[key] = joint
                    source.append((q, arm, digest(ptr), digest(grade)))
                    if arm == "D":
                        # 验收题有旧请求签名，沿审计记录回查，绝不重新派发。
                        old = grade.get("prior_signature", sig)
                        req = read_json(folder / (old + "-request.json"))
                        require(grade["judge_input_sha256"] == digest(req), "评分输入不同")
                        material = json.loads(req["messages"][-1]["content"])
                        require(material["candidate_answer"] == visible_answer(answer) and
                                material["reference_answer"] == questions[q]["answer"] and
                                material["question"] == questions[q]["question"], "引用对应的答卷不同")
                        materials[q] = material
    require(seen == expected, "实际答卷有缺失")
    historical = {}
    for arm in ARMS:
        group = [by_key[q, arm] for q in questions]
        counts = {"联合达标": sum(grades[q, arm] for q in questions)}
        for k, title, unknown in (("answer_correct", "答对", "答案未知"),
                                  ("citation_support", "引用支持", "引用未知")):
            counts[title] = sum(v[k] is True for v in group)
            counts[unknown] = sum(v[k] is None for v in group)
        frozen = read_json(files["summary"])["全部"]["各组"][arm]
        require(all(frozen[k] == v for k, v in counts.items()), "历史汇总不符")
        historical[arm] = counts
    for arm in "RBC":
        moves = Counter((grades[q, arm], grades[q, "D"]) for q in questions)
        elapsed = [by_key[q, "D"]["seconds"] - by_key[q, arm]["seconds"] for q in questions]
        historical["D-" + arm] = {"gain": moves[False, True], "loss": moves[True, False],
                                  "median_extra_s": round(median(elapsed), 2)}
    return questions, materials, by_key, historical, digest(sorted(source))
