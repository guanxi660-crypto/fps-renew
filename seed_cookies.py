#!/usr/bin/env python3
"""从导出的 .har 提取 panel.fps.ms 的 cookies，写出 cookies.json 供 renew.py 使用。

用法:
    python seed_cookies.py <xxx.har>          # 只保留认证必需项
    python seed_cookies.py <xxx.har> --all    # 保留 HAR 里所有 fps.ms cookie

默认只保留 pterodactyl_session（会话）与 remember_web_*（记住我，可自动续会话），
其余如 XSRF-TOKEN / fps_signed_in 浏览器会自动重建，无需seed。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COOKIE_FILE = ROOT / "cookies.json"

ESSENTIAL = ("pterodactyl_session",)


def is_essential(name):
    return name in ESSENTIAL or name.startswith("remember_web")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep_all = "--all" in sys.argv[1:]
    if not args:
        print("usage: python seed_cookies.py <file.har> [--all]")
        sys.exit(2)
    entries = json.loads(Path(args[0]).read_text(encoding="utf-8", errors="replace"))["log"]["entries"]
    cookies = {}
    for e in entries:
        if "fps.ms" not in e["request"]["url"]:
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
    if not keep_all:
        cookies = {k: v for k, v in cookies.items() if is_essential(k)}
        if not cookies:
            print("no essential cookie (pterodactyl_session / remember_web_*) in har; rerun with --all")
            sys.exit(1)
    payload = [{"name": k, "value": v, "domain": ".fps.ms", "path": "/"}
               for k, v in cookies.items()]
    COOKIE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {len(payload)} cookies to {COOKIE_FILE}: {list(cookies)}")


if __name__ == "__main__":
    main()
