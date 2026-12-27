# background-status

- [用途](#用途)
- [安裝](#安裝)
- [行為](#行為)
- [哪些工作算](#哪些工作算)
- [等 Owner 處理的請求](#等-owner-處理的請求)
- [為什麼這樣做](#為什麼這樣做)
- [限制](#限制)
- [測試](#測試)

## 用途

Claude Code 的 hook：本機 cmux 分頁裡的 session 回合結束後，它在背景開的 subagent、shell 或 Monitor 還在跑時，把這件事接在分頁標題後面，例如 `sohoffice-claude harness · shell`。cmux 對這種 session 只回報 Idle，背景 subagent 一呼叫工具又改報 Running（#122）；[agents-tree 側邊欄](../cmux-sidebar/README.md#本機-session-的背景工作)從標題讀出它，顯示 Waiting for subagent、Waiting for shell 或 Monitoring（#83）。別台機器上的 session 由 `scripts/remote_sessions.py` 在那台機器上照同樣的規則判斷，顯示同樣的三種狀態（#92）。

它也數回合最後一則回覆在「需要你做的事」底下留給 Owner 的請求，在標題最後加上 ` · owner <n>`，例如 `sohoffice-claude harness · shell · owner 2`；側邊欄把它畫成 session 名稱右邊的琥珀色數字 badge（#90）。

## 安裝

```bash
just install-cmux-sidebar        # 先裝看得懂後綴的側邊欄
just install-background-status
```

把 `background-status/background-status`、`owner_requests.py` 和 `background_work.py` 複製到 `~/.claude/background-status/`，並在 `~/.claude/settings.json` 註冊 `Stop`、`StopFailure`、`Interrupt`、`SessionStart`、`SessionEnd`、`UserPromptSubmit` 六個 hook（`Interrupt` 需要 Claude Code 2.1.335 以上，較舊的版本不會觸發它）。其他設定保持不變。可以重複執行；腳本改了之後要再跑一次。已經在跑的 session 在下一個回合就會用到，不用重開。

只裝在 Mac：它改的是 cmux 的分頁標題，cmux 只在 macOS 上。先裝側邊欄，是因為舊版側邊欄會把後綴當成 session 名稱的一部分。

## 行為

| 事件 | 做什麼 |
|---|---|
| `Stop`（回合結束） | 讀 transcript，算出還在跑的背景工作，再數這一回合回覆裡的請求，把標題改成 `<原標題>[ · <狀態>][ · owner <n>]`；兩者都沒有時，標題帶著後綴就清掉，回到 Claude Code 自己設的標題 |
| `StopFailure`（回合因 API 錯誤結束）、`Interrupt`（回合被中斷，例如按 Esc） | 這兩種結束沒有 `Stop`，所以同樣再算一次背景工作和請求數；請求數通常是 0，見[回覆的來源](#等-owner-處理的請求) |
| `UserPromptSubmit`（新的回合開始，包括背景工作結束喚醒 session） | 清掉後綴，所以標題帶著背景工作就代表回合已經結束；標題沒有後綴就不改 |
| `SessionStart` | 3 秒後再算一次（等 cmux 先把新 session 記到這個分頁），清掉上一個程序留下的後綴 |
| `SessionEnd` | 清掉後綴 |

- **背景工作一次只顯示一種**，順序是 subagent、shell、monitoring。
- **改標題：** `cmux tab-action --action rename`；清掉用 `clear-name`。兩者只改這個 hook 所在的分頁（`CMUX_SURFACE_ID`）。
- **之後再算一次：** 長駐的背景 shell 滿 3 分鐘、有期限的 Monitor 到期時，不會有事件喚醒 session，所以 hook 留下一個脫離的程序，到那個時間再算一次。背景工作結束時 Claude Code 會喚醒 session，那個回合的 `Stop` 就會更新標題。延後的檢查可能在回合進行中執行，所以它只更新或清掉標題上的背景工作，標題沒有時不加。請求數也一樣，標題沒有時不加，因為 Owner 可能已經[從側邊欄清掉它](../cmux-sidebar/README.md#等-owner-處理的請求)（#124）；只有 `SessionStart` 之後的那一次會加。
- **不動的情況：** 子代理（輸入帶 `agent_id`）；設了 `CMUX_CLAUDE_HOOKS_DISABLED=1`（`run-review.sh` 替審查程式設的）；不在 cmux 分頁裡；或 cmux 記在這個分頁上的不是這個 session，例如分頁裡的工具另外跑的 `claude -p`。cmux 的紀錄在 `~/.cmuxterm/claude-hook-sessions.json`，hook 也用它確認那個 claude 程序還在。
- hook 出錯時只寫 stderr，並以 exit 0 結束，不會擋住回合、啟動或結束。

## 哪些工作算

只算這個 claude 程序啟動之後開的工作（cmux 紀錄的 `pidStartSeconds`）；之前的程序開的工作已經跟著它結束了。

判斷規則在 `background_work.py`，本機的 hook 和別台機器共用：別台機器上的 session 由 `scripts/remote_sessions.py` 把 `remote_status.py` 連同 `background_work.py`、`owner_requests.py` 透過 SSH 送到那台，讀同一份 transcript；程序的啟動時間取 agent-deck 的 tmux session（以完整名稱比對，`=<名稱>:`）裡，離 pane 的程序最近的 claude 程序（pane 的程序本身也算，所以包在外面的 shell 不算，它跑的 `claude -p` 也不算），用 `ps` 的 `lstart`；找不到時改用 agent-deck 的結果，見 [cmux 側邊欄 README](../cmux-sidebar/README.md#別台機器上的-session)。

| 狀態 | transcript 裡的開始 | 什麼時候不再算 |
|---|---|---|
| `subagent` | 背景 Agent 的結果（`status: async_launched`、`agentId`）；Workflow 的結果；`SendMessage` 叫醒已經結束的背景 agent（`resumedAgentId`） | 收到它的 `<task-notification>`，`<status>` 不是 `running`，`<note>` 也沒有說它還會繼續做；或用 `TaskStop` 停掉 |
| `shell` | 背景 Bash 的結果（`backgroundTaskId`），包括自動轉到背景的長指令 | 收到它的通知；或用 `TaskStop` 停掉。長駐的 shell 啟動滿 3 分鐘也不再算 |
| `monitoring` | Monitor 的結果（`taskId`、`timeoutMs`、`persistent`） | 收到 `Monitor expired` 的事件；用 `TaskStop` 停掉；或非 persistent 的過了 `timeoutMs` |

背景 agent 的回合結束後，有兩種情況還會繼續做：它自己開的 shell 或 Monitor 還在跑，或給它的訊息太晚到、正要用那些訊息叫醒它。這時通知的 `<status>` 也是 `completed`，只有 `<note>` 說明；它真的結束時會再通知一次，所以這種通知不算結束（#126）。比對的是 Claude Code 2.1.358 的英文原句（`background_work.py` 的 `AGENT_GOES_ON`），改版後如果又誤顯示 Idle，先看這兩句有沒有變。

背景 agent 結束後可能又被 `SendMessage` 叫醒，所以被叫醒的 agent 以時間先後判斷：叫醒的時間晚於最後一次結束才算。結束通知會在 transcript 裡寫好幾份，有的晚寫但時間較早，所以比的是各行的時間，不是在檔案裡的位置。其他工作收到結束紀錄就不算，不比時間，因為剛啟動就結束的工作，結束通知的時間可能比啟動結果還早。

背景 shell 一直算到它結束：跑得久、會自己結束的 shell，例如審查、CI、建置或測試，session 在等它跑完（#112）。只有長駐的 shell 只算 3 分鐘，跟 agent-deck 的 `background_shell_hold` 相同，之後顯示 Idle，因為開著它的 session 只是在等外面的事，可以接新工作。本機和別台機器都一樣。

長駐的 shell 是指在等一個長駐程式的 shell。shell 會在最後一個指令結束時結束，所以只看最後一個指令：指令以換行（不含 `\` 續行）、`;`、`&&`、`||` 和單獨的 `&` 分開，取最後一段（最後一段只是 `wait` 時，它等的是前面所有在背景跑的指令，所以前面任何一段算長駐就算長駐；但最後一個 `kill`、`pkill` 或 `killall` 之前的指令可能已被停掉，不算；`kill -0` 只檢查程式還在不在，不算停掉），再取它 pipeline 的第一個程式，略過前面的變數設定、`npx`、`exec`、路徑和 `python -m` 這類前綴。這個程式符合 `background_work.py` 的 `LONG_LIVED` 清單時，才算長駐：`gh-tickets-watch`、`tail -f`（不帶 `--pid`）、`npm`/`pnpm`/`yarn`/`bun` 的 `dev`（套件管理員和 script 名稱之間可以有選項）、`start`、`serve`、`watch`、`preview`，`next dev` 這類 dev server、`vite`、`uvicorn`、`gunicorn`、`flask run`、`manage.py runserver`、`python -m http.server`、`rails server`，以及不帶 `-d`、`--wait`、`--abort-on-container-exit`、`--exit-code-from` 的 `docker compose up`。`tail -f` 的 pipeline 後面接著會自己結束的程式（`grep -m`、`grep -q`、`head`）時，不算長駐；dev server 的輸出可能在這些程式結束前就停了，所以它們後面接這些程式仍算長駐。指令取自 transcript 裡啟動它的 Bash 呼叫；讀不到指令的 shell 算到結束。清單沒列到的長駐程式會一直顯示 `shell`，把它加進清單即可。

## 等 Owner 處理的請求

[fleet-status](../fleet-status/README.md) 用同樣的 `owner_requests.py` 和 `background_work.py`，在 agent-deck web 的 Fleet 標出等 Owner 和背景工作還在跑的 session；改了其中一支，兩個元件都要重新安裝。同一個資料夾的 `deck_count.py` 負責 agent-deck 清單裡名稱前面的件數（#159），這個 hook 不用它，用它的是 fleet-status、session-watchdog 和 `scripts/` 裡啟動 session 的腳本。

`owner_requests.py` 數回覆裡留給 Owner 的請求，和 Owner 在「需要你做的事」底下看到的編號項目一樣多：

- 找「需要你做的事」、「需要你處理的事項」（兩者的「你」也可以是「您」，VS Code 擴充功能認同樣的寫法）或 "Actions required from you" 標題，前面可以有 `#`、可以是粗體、後面可以有冒號；有好幾個時取最後一個。
- 數標題底下不縮排、以 `<數字>. ` 開頭的行，到下一個標題或 `---` 為止。縮排的 `a.`、`b.` 選項不算。
- 沒有標題，或標題底下沒有編號項目，就是 0，不顯示 badge。

回覆的來源：

- `Stop` 用 hook 輸入裡的 `last_assistant_message`，就是這一回合的最後一則回覆。
- `StopFailure` 的同一個欄位是 API 錯誤訊息，不是回覆，所以是 0。
- `Interrupt` 沒有這個欄位，照下一項從 transcript 讀；中斷會在 transcript 留下一則使用者訊息（`[Request interrupted by user]`），所以通常是 0。
- 之後再算的檢查（長駐 shell 滿 3 分鐘、Monitor 到期、`SessionStart` 之後）沒有這個欄位，就從 transcript 最後 4 MB 往回找主線最後一則有文字的回覆；中間如果有 Owner 寫的訊息（不算 tool 結果、`<task-notification>`、別的 session 的訊息、系統加的訊息），就是 0。
- 別台機器上的 session 由 `scripts/remote_sessions.py` 把 `remote_status.py` 連同 `owner_requests.py` 透過 SSH 送到那台，照同樣的規則算。讀的 transcript 是 role-context hook 為那個 session 記下的當下對話，沒有紀錄時才用 agent-deck 列的那份，因為 agent-deck 的紀錄不會跟著 `/clear` 換（#93）；transcript 的修改時間、大小和 claude 程序的啟動時間都沒變時，那台不再讀它，沿用上次的結果，見 [cmux 側邊欄 README](../cmux-sidebar/README.md#別台機器上的-session)。

## 為什麼這樣做

- **為什麼改標題：** 自訂側邊欄讀得到的每個分頁資料只有標題；工作區的 `set-status` 不會進到側邊欄的資料。
- **為什麼用 hook，不用 launchd 定時檢查：** cmux 預設只讓 cmux 終端機裡的程式控制它，launchd 的程式不能改標題；hook 是 claude 的子程序，可以。hook 也只在回合結束時跑，不用一直輪詢。
- **為什麼用 rename：** Claude Code 用 OSC 設的標題會被 rename 設的自訂標題蓋過，所以後綴不會被 Claude Code 洗掉；`clear-name` 則回到 Claude Code 最後設的標題。

## 限制

- 後綴也會出現在上方分頁列的標題裡。
- 請求數只看回覆裡的標題文字：沒照溝通規則寫「需要你做的事」的回覆不會被數到。
- badge 反映的是最後一則回覆：背景工作結束喚醒 session 時，如果那則回覆沒有再列一次請求，或那個回合因 API 錯誤結束或被中斷，badge 就會消失，即使 Owner 還沒處理前一則的請求。
- 手動 rename 過的分頁：有背景工作時保留你取的名稱再接上後綴，但清掉後綴時（包括下一個回合開始時）會回到 Claude Code 設的標題，你取的名稱也跟著不見。
- 背景工作只在回合結束後顯示；回合進行中標題不帶這一段，側邊欄顯示 Running。
- 少數回合開始時沒有 `UserPromptSubmit`，例如別的 `Stop` hook 擋下結束、讓 session 繼續做：那個回合裡標題還帶著背景工作，側邊欄顯示 Waiting for …，而不是 Running。
- Claude Code 2.1.335 之前沒有 `Interrupt`：按 Esc 中斷的回合，背景工作要到下一個回合結束才再顯示。
- idle-guard 擋下的訊息也會清掉後綴；那則訊息沒有開始新的回合，背景工作要到下一個回合結束才再顯示。
- 說自己在等背景工作的 agent，少數之後不會再有通知（過去的紀錄裡 184 次有 4 次）：側邊欄會一直顯示 Waiting for subagent，直到它被 `TaskStop` 停掉或 session 重新啟動（#126）。
- Workflow 的結果欄位以 `taskId` 為主；本機還沒有實際的 Workflow 紀錄可以對照。

## 測試

```bash
python3 -B background-status/test-background-status.py
```

用假的 `cmux`（放在 `PATH` 最前面）和暫時的 HOME 跑，不會呼叫真的 cmux。涵蓋：三種工作的開始和結束，包括三種通知寫法、`running` 不算結束、agent 在等自己的背景工作或正被晚到的訊息叫醒時不算結束、`failed` 和 `killed` 算、`TaskStop` 停掉的不算；長駐 shell 的 3 分鐘、Monitor 的期限、跑得久的 shell 算到結束、讀不到指令的 shell 也一樣、長駐指令清單；persistent 的 Monitor 和 `Monitor expired` 事件；程序啟動前的工作不算；三種狀態的順序；下次檢查的時間；子代理的 transcript 和壞掉的行不算；改標題、狀態沒變不再改、換狀態、清掉後綴、沒有後綴時不動；長駐 shell 滿 3 分鐘後自動清掉；`SessionStart` 之後清掉舊後綴；`SessionEnd` 清掉；四種不動的情況和程序已經不在的紀錄；cmux 出錯和輸入不是 JSON 時 exit 0；數請求（三種標題、「您」的寫法、粗體標題、選項不算、到下一個標題或 `---` 為止、取最後一個標題、沒有標題或項目時是 0）；從 transcript 找最後一則回覆（tool 結果、通知、系統訊息和子代理不算 Owner 寫的，Owner 的文字或圖片算）；標題加上請求數、接在背景工作後面、沒有請求時清掉、輸入沒有回覆時讀 transcript；`UserPromptSubmit` 拿掉背景工作和請求數、沒有後綴時不改；`StopFailure` 和 `Interrupt` 重新加上背景工作；延後的檢查更新背景工作、標題沒有時不加，請求數也不加回、還在時保留，`SessionStart` 之後的檢查會加上請求數；安裝程式註冊六個 hook、重複執行只註冊一次、保留其他設定和檔案權限，並複製 `owner_requests.py` 和 `background_work.py`。

別台機器上的部分（`remote_status.py` 透過 SSH 執行、從 transcript 判斷背景工作、stamp 沒變時沿用）由 `scripts/test-remote-status.sh` 測，見[根目錄 README](../README.md#別台機器上的角色)。
