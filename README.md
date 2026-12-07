# fps-renew

## 跑法

两种模式，按出口条件二选一：

1. **纯邮箱账号**（不配 `FAS_REMEMBER_TOKEN`）：每次邮箱密码登录、现场过 Turnstile。需要**家宽出口**——机房 IP 会被识别为 VPN 禁止登陆。
2. **cookie 兜底**（配 `FAS_REMEMBER_TOKEN`）：用 remember token 跳过登录盾，适合机房等非家宽出口。token 要在**能过盾的 IP** 上从面板抓（首次手工填入），之后脚本回写复用。token 失效会自动回落邮箱登录，此时同样受出口限制。

## Secrets（仓库 Settings → Secrets and variables → Actions）

- `FAS_EMAIL` — 面板登录邮箱
- `FAS_PASSWORD` — 面板登录密码
- `FAS_SERVER_ID` — 服务器 UUID 第一段（即当前服务器 URL 里 `/server/<这段>/billing` 的 `<这段>`，如 `eba7e7c1`；填完整 UUID 也兼容，脚本取第一段用）
- `NODE_LINK` — 必填，一条代理分享链接（vless/vmess/hysteria2/trojan/socks5）。至少要过盾IP，不用cookies的需要用家宽。
- `FAS_REMEMBER_TOKEN` — 可选，只填 remember token 的值（那段 `{{SECRET_...}}`），用于跳过 Turnstile。不填则纯邮箱登录。
- `TG_BOT_TOKEN` / `TG_CHAT_ID` — 可选，Telegram 通知；不填则只在日志里打，不发消息

### FAS_REMEMBER_TOKEN 怎么填

登录面板后，`Ctrl+Shift+I` → Application → Cookies → `panel.fps.ms` → 找到 `remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d`，复制它的 **Value**（那段 `{{SECRET_...}}`），原样粘进 secret 即可。**只填值，不要带 cookie 名、不要带 `=`。**

cookie 名 `remember_web_59ba36addc2b2f9401580f014c7f58ea4e30989d` 是 Laravel 固定值（`sha1('Illuminate\Auth\SessionGuard')`），所有 Laravel/Pterodactyl 面板都一样，脚本会自动拼上，别人用也通用。token 有效期 400 天，会自动重建 session。

**优先级**：`cookies.json` 文件（上一轮回写）> `FAS_REMEMBER_TOKEN` secret。首次手工填 token 引导登录 → 成功后从面板抓最新 cookie 回写 `cookies.json` 并进 cache → 次轮起自动用刷新后的 cookie，不再碰 Turnstile。token 失效时自动回落邮箱密码登录。

## TG 通知

只在有动作或报错时发（登录失败、进窗口续期、续期成功/失败、运行异常），纯等待轮静默。消息格式：

```
🇳🇱 fps.me 续期通知
📅 当前剩余 Xh，到期 ...
✅ 续期请求 HTTP 200
➡️ 续期成功，+168h
👤 账号 w****d
🎉 完成
⏱️ 运行时间 ...
运行服务器：...
```

## 触发

cron 每天一次（`17 1 * * *`，UTC 01:17 = 北京 09:17），也可 Actions 页面手动 `Run workflow`。

续期窗口 = 到期前 24h，续一次 +168h（7 天），下一窗口起点 = 续期时刻 +144h（正好 6 天）。因此每天固定时刻跑，第 6 天的跳点必落在窗口内；窗口内若某跳因盾/登录失败跳过，次日仍在窗口内可补。脚本先登录读剩余时间 → 距到期 >25h 直接跳过（不点续期、不烧动作）→ 进窗口才过盾续期。

## 本地跑

```bash
pip install "requests[socks]" playwright
python -m playwright install firefox
export FAS_EMAIL='...' FAS_PASSWORD='...' FAS_SERVER_ID='...'
export FAS_REMEMBER_TOKEN='{{SECRET_...}}'   # 可选，只填 remember cookie 的值，跳过 Turnstile
export NODE_LINK='...'        # GitHub 上必填；本地家宽直连可省
python renew.py               # 真跑
```

登录失败会落 `error_login.png`，没抓到续期请求落 `error_no_renew.png`，Actions 里可加 upload-artifact 取回。遇到 2FA checkpoint 当前不支持，脚本会报 `2FA checkpoint detected` 退出。

## 排障

- 登录页报 `VPN or proxy detected` / `Network not eligible`：代理出口被风控，换节点或改直连。
- `sing-box exited early`：看 `sing-box.log`；QUIC 系（hy2/tuic）不支持 utls，脚本已自动去 utls + insecure 重试一轮。
- 端口 1080 被占：确认没有残留 sing-box 进程。
- `FAIL missing FAS_*`：Secrets 没配齐。
