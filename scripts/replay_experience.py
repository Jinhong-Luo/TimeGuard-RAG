"""小型经验学习与回放。训练和评测分命令，已有官方回包按请求指纹复用。"""
import argparse
import json
import os
from pathlib import Path

from replay_table_notes import completion
from replay_two_table_cases import api, save
from timeguard.research.experience import LEARN, freeze, run, validate_library


def caller(folder, key):
    folder.mkdir(parents=True, exist_ok=True)

    def request(label, system, data):
        body = {"model": "gpt-6.1-sol@low", "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)}],
            "response_format": {"type": "json_object"}}
        return json.loads(completion(folder, label, body, key))

    return request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("learn", "answer", "evaluate"))
    parser.add_argument("input", type=Path, help="匿名开发反馈或未标答案的测试输入")
    parser.add_argument("output", type=Path)
    parser.add_argument("--library", type=Path, help="作答或配对时使用的冻结经验库")
    parser.add_argument("--pdf-root", type=Path, help="允许缺表时回读的原始财报目录")
    args = parser.parse_args()
    os.umask(0o077)
    data = json.loads(args.input.read_text(encoding="utf8"))
    path = args.output / "经验库.json"
    key = api.api_key()
    if args.stage == "learn":
        if args.library:
            parser.error("学习阶段由训练输出生成经验库")
        if not isinstance(data, list) or len(data) != 3 or any(not isinstance(s, str) for s in data):
            raise ValueError("输入须为三份匿名反馈")
        response = caller(args.output / "train", key)("learn", LEARN, {"开发反馈": data})
        library = freeze(response["经验"])
        if path.exists():
            if json.loads(path.read_text()) != library:
                raise ValueError("经验库已经冻结")
        else:
            save(path, library)
        return
    library = json.loads((args.library or path).read_text(encoding="utf8"))
    cards = validate_library(library)
    for i, case in enumerate(data):
        if case.keys() != {"问题", "材料"}:
            raise ValueError("测试输入只能包含问题与财报材料")
        if any(s.keys() != {"标题", "文件", "物理页", "正文"} for s in case["材料"].values()):
            raise ValueError("材料字段只接受标题、原文与位置")
        modes = ("on",) if args.stage == "answer" else (("off", "on") if i % 2 == 0 else ("on", "off"))
        for mode in modes:
            folder = args.output / f"{i+1:02d}" / mode
            result = run(case["问题"], case["材料"], cards if mode == "on" else [], caller(folder, key), args.pdf_root)
            result["经验库指纹"] = library["指纹"] if mode == "on" else None
            target = folder / "result.json"
            if not target.exists():
                save(target, result)
            elif result != json.loads(target.read_text()):
                raise ValueError("回放与已存结果不符")
            print(i+1, mode, result["计划"], flush=True)


if __name__ == "__main__":
    main()
