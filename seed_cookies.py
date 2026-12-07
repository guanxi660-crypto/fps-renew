#!/usr/bin/env python3
"""从导出的 .har 提取 panel.fps.ms 的 cookies，写出 cookies.json 供 renew.py 使用。

用法: python seed_cookies.py <xxx.har>
取 HAR 里最后一个带 fps.ms cookie 的请求，覆盖写入 cookies.json。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COOKIE_FILE = ROOT / "cookies.json"


def main():
    if len(sys.argv) < 2:
        print("usage: python seed_cookies.py <file.har>")
        sys.exit(2)
    entries = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))["log"]["entries"]
    cookies = {}
    for e in entries:
        url = e["request"]["url"]
        if "fps.ms" not in url:
            continue
        for h in e["request"].get("headers", []):
            if h["name"].lower() == "cookie":
                for part in h["value"].split("; "):
                    if "=" in part:
                        k, v = part.split("=", 1)
                        cookies[k] = v
    if not cookies:
        print("no fps.ms cookies found in har")
        sys.exit(1)
    payload = [{"name": k, "value": v, "domain": ".fps.ms", "path": "/"}
               for k, v in cookies.items()]
    COOKIE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {len(payload)} cookies to {COOKIE_FILE}: {list(cookies)}")


if __name__ == "__main__":
    main()
