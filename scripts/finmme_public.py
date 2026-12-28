"""读取 FinMME 的固定 Parquet 字节区间，隔离答题输入和带真值评估。无网络和模型调用。"""
import argparse
import ast
import base64
from collections import Counter
import gc
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace


PARTS = {
    0: (0, "a8482547cf75a3e33f546e0caa9fac3464e21c2deab0f67f95f347a9d61b3f0f"),
    17: (63265112, "b65f1fabe2e994de64b06d2be4130a96c24a16847d4bda5588e40ef54bc717d6"),
    55: (195369956, "45b83241ef9369fa671c52b9fa41c1929d9776c12f1a685eddc2793308ad1b23"),
    93: (335820640, "913c25144500a6d28749616c4e6dee50a5836d5a0e75875d84f94ffe135a0f54"),
}
FOOTER = "7a0dfde16889f4f73e3b2bb4e5340a60a18cd99f5a89a0b7c23b4674eafb02ac"
EVAL = "7e49147c85f5677358681c7b643c0f8ca0498133f393e72c164006c684b6cfce"
TYPES = ("single_choice", "multiple_choice", "numerical")
LENGTH = 398554212
INPUT = ["id", "question_type", "image", "question_text", "options", "unit", "verified_caption", "related_sentences"]


def digest(raw):
    return sha256(raw).hexdigest()


def checked(path, pin):
    data = path.read_bytes()
    if digest(data) != pin:
        raise ValueError(f"源文件指纹不符 {path.name}")
    return data


def write(path, content):
    if not isinstance(content, bytes):
        content = json.dumps(content, indent=1, ensure_ascii=False, sort_keys=True).encode()
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f"检查点不一致 {path.name}")
    else:
        path.write_bytes(content)


def official(root):
    # 仅执行已核验固定版本中的原函数，跳过客户端及多进程入口。
    from PIL import Image
    tree = ast.parse(checked(root / "data/FinMME/eval.py", EVAL))
    funcs = {"encode_image_from_pil", "extract_result", "normalize_response", "check_answer", "get_model_response"}
    tree.body = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in funcs) or
                 (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "INSTRUCTIONS")]
    env = dict(Image=Image, Dict=dict, OpenAI=object, base64=base64, re=re, gc=gc, io=io, model="capture-only")
    exec(compile(tree, "pinned_eval.py", "exec"), env)
    return SimpleNamespace(**{k: env[k] for k in funcs})


def load(root, with_labels=False):
    import pyarrow.parquet as pq
    with tempfile.TemporaryFile(dir=root / "cache") as f:
        for g, (start, pin) in PARTS.items():
            f.seek(start)
            f.write(checked(root / f"data/FinMME/group-{g}.part", pin))
        f.seek(LENGTH - 262144)
        f.write(checked(root / "meta/parquet.footer", FOOTER))
        f.flush()
        f.seek(0)
        parquet = pq.ParquetFile(f)
        assert parquet.metadata.num_rows == 11099
        columns = INPUT + (["answer", "tolerance"] if with_labels else [])
        return {g: parquet.read_row_group(g, columns=columns, use_threads=False).to_pylist() for g in PARTS}


def key(row):
    return digest(("PUB-1228|" + str(row["id"])).encode())


def select(groups):
    # 先固定小试，正式按行组及题型均分。去重维持题型，缺额只在正式组内递补。
    taken = set()
    images = set()
    def pick(source, kind, n):
        rows = []
        for item in sorted(source, key=key):
            if item["question_type"] != kind:
                continue
            pic = digest(item["image"]["bytes"])
            if pic in images or item["id"] in taken:
                continue
            rows.append(item)
            taken.add(item["id"])
            images.add(pic)
            if len(rows) == n:
                return rows
        return rows
    pilot = [r for k in TYPES for r in pick(groups[0], k, 1)]
    ready = [r for g in (17, 55, 93) for k in TYPES for r in pick(groups[g], k, 4)]
    for k in TYPES:
        need = 12 - sum(r["question_type"] == k for r in ready)
        if need:
            ready.extend(pick([r for g in (17, 55, 93) for r in groups[g]], k, need))
    assert len(pilot) == 3 and len(ready) == 36
    return {"pilot": sorted(pilot, key=key), "full": sorted(ready, key=key)}


class Capture:
    """截取上游生成的提示与编码图像，不访问外部服务，不生成候选。"""
    def __init__(self):
        self.chat = self.completions = self

    def create(self, **kw):
        self.payload = kw["messages"][0]["content"]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=""))])


def prepare(root, scorer):
    from PIL import Image
    groups = load(root)
    membership = {r["id"]: g for g, group in groups.items() for r in group}
    assert len(membership) == sum(map(len, groups.values()))
    for mode, rows in select(groups).items():
        folder = root / "finmme" / mode
        target = folder / "inputs"
        target.mkdir(parents=True, exist_ok=True)
        slots = []
        for i, r in enumerate(rows):
            assert set(r) == set(INPUT)
            client = Capture()
            raw = r["image"]["bytes"]
            with Image.open(io.BytesIO(raw)) as image:
                scorer.get_model_response(client, image, r["question_text"], r["question_type"],
                                          **{k: str(r.get(k, "")) for k in INPUT[4:]})
            text, data = client.payload
            jpg = base64.b64decode(data["image_url"]["url"].split(",", 1)[1], validate=True)
            write(target / f"{i:02}.jpg", jpg)
            slots.append({"i": i, "id": r["id"], "group": membership[r["id"]], "type": r["question_type"],
                          "raw": digest(raw), "jpeg": digest(jpg), "prompt": text["text"]})
        write(target / "prompts.json", slots)
        write(folder / "manifest.json", {"official_eval": EVAL, "split": "train", "population": 11099,
              "source": "048760c9bf33081ac8574028748bc218956f19eb", "seed": "PUB-1228", "mode": mode,
              "groups": {g: dict(Counter(x["question_type"] for x in items)) for g, items in groups.items()},
              "metrics": ["accuracy", "paired", "review_on_disagreement"], "ids": [x["id"] for x in slots],
              "prompts": digest((target / "prompts.json").read_bytes()), "arms": ["text", "vision"],
              "repeats": 1, "transport": "manual_offline", "api_calls": 0})
        print(mode, len(slots), Counter((s["group"], s["type"]) for s in slots))


def norm(s, k):
    if k != "numerical":
        return "".join(sorted(set(s.upper()) & set("ABCDEFGHIJKLMN")))
    try:
        return str(float(re.sub(r"[^0-9.-]", "", s)))
    except ValueError:
        return ""


def score(root, scorer, mode):
    folder = root / "finmme" / mode
    meta = json.loads((folder / "manifest.json").read_bytes())
    inputs = json.loads(checked(folder / "inputs/prompts.json", meta["prompts"]))
    predictions = {}
    for method in meta["arms"]:
        p = folder / (method + ".json")
        predictions[method] = json.loads(p.read_bytes())
        assert [r["id"] for r in predictions[method]] == meta["ids"]
    gold = select(load(root, with_labels=True))[mode]
    assert [r["id"] for r in gold] == meta["ids"]
    rows, counts = [], {k: Counter() for k in (*TYPES, "all")}
    for r, q in zip(gold, inputs, strict=True):
        i, kind = q["i"], r["question_type"]
        checked(folder / f"inputs/{i:02}.jpg", q["jpeg"])
        assert q["id"] == r["id"] and digest(r["image"]["bytes"]) == q["raw"]
        a = {"id": r["id"], "type": kind}
        for arm, seq in predictions.items():
            a[arm], a[arm + "_answer"] = scorer.check_answer(r, seq[i]["response"])
        t, v = a["text"], a["vision"]
        tv = [norm(a[k + "_answer"], kind) for k in meta["arms"]]
        a["review"] = not all(tv) or tv[0] != tv[1]
        for bucket in ("all", kind):
            c = counts[bucket]
            c["n"] += 1
            c["text"] += t
            c["vision"] += v
            c[f"{int(t)}{int(v)}"] += 1
            c["review" if a["review"] else "auto"] += 1
            c[("review_" if a["review"] else "auto_") + ("right" if v else "wrong")] += 1
        rows.append(a)
    write(folder / "rows.json", rows)
    write(folder / "summary.json", counts)
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--action", choices=("prepare", "pilot", "full"), required=True)
    args = p.parse_args()
    api = official(args.root)
    if args.action == "prepare":
        prepare(args.root, api)
    else:
        score(args.root, api, args.action)
