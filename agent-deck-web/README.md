# agent-deck-web

- [用途](#用途)
- [安裝](#安裝)
- [從 iPad 開啟](#從-ipad-開啟)
- [看到別台機器的 session](#看到別台機器的-session)
- [安全](#安全)
- [限制](#限制)
- [停用](#停用)
- [測試](#測試)

## 用途

常駐的 `agent-deck web`：Owner 在 Mac 或 iPad 開一個網頁，就看得到這台機器 agent-deck 的所有 session，以及哪些在等 Owner（#151）。搭配 [fleet-status](../fleet-status/README.md)，等 Owner 的 session 會出現在 Fleet 的「Needs input」欄。

## 安裝

```bash
just install-agent-deck-web          # 唯讀：只能看
just install-agent-deck-web input    # 也能從網頁對 session 的終端機打字
```

服務是 `local.agent-deck-web`，只聽 `127.0.0.1:8420`；macOS 用 launchd，Linux 用 systemd（見〈[常駐服務](../README.md#常駐服務)〉）。可以重複執行，token 不變，模式以最後一次為準。改了這個資料夾、改了 `~/.config/sohoffice-claude/tailnet-host`，或用 brew 更新 agent-deck 之後，要再執行一次。

檔案都在 `~/.config/agent-deck-web/`：

| 檔案 | 內容 |
|---|---|
| `token` | 登入用的 token，第一次安裝時產生，權限 0600；安裝程式不會顯示它 |
| `agent-deck/config.toml` | 只給這個服務用的 agent-deck 設定：不自動更新；網頁不能新增、停止或刪除 session。Owner 自己的 `~/.config/agent-deck` 不受影響 |
| `server.log` | 服務的 log |

## 從 iPad 開啟

先照〈[從手機開啟服務](../README.md#從手機開啟服務)〉設好 `tailnet-host` 和存取規則，再執行一次上面的安裝指令，然後開啟入口：

```bash
tailscale serve --bg --https=8452 http://127.0.0.1:8420
```

網頁是 `https://<機器的 Tailscale 名稱>:8452/`。開啟時會問「Access token」。在 Mac 上把 token 複製到剪貼簿（不會顯示在畫面上），再從 iPad 以通用剪貼簿貼上：

```bash
pbcopy < ~/.config/agent-deck-web/token
```

網頁只把 token 留在記憶體，重新整理後會再問一次，所以建議存進 iPad 的密碼管理程式。

## 看到別台機器的 session

agent-deck 只列出本機的 session。`sessions.json` 裡標了別台機器的角色，由 Mac 上的 `run-deck-up` 各建一個「分身」：一個本機的 agent-deck session，接到那台機器上的 session，並把它的 `status`、`headline` 註記帶過來。所以一個網頁就看得到兩台機器。見〈[別台機器角色的分身](../README.md#別台機器角色的分身)〉。

## 安全

- 能開這個網頁的人看得到每個 session 的畫面；`input` 模式還能對 session 下指令，等於能操作這個帳號。所以只在 tailnet 內開放，不用 `tailscale funnel`，也不要把 token 交給別人。
- 每個 API 都要 token；網址的主機名稱不是本機或 `tailnet-host` 的，一律拒絕。
- 換 token：刪掉 `~/.config/agent-deck-web/token`，再安裝一次。
- 不要把帶 token 的網址或 token 貼進 issue、PR 或對話。

## 限制

- Mac 睡眠時整個網頁都開不起來，包括別台機器的分身。
- 直接在 cmux 或終端機啟動、不經過 agent-deck 的 session 看不到。
- 網頁和終端機接在同一個 tmux session 上：畫面大小以最近有動作的一方為準。

## 停用

```bash
tailscale serve --https=8452 off
launchctl bootout gui/$(id -u)/local.agent-deck-web                 # macOS
rm ~/Library/LaunchAgents/local.agent-deck-web.plist
systemctl --user disable --now local.agent-deck-web.service         # Linux
rm ~/.config/systemd/user/local.agent-deck-web.service
```

## 測試

安裝程式最後帶 token 讀一次網頁的設定，讀不到就說明 log 在哪裡，並以 exit 1 結束。複製的檔案由 `python3 scripts/test-installed-versions.py` 核對。
