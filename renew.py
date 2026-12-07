#!/usr/bin/env python3
import os
import re
import sys
import json
import time
import base64
import argparse
import subprocess
import socket
import urllib.parse
from pathlib import Path
from datetime import datetime, timezone, timedelta

BASE = "https://panel.fps.ms"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:161.0) Gecko/20100101 Firefox/161.0"
ROOT = Path(__file__).resolve().parent
SB_BIN = ROOT / "sing-box"
SB_CFG = ROOT / "sing-box.json"
SB_LOG = ROOT / "sing-box.log"
COOKIE_FILE = ROOT / "cookies.json"
BJ = timezone(timedelta(hours=8))
RUN_LINES = []
SHOULD_NOTIFY = False


def log(msg):
    now = datetime.now(BJ)
    print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def line(msg):
    global SHOULD_NOTIFY
    log(msg)
    RUN_LINES.append(msg)
    SHOULD_NOTIFY = True


def bj_now():
    return datetime.now(BJ).strftime("%Y-%m-%d %H:%M")


def mask(s):
    if len(s) <= 2:
        return "**"
    return s[0] + "****" + s[-1]


def fmt_expire(expired_at):
    dt = datetime.fromisoformat(expired_at).astimezone(BJ)
    return dt.strftime("%Y-%m-%d %H:%M (UTC+8)")


def send_tg():
    import requests

    token = os.environ.get("TG_BOT_TOKEN", "")
    chat = os.environ.get("TG_CHAT_ID", "")
    if not (token and chat):
        log("未配置 TG_BOT_TOKEN/TG_CHAT_ID，本轮不发通知")
        return
    if not RUN_LINES:
        return
    title = os.environ.get("FAS_TITLE") or "🇳🇱 fps.me 续期通知"
    server = os.environ.get("FAS_SERVER_NAME") or socket.gethostname()
    text = "\n".join([title] + RUN_LINES + [f"⏱️ 运行时间 {bj_now()}", f"运行服务器：{server}"])
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data={"chat_id": chat, "text": text}, timeout=15,
        )
        if r.status_code == 200 and r.json().get("ok"):
            log(f"TG 已发送: message_id={r.json()['result']['message_id']}")
        else:
            log(f"TG 发送失败: HTTP {r.status_code} {r.text[:200]}")
    except Exception as e:
        log(f"TG 发送异常: {type(e).__name__}: {e}")


def parse_link(link):
    link = link.strip()
    scheme = link.split("://", 1)[0].lower()
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    if scheme == "vless":
        u = urllib.parse.urlparse(link)
        out = {"type": "vless", "tag": "proxy", "server": u.hostname,
               "server_port": u.port, "uuid": u.username}
        if q.get("flow"):
            out["flow"] = q["flow"][0]
        if q.get("security") == ["tls"] or q.get("tls") == ["1"]:
            tls = {"enabled": True,
                   "server_name": (q.get("sni") or q.get("peer") or [""])[0],
                   "insecure": q.get("allowInsecure", ["0"])[0] == "1"}
            if not (q.get("pbk") and q.get("sid")):
                tls["utls"] = {"enabled": True, "fingerprint": q.get("fp", ["chrome"])[0]}
            if q.get("pbk"):
                tls["reality"] = {"enabled": True, "public_key": q["pbk"][0],
                                  "short_id": (q.get("sid") or [""])[0]}
            out["tls"] = tls
        if q.get("type") == ["ws"]:
            out["transport"] = {"type": "ws", "path": q.get("path", ["/"])[0],
                                "headers": {"Host": q.get("host", [""])[0]}}
        return out
    if scheme == "vmess":
        raw = base64.urlsafe_b64decode(link.split("://", 1)[1] + "==").decode()
        c = json.loads(raw)
        port = int(c.get("port") or 443)
        out = {"type": "vmess", "tag": "proxy", "server": c["add"],
               "server_port": port, "uuid": c["id"],
               "security": c.get("scy") or "auto", "alter_id": int(c.get("aid") or 0)}
        net = (c.get("net") or "tcp").lower()
        if net == "ws":
            path = c.get("path") or "/"
            tr = {"type": "ws"}
            m = re.search(r"\?ed=(\d+)", path)
            if m:
                tr["max_early_data"] = int(m.group(1))
                tr["early_data_header_name"] = "Sec-WebSocket-Protocol"
                path = re.sub(r"\?ed=\d+", "", path)
            tr["path"] = path or "/"
            host = c.get("host") or c.get("sni") or ""
            if host:
                tr["headers"] = {"Host": host}
            out["transport"] = tr
        elif net in ("grpc", "h2", "http"):
            out["transport"] = {"type": "grpc" if net == "grpc" else "http",
                                "service_name": c.get("path", "").lstrip("/")}
        if str(c.get("tls", "")).lower() in ("tls", "1", "true"):
            out["tls"] = {"enabled": True,
                          "server_name": c.get("sni") or c.get("host") or c["add"],
                          "insecure": str(c.get("insecure", "0")) in ("1", "true"),
                          "utls": {"enabled": True, "fingerprint": c.get("fp") or "chrome"}}
        log("vmess outbound: " + json.dumps({k: v for k, v in out.items()
                                              if k not in ("uuid",)}, ensure_ascii=False))
        return out
    if scheme in ("hysteria2", "hy2"):
        u = urllib.parse.urlparse(link)
        return {"type": "hysteria2", "tag": "proxy", "server": u.hostname,
                "server_port": u.port, "password": urllib.parse.unquote(u.username),
                "tls": {"enabled": True,
                        "server_name": (q.get("sni") or q.get("peer") or [u.hostname])[0],
                        "insecure": q.get("insecure", ["0"])[0] == "1"}}
    if scheme == "trojan":
        u = urllib.parse.urlparse(link)
        out = {"type": "trojan", "tag": "proxy", "server": u.hostname,
               "server_port": u.port, "password": u.username,
               "tls": {"enabled": True,
                       "server_name": (q.get("sni") or [u.hostname])[0],
                       "insecure": q.get("allowInsecure", ["0"])[0] == "1",
                       "utls": {"enabled": True, "fingerprint": q.get("fp", ["chrome"])[0]}}}
        if q.get("type") == ["ws"]:
            out["transport"] = {"type": "ws", "path": q.get("path", ["/"])[0],
                                "headers": {"Host": q.get("host", [""])[0]}}
        return out
    if scheme == "socks5":
        u = urllib.parse.urlparse(link)
        return {"type": "socks", "tag": "proxy", "server": u.hostname,
                "server_port": u.port,
                "username": urllib.parse.unquote(u.username or ""),
                "password": urllib.parse.unquote(u.password or "")}
    raise ValueError(f"unsupported link scheme: {scheme}")


def start_proxy(link):
    if not link:
        return None
    proc = None
    for attempt in range(2):
        out = parse_link(link)
        if attempt == 1:
            if isinstance(out.get("tls"), dict):
                out["tls"].pop("utls", None)
                out["tls"]["insecure"] = True
        cfg = {"log": {"level": "debug"},
               "inbounds": [{"type": "mixed", "tag": "mixed-in", "listen": "127.0.0.1",
                             "listen_port": 1080}],
               "outbounds": [out], "route": {"final": "proxy"}}
        SB_CFG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
            time.sleep(1)
        log(f"starting sing-box ({out['type']}, attempt {attempt + 1})")
        proc = subprocess.Popen([str(SB_BIN), "run", "-c", str(SB_CFG)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        time.sleep(3)
        if proc.poll() is not None:
            err = ""
            try:
                err = (proc.stderr.read() or b"").decode(errors="replace")
            except Exception:
                pass
            log(f"sing-box exited early (code {proc.returncode})")
            if err:
                log("sing-box stderr tail: " + " ".join(err.split())[-600:])
            continue
        try:
            import requests
            ip = requests.get(
                "https://api.ipify.org",
                proxies={"http": "socks5://127.0.0.1:1080",
                         "https": "socks5://127.0.0.1:1080"},
                timeout=15,
            ).text.strip()
            log(f"proxy exit ip: {ip}")
            return proc
        except Exception as e:
            log(f"proxy probe failed: {type(e).__name__}")
            try:
                proc.terminate()
                _, err = proc.communicate(timeout=5)
                tail = (err or b"").decode(errors="replace")
                if tail:
                    log("sing-box stderr tail on probe fail: " + " ".join(tail.split())[-800:])
            except Exception:
                pass
    if proc and proc.poll() is None:
        proc.terminate()
    raise RuntimeError("sing-box failed to establish working proxy")


def parse_duration(expired_at):
    dt = datetime.fromisoformat(expired_at)
    return (dt - datetime.now(dt.tzinfo)).total_seconds() / 3600


def get_expiry(page):
    ident = os.environ["FAS_SERVER_ID"].split("-")[0]
    r = page.request.get(
        f"{BASE}/api/client/servers/{ident}/billing",
        headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest",
                 "User-Agent": UA},
    )
    if r.status != 200:
        raise RuntimeError(f"billing check HTTP {r.status}")
    d = r.json()["data"]
    exp = d["current_plan"]["expired_at"]
    return exp, parse_duration(exp)


REMEMBER_COOKIE = "remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d"


def load_cookies():
    raw = ""
    if COOKIE_FILE.exists():
        raw = COOKIE_FILE.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        raw = os.environ.get("FAS_REMEMBER_TOKEN", "").strip()
    if not raw:
        return []
    if raw.startswith("[") or raw.startswith("{"):
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and "cookies" in data:
                data = data["cookies"]
            ck = []
            for c in data:
                if c.get("name") and c.get("value") is not None:
                    ck.append({"name": c["name"], "value": c["value"],
                               "domain": c.get("domain") or ".fps.ms",
                               "path": c.get("path") or "/"})
            return ck
        except Exception as e:
            log(f"cookies parse failed: {type(e).__name__}, ignore")
            return []
    bare = False
    if ";" not in raw:
        if "=" not in raw:
            bare = True
        elif raw.index("=") >= len(raw) - 2:
            bare = True
    if bare:
        log(f"remember token loaded ({len(raw)} chars)")
        return [{"name": REMEMBER_COOKIE, "value": raw,
                 "domain": ".fps.ms", "path": "/"}]
    ck = []
    for part in raw.replace("\n", "; ").split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                ck.append({"name": k.strip(), "value": v.strip(),
                           "domain": ".fps.ms", "path": "/"})
    return ck


def save_cookies(ctx):
    try:
        ck = ctx.cookies()
        keep = [c for c in ck if "fps.ms" in (c.get("domain") or "")]
        if not keep:
            return
        payload = [{"name": c["name"], "value": c["value"],
                    "domain": c.get("domain"), "path": c.get("path")}
                   for c in keep]
        COOKIE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        log(f"cookies saved ({len(payload)} entries)")
    except Exception as e:
        log(f"cookies save failed: {type(e).__name__}")


def cookies_valid(page):
    try:
        ident = os.environ["FAS_SERVER_ID"].split("-")[0]
        r = page.request.get(
            f"{BASE}/api/client/servers/{ident}/billing",
            headers={"Accept": "application/json", "X-Requested-With": "XMLHttpRequest",
                     "User-Agent": UA})
        return r.status == 200
    except Exception:
        return False


def browser_run(email, password, proxy, timeout):
    from playwright.sync_api import sync_playwright

    events = []
    saved_cookies = load_cookies()
    with sync_playwright() as p:
        launch = {"headless": True}
        if proxy:
            launch["proxy"] = {"server": "socks5://127.0.0.1:1080"}
        browser = p.firefox.launch(**launch)
        ctx = browser.new_context(user_agent=UA, viewport={"width": 1280, "height": 800},
                                  locale="en-US")
        if saved_cookies:
            try:
                ctx.add_cookies(saved_cookies)
                log(f"cookies loaded ({len(saved_cookies)} entries)")
            except Exception as e:
                log(f"cookies inject failed: {type(e).__name__}, fallback to login")
        page = ctx.new_page()

        def on_resp(resp):
            if resp.request.method == "POST" and "/billing/renew" in resp.url:
                events.append((resp.status, resp.text()[:300]))
                line(f"✅ 续期请求 HTTP {resp.status}")
            if resp.request.method == "POST" and resp.url.endswith("/auth/login"):
                log(f"login POST -> {resp.status}")

        page.on("response", on_resp)

        logged_in = False
        if saved_cookies:
            page.goto(f"{BASE}/dashboard", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            if "/auth/login" not in page.url and cookies_valid(page):
                logged_in = True
                log("cookie login OK")
            else:
                log("cookies expired, fallback to email login")

        if not logged_in:
            page.goto(f"{BASE}/auth/login", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_load_state("networkidle", timeout=30000)
            page.get_by_placeholder("Email").fill(email)
            page.get_by_placeholder("Password").fill(password)
            page.get_by_role("button", name="Sign in", exact=True).click(timeout=10000)
            log("clicked Sign in")

            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    page.wait_for_url("**/dashboard**", timeout=5000)
                    logged_in = True
                    break
                except Exception:
                    pass
                if page.locator("text=Login Failed").count():
                    break
                if page.locator("text=Device checkpoint").count():
                    line("❌ 检测到 2FA checkpoint，本脚本不支持")
                    break
                try:
                    fr = page.locator('iframe[src*="challenges.cloudflare.com"]').first
                    if fr.count() and fr.is_visible(timeout=1000):
                        fr.click(timeout=2000, force=True)
                except Exception:
                    pass
                page.wait_for_timeout(1500)
        if not logged_in:
            page.screenshot(path=str(ROOT / "error_login.png"), full_page=True)
            try:
                frames = [f.url for f in page.frames]
            except Exception:
                frames = []
            body_txt = ""
            try:
                body_txt = " ".join(page.inner_text("body").split())[:300]
            except Exception:
                pass
            log(f"login diag url={page.url} frames={frames}")
            log(f"login body tail: {body_txt}")
            line("❌ 登录失败，已落 error_login.png")
            browser.close()
            return "login_fail", None, events

        save_cookies(ctx)
        log("login OK")
        exp, remain = get_expiry(page)
        log(f"remaining={round(remain, 2)}h expired={exp}")
        if remain > 25:
            line(f"💤 未到续期时间，剩余 {round(remain, 2)}h，到期 {fmt_expire(exp)}")
            browser.close()
            return "skip", remain, events

        line(f"📅 当前剩余 {round(remain, 2)}h，到期 {fmt_expire(exp)}")
        short = os.environ["FAS_SERVER_ID"].split("-")[0]
        page.goto(f"{BASE}/server/{short}/billing", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_load_state("networkidle", timeout=30000)

        deadline = time.time() + timeout
        while time.time() < deadline and not events:
            try:
                b = page.get_by_role(
                    "button", name=re.compile(r"Renew (server|Server|Now)", re.I)
                ).first
                if b.count() and b.is_visible(timeout=1000):
                    b.click(timeout=3000)
            except Exception:
                pass
            try:
                fr = page.locator('iframe[src*="challenges.cloudflare.com"]').first
                if fr.count() and fr.is_visible(timeout=1000):
                    fr.click(timeout=3000, force=True)
            except Exception:
                pass
            page.wait_for_timeout(2500)

        if not events:
            page.screenshot(path=str(ROOT / "error_no_renew.png"), full_page=True)
            line("❌ 未抓到续期请求，已落 error_no_renew.png")
        browser.close()
    return "done", None, events


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--link", default=os.environ.get("NODE_LINK", ""))
    ap.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args()

    email = os.environ.get("FAS_EMAIL", "")
    password = os.environ.get("FAS_PASSWORD", "")
    server_id = os.environ.get("FAS_SERVER_ID", "")
    if not all([email, password, server_id]):
        log("FAIL missing FAS_EMAIL / FAS_PASSWORD / FAS_SERVER_ID")
        sys.exit(2)

    proc = None
    try:
        proc = start_proxy(a.link) if a.link else None
        status, remain, events = browser_run(email, password, bool(a.link), a.timeout)
    except Exception as e:
        line(f"❌ 运行异常: {type(e).__name__}: {e}")
        send_tg()
        sys.exit(5)
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()

    if a.check:
        sys.exit(0)
    if status in ("skip", "login_fail"):
        if SHOULD_NOTIFY:
            send_tg()
        sys.exit(0 if status == "skip" else 5)

    ok = any(s == 200 and '"success":true' in t for s, t in events)
    if not ok:
        line("❌ 续期未成功")
        send_tg()
        sys.exit(4)
    line("➡️ 续期成功，+168h")
    line(f"👤 账号 {mask(email)}")
    line("🎉 完成")
    send_tg()


if __name__ == "__main__":
    main()
