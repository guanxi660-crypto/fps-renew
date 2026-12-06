# fps-renew

`panel.fps.ms` 免费服务器自动续期。邮箱密码登录 + 真浏览器现场过 Turnstile，无 cookie 持久化。跑在 GitHub Actions，可选 sing-box 代理换出口。

## Secrets（仓库 Settings → Secrets and variables → Actions）

- `FAS_EMAIL` — 面板登录邮箱
- `FAS_PASSWORD` — 面板登录密码
- `FAS_SERVER_UUID` — 服务器完整 UUID（32-4-4-4-12 格式，HAR 里 `/api/client/servers/<uuid>/billing` 那段）
- `NODE_LINK` — 可选，一条代理分享链接（vless/vmess/hysteria2/trojan/socks5）；不填则 GitHub 直连出口
- `TG_BOT_TOKEN` / `TG_CHAT_ID` — 可选，Telegram 通知；不填则只在日志里打，不发消息

## TG 通知

只在有动作或报错时发（登录失败、进窗口续期、续期成功/失败、运行异常），纯等待轮静默。消息格式：

```
FPS.ms 续期
📅 当前剩余 Xh，到期 ...
✅ 续期请求 HTTP 200
➡️ 续期成功，+168h
👤 账号 w****d
🎉 完成
⏱️ 运行时间 ...
运行服务器：...
```

标题取 `FAS_TITLE`（Repository variables，默认 `FPS.ms 续期`），尾注取 `FAS_SERVER_NAME`（variables，默认主机名）。发送会验 Telegram 响应并落日志 `TG 已发送: message_id=...` 或 `TG 发送失败: HTTP ...`。

`NODE_LINK` 不配 = 直连。配了 = 脚本自解析成 sing-box outbound，拉起本地 socks5:1080，浏览器全程走它。

## 触发

cron 每天一次（`17 1 * * *`，UTC 01:17 = 北京 09:17），也可 Actions 页面手动 `Run workflow`。

续期窗口 = 到期前 24h，续一次 +168h（7 天），下一窗口起点 = 续期时刻 +144h（正好 6 天）。因此每天固定时刻跑，第 6 天的跳点必落在窗口内；窗口内若某跳因盾/登录失败跳过，次日仍在窗口内可补。脚本先登录读剩余时间 → 距到期 >25h 直接跳过（不点续期、不烧动作）→ 进窗口才过盾续期。

## 本地跑

```bash
pip install requests playwright
python -m playwright install firefox
export FAS_EMAIL='...' FAS_PASSWORD='...' FAS_SERVER_UUID='...'
export NODE_LINK='...'        # 可选
python renew.py               # 真跑
```

登录失败会落 `error_login.png`，没抓到续期请求落 `error_no_renew.png`，Actions 里可加 upload-artifact 取回。遇到 2FA checkpoint 当前不支持，脚本会报 `2FA checkpoint detected` 退出。

## 排障

- 登录页报 `VPN or proxy detected` / `Network not eligible`：代理出口被风控，换节点或改直连。
- `sing-box exited early`：看 `sing-box.log`；QUIC 系（hy2/tuic）不支持 utls，脚本已自动去 utls + insecure 重试一轮。
- 端口 1080 被占：确认没有残留 sing-box 进程。
- `FAIL missing FAS_*`：Secrets 没配齐。
