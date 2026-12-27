# session-watchdog

- [用途](#用途)
- [安裝](#安裝)
- [怎樣算停住](#怎樣算停住)
- [通知](#通知)
- [測試與手動執行](#測試與手動執行)
- [限制](#限制)

## 用途

找出停住的 agent-deck Claude session 與 subagent，傳訊給那個 session，請它自己確認工作是否真的在進行。

起因是一次事故：duck-king 的開發者 subagent 用自己寫的 `pgrep` 迴圈等背景工作結束，迴圈把自己也算成還在跑的程式，所以永遠不結束，subagent 空等了約 4.5 小時。它的上層 orchestrator 一直收得到訊息，只是沒人告訴它。

## 安裝

```sh
just install-session-watchdog
```

- 把 `session-watchdog` 和它用到的 `background-status/deck_count.py` 複製到 `~/.claude/session-watchdog/`。不用連結，因為主 clone 常停在別的 branch。
- 安裝服務 `local.session-watchdog`：載入時執行一次，之後每 10 分鐘一次。macOS 上是 launchd agent（`~/Library/LaunchAgents/local.session-watchdog.plist`），Linux 上是 systemd 使用者 unit 加 timer（`~/.config/systemd/user/local.session-watchdog.{service,timer}`，用 `systemctl --user list-timers` 查看；要在登出後繼續跑，帳號要開 linger）。兩者都由 `scripts/service.sh` 產生，見根目錄 README 的〈[常駐服務](../README.md#常駐服務)〉。
- `agent-deck` 從 `PATH` 找，找不到再依序試 `~/.local/bin`、`/opt/homebrew/bin`、`/usr/local/bin`。
- 執行的是 `/usr/bin/python3`，只用標準函式庫。紀錄在 `~/.claude/session-watchdog/watchdog.log`，每送出一則通知記一行。
- 重複執行沒有問題。

## 怎樣算停住

每次執行時，看 `agent-deck list --json` 裡每個 Claude session（停止或出錯的除外），讀它現在這段對話的紀錄：

- 先找 agent-deck 為這個 session 啟動的 claude 程序（`/proc` 裡名稱是 `claude`、環境變數有 `AGENTDECK_INSTANCE_ID=<session id>` 的那個），再讀 Claude Code 對這個程序的紀錄 `~/.claude/sessions/<pid>.json`：它的 `sessionId` 和 `cwd` 指出對話紀錄 `~/.claude/projects/<cwd 的資料夾名>/<sessionId>.jsonl`。`/clear` 之後這份紀錄跟著換到新對話。
- agent-deck 的 `transcript_path` 在 `/clear` 之後還指著舊對話，所以只在找不到程序或紀錄時才用它，例如 macOS 沒有 `/proc`。
- Claude Code 正在改寫那份紀錄時，可能讀到不完整的內容：隔 0.2 秒重讀，最多讀 5 次；還是不完整就跳過這個 session，留給下一輪，不改用 agent-deck 的路徑，並在 `watchdog.log` 記一行 `skipped`。

| 對象 | 條件 |
|---|---|
| subagent | 這個 session 啟動或恢復了它，之後沒有收到它「完成」或「失敗」的通知（通知寫著「在等自己的背景工作」的不算完成，除非那些工作都已結束，見下），session 也沒有用 `TaskStop` 停掉它，而且它的對話紀錄 20 分鐘以上沒有寫入 |
| session 本身 | agent-deck 顯示它 `running`，Claude 自己的紀錄沒有說它 `idle`（在等輸入），而且它和所有 subagent 的對話紀錄都 20 分鐘以上沒有寫入 |

- Claude Code 給上層的最後一則通知，可能在背景工作都結束後還寫著「在等自己的背景工作」。所以再看 subagent 自己的對話紀錄，兩項都成立就當它已經結束，不通知：它送出那則通知之後沒有再做任何事；它啟動的背景命令、Monitor 和 subagent 都已回報結束或被它停掉。Monitor 過了自己的時限也算結束，因為到期不一定有回報。
- 沒寫入超過 24 小時的 subagent 當作已經放棄，不再通知。
- 同一個 session 有 subagent 停住時，只送 subagent 的通知，不另外送 session 本身的。
- 時間門檻用 `--minutes` 改；預設 20 分鐘。

## 通知

- 用 `agent-deck session send` 傳給那個 session 本身；subagent 停住時傳給啟動它的 session。訊息說明是哪個 subagent、多久沒動靜、從幾點開始，並請它檢查背景程式、輸出檔與對話紀錄，再決定讓它繼續、用 `SendMessage` 叫醒它，或停掉重做，並把結果告訴 Owner。
- 對方正在執行工具時，訊息在那個工具呼叫結束後送到；對方閒著時馬上送到。
- 同一段沉默只通知一次，記在 `~/.claude/session-watchdog/state.json`；有新的寫入後再次停住，才會再通知。某一輪沒看到這段沉默，不會清掉它的紀錄；紀錄從最後一次看到它算起保留 7 天。傳送失敗的下次重試。
- 不會通知 Owner，也不會自動停掉任何東西。

## 測試與手動執行

```sh
python3 -B session-watchdog/test-session-watchdog.py        # 單元測試，不需要 agent-deck
session-watchdog/session-watchdog --dry-run                 # 列出現在會送的通知，不送出
session-watchdog/session-watchdog --session orchestrator    # 只看一個 session（id、id 開頭或標題；標題前面的請求數可省略）
session-watchdog/session-watchdog --now 2026-12-01T02:15:00Z --session 1fcb97e5   # 用對話紀錄重播過去的某個時刻（只列出，不送出）
```

用起因那次事故重播：01:20（UTC）與 02:15 都會通知 orchestrator 那個開發者 subagent 停住了（實際上到 06:01 才有人發現），01:05 與 06:05 則不會通知。

## 限制

- 只看 session 直接啟動的 subagent；subagent 再啟動的 subagent 不看。
- 只看 Claude session；Codex 等其他工具的 session 略過。
- session 本身停在一個不會結束的工具呼叫裡時，訊息送不進去。
- 合理的長時間等待（例如等一個要跑一小時的背景工作）也會收到一次通知；收到的 session 確認還在進行即可。
- 重播（`--now`）時，session 的狀態用的是現在的狀態，不是當時的；對話紀錄用 agent-deck 的 `transcript_path`，因為不知道當時是哪一段對話。
- 在沒有 `/proc` 的系統（macOS）上，仍然用 agent-deck 的 `transcript_path`，`/clear` 之後可能看著舊對話。
