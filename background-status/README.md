# background-status

- [用途](#用途)
- [安裝](#安裝)
- [行為](#行為)
- [哪些工作算](#哪些工作算)
- [為什麼這樣做](#為什麼這樣做)
- [限制](#限制)
- [測試](#測試)

## 用途

Claude Code 的 hook：本機 cmux 分頁裡的 session 回合結束後，它在背景開的 subagent、shell 或 Monitor 還在跑時，把這件事接在分頁標題後面，例如 `sohoffice-claude harness · shell`。cmux 對這種 session 只回報 Idle；[agents-tree 側邊欄](../cmux-sidebar/README.md#本機-session-的背景工作)從標題讀出它，顯示 Waiting for subagent、Waiting for shell 或 Monitoring（#83）。別台機器上的 session 由 `scripts/remote_sessions.py` 顯示同樣的三種狀態。

## 安裝

```bash
just install-cmux-sidebar        # 先裝看得懂後綴的側邊欄
just install-background-status
```

把 `background-status/background-status` 複製到 `~/.claude/background-status/background-status`，並在 `~/.claude/settings.json` 註冊 `Stop`、`SessionStart`、`SessionEnd` 三個 hook。其他設定保持不變。可以重複執行；腳本改了之後要再跑一次。已經在跑的 session 在下一個回合就會用到，不用重開。

只裝在 Mac：它改的是 cmux 的分頁標題，cmux 只在 macOS 上。先裝側邊欄，是因為舊版側邊欄會把後綴當成 session 名稱的一部分。

## 行為

| 事件 | 做什麼 |
|---|---|
| `Stop`（回合結束） | 讀 transcript，算出還在跑的背景工作，把標題改成 `<原標題> · <狀態>`；沒有背景工作時，標題帶著後綴就清掉，回到 Claude Code 自己設的標題 |
| `SessionStart` | 3 秒後再算一次（等 cmux 先把新 session 記到這個分頁），清掉上一個程序留下的後綴 |
| `SessionEnd` | 清掉後綴 |

- **一次只顯示一種**，順序是 subagent、shell、monitoring。
- **改標題：** `cmux tab-action --action rename`；清掉用 `clear-name`。兩者只改這個 hook 所在的分頁（`CMUX_SURFACE_ID`）。
- **之後再算一次：** 背景 shell 滿 3 分鐘、有期限的 Monitor 到期時，不會有事件喚醒 session，所以 hook 留下一個脫離的程序，到那個時間再算一次。背景工作結束時 Claude Code 會喚醒 session，那個回合的 `Stop` 就會更新標題。
- **不動的情況：** 子代理（輸入帶 `agent_id`）；設了 `CMUX_CLAUDE_HOOKS_DISABLED=1`（`run-review.sh` 替審查程式設的）；不在 cmux 分頁裡；或 cmux 記在這個分頁上的不是這個 session，例如分頁裡的工具另外跑的 `claude -p`。cmux 的紀錄在 `~/.cmuxterm/claude-hook-sessions.json`，hook 也用它確認那個 claude 程序還在。
- hook 出錯時只寫 stderr，並以 exit 0 結束，不會擋住回合、啟動或結束。

## 哪些工作算

只算這個 claude 程序啟動之後開的工作（cmux 紀錄的 `pidStartSeconds`）；之前的程序開的工作已經跟著它結束了。

| 狀態 | transcript 裡的開始 | 什麼時候不再算 |
|---|---|---|
| `subagent` | 背景 Agent 的結果（`status: async_launched`、`agentId`）；Workflow 的結果 | 收到它的 `<task-notification>`，`<status>` 不是 `running`；或用 `TaskStop` 停掉 |
| `shell` | 背景 Bash 的結果（`backgroundTaskId`），包括自動轉到背景的長指令 | 收到它的通知；用 `TaskStop` 停掉；或啟動滿 3 分鐘 |
| `monitoring` | Monitor 的結果（`taskId`、`timeoutMs`、`persistent`） | 收到 `Monitor expired` 的事件；用 `TaskStop` 停掉；或非 persistent 的過了 `timeoutMs` |

shell 只算 3 分鐘，和別台機器的 `background_shell_hold` 一樣：之後還開著的長駐 shell，例如 dev server 或 `gh-tickets-watch`，顯示 Idle，因為開著它的 session 只是在等外面的事，可以接新工作。

## 為什麼這樣做

- **為什麼改標題：** 自訂側邊欄讀得到的每個分頁資料只有標題；工作區的 `set-status` 不會進到側邊欄的資料。
- **為什麼用 hook，不用 launchd 定時檢查：** cmux 預設只讓 cmux 終端機裡的程式控制它，launchd 的程式不能改標題；hook 是 claude 的子程序，可以。hook 也只在回合結束時跑，不用一直輪詢。
- **為什麼用 rename：** Claude Code 用 OSC 設的標題會被 rename 設的自訂標題蓋過，所以後綴不會被 Claude Code 洗掉；`clear-name` 則回到 Claude Code 最後設的標題。

## 限制

- 後綴也會出現在上方分頁列的標題裡。
- 手動 rename 過的分頁：有背景工作時保留你取的名稱再接上後綴，但清掉後綴時會回到 Claude Code 設的標題，你取的名稱也跟著不見。
- 在跑的回合裡開的背景工作，要到回合結束才顯示；那段時間側邊欄本來就顯示 Running。
- Workflow 的結果欄位以 `taskId` 為主；本機還沒有實際的 Workflow 紀錄可以對照。

## 測試

```bash
python3 -B background-status/test-background-status.py
```

用假的 `cmux`（放在 `PATH` 最前面）和暫時的 HOME 跑，不會呼叫真的 cmux。涵蓋：三種工作的開始和結束，包括三種通知寫法、`running` 不算結束、`failed` 和 `killed` 算、`TaskStop` 停掉的不算；shell 的 3 分鐘、Monitor 的期限、persistent 的 Monitor 和 `Monitor expired` 事件；程序啟動前的工作不算；三種狀態的順序；下次檢查的時間；子代理的 transcript 和壞掉的行不算；改標題、狀態沒變不再改、換狀態、清掉後綴、沒有後綴時不動；shell 滿 3 分鐘後自動清掉；`SessionStart` 之後清掉舊後綴；`SessionEnd` 清掉；四種不動的情況和程序已經不在的紀錄；cmux 出錯和輸入不是 JSON 時 exit 0；安裝程式註冊三個 hook、重複執行只註冊一次、保留其他設定和檔案權限。
