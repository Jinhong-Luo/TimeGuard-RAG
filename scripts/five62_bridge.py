"""启动本批模型桥或打印每组实际使用的配置。"""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/financebench-five62.json").read_text(encoding="utf8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", choices=CONFIG["arms"])
    parser.add_argument("--codex")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18876)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.show:
        print(json.dumps({**CONFIG, "arms": {args.show: CONFIG["arms"][args.show]}},
                         ensure_ascii=False, indent=2))
        return
    if not args.out or not args.codex:
        parser.error("运行模型桥需要 --out 和 --codex")
    os.umask(0o077)
    args.out.mkdir(mode=0o700, parents=True, exist_ok=True)
    executable = str(Path(args.codex).resolve(strict=True))
    cli = subprocess.check_output([executable, "--version"], text=True).strip()
    if cli.split()[-1] != CONFIG["cli"]:
        raise ValueError("实际 CLI 版本与冻结版本不同")
    private = args.out / "bridge.runtime.json"
    if not private.exists():
        with private.open("x", encoding="utf8") as stream:
            json.dump({"base_url": f"http://{args.host}:{args.port}/v1",
                       "token": secrets.token_urlsafe(32), "cli": cli}, stream)
    runtime = json.loads(private.read_text())
    if runtime["base_url"] != f"http://{args.host}:{args.port}/v1" or runtime["cli"] != cli:
        raise ValueError("续跑模型桥身份不同")
    os.environ["CODEX_BRIDGE_TOKEN"] = runtime["token"]
    sys.path.insert(0, str(ROOT / "model_bridge"))
    import codex_bridge
    codex_bridge.MODEL = CONFIG["model"]
    sys.argv = [sys.argv[0], "--codex", executable, "--host", args.host, "--port", str(args.port),
                "--concurrency", str(CONFIG["max_concurrent_questions"]),
                "--runtime-dir", str(args.out.resolve() / "sessions"),
                "--audit-log", str(args.out / "bridge-audit.jsonl")]
    codex_bridge.main()


if __name__ == "__main__":
    main()
