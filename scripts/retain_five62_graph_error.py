"""将上游实际交付的终态错误文本送入原有分支流程，保留原记录且不重新生成。"""
import argparse
import json
import os
from pathlib import Path
import tempfile

from run_five62 import locked
from timeguard.common import digest


def delivered_error(row):
    # 传输失败、未走到终答、空回包和正常模型答案均不属于这个处理入口。
    if (row.get("status") != "request_error" or row.get("answer_status") != "completed"
            or row.get("answer") != "**ERROR**: MAX_RETRIES_EXCEEDED - Object of type TimeoutError is not JSON serializable"):
        return False
    layers = row["native_trace"]["evidence_layers"]["answers"]
    if len(layers) != 1 or not any(r["status"] == 200 for r in layers[0]["requests"]):
        return False
    return any(e["kind"] == "bridge_request" and e.get("node") == "formalize_answer"
               and e.get("http_status") == 200 and "data: [DONE]" in (e.get("response") or "")
               for e in row["native_trace"]["events"])


def retain(root):
    with locked(root):
        batches = sorted((root / "generation").glob("*/results.jsonl"))
        candidates, finished = {}, set()
        for path in batches:
            with path.open(encoding="utf8") as stream:
                for line in stream:
                    row = json.loads(line)
                    pos = row["position"]
                    if row["status"] == "ok":
                        finished.add(pos)
                    elif delivered_error(row):
                        candidates[pos] = {**row, "status": "ok", "retained_graph_error": {
                            "source": str(path.relative_to(root)), "sha256": digest(row)}}
        rows = [v for k, v in candidates.items() if k not in finished]
        if rows:
            folders = [int(p.name) for p in (root / "generation").iterdir() if p.name.isdigit()]
            folder = root / "generation" / f"{max(folders) + 1:04d}"
            folder.mkdir()
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=folder, delete=False) as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            os.replace(stream.name, folder / "results.jsonl")
        print("沿用上游实际返回的终态错误", [v["position"] for v in rows])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    retain(p.parse_args().root)
