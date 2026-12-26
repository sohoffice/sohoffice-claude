# fleet-status

- [用途](#用途)
- [安裝](#安裝)
- [在 Fleet 看](#在-fleet-看)
- [行為](#行為)
- [為什麼這樣做](#為什麼這樣做)
- [限制](#限制)
- [測試](#測試)

## 用途

Claude Code 的 hook：agent-deck 的 session 回合結束時，在 `agent-deck web` 的 Fleet 標出它的狀態：

- 把請求留給 Owner：放進「Needs input」欄，卡片顯示請求內容；Owner 回覆後離開那一欄（#147、#149）。
- 沒有請求，但背景工作還在跑：放進「In progress」欄，和完全閒著的 session 分開（#149）。

`agent-deck web` 自己看不出來：它只把互動選單當成提問，而我們的 session 把請求寫在回覆最後的「需要你做的事」底下；卡片預設顯示的是建立 session 時的 `purpose`，看不出在等什麼。Command Center 的「NEEDS YOU」讀的是 conductor 的 `OPEN-ITEMS.md`，跟 session 無關，所以也不會列出它們。

## 安裝

```bash
just install-fleet-status
```

把 `fleet-status/fleet-status`、`background-status/owner_requests.py` 和 `background-status/background_work.py` 複製到 `~/.claude/fleet-status/`，並在 `~/.claude/settings.json` 註冊 `Stop`、`UserPromptSubmit`、`SessionStart`、`SessionEnd` 四個 hook，其他設定保持不變。可以重複執行；這三支腳本改了之後要再跑一次。已經在跑的 session 在下一個回合就會用到，不用重開。macOS 和 Linux 都能裝；hook 執行時 `agent-deck` 要在 `PATH` 上。

## 在 Fleet 看

打開 `agent-deck web` 的 Fleet，在「Status | Groups」切換鈕選 Status（預設是 Groups）。每個 session 依 `status` 註記分欄，等 Owner 的在「Needs input」欄，背景工作還在跑的在「In progress」欄，其他沒有註記的在「Untriaged」欄。Groups 檢視和左側清單也會在 session 底下顯示 `needs-input` 和請求內容，或 `in-progress`。

## 行為

| 事件 | 做什麼 |
|---|---|
| `Stop`（回合結束） | 回覆有留給 Owner 的請求：`status` 設為等 Owner，`headline` 設為第一個請求。沒有請求、背景工作還在跑：`status` 設為進行中。都沒有：清掉 hook 自己設的 |
| `UserPromptSubmit`（新的回合開始，包括背景工作結束喚醒 session） | 清掉 hook 自己設的註記 |
| `SessionStart`（啟動、`/resume`、`/clear`） | session 可能換了一段對話，所以從 transcript 再判斷一次；壓縮不算換對話，不動 |
| `SessionEnd`（session 結束） | 背景工作跟著程序結束，清掉進行中；等 Owner 的註記留著 |

- **怎麼數請求：** 用 `owner_requests.py`，和 cmux 側邊欄的請求數相同，見 [background-status 的說明](../background-status/README.md#等-owner-處理的請求)。
- **請求內容：** `headline` 是第一個請求的第一行，去掉粗體、行內程式碼和連結網址，最多 200 字；超過一個請求時前面加 `(1/<總件數>)`。
- **怎麼判斷背景工作：** 用 `background_work.py`，和 cmux 分頁標題相同，見 [background-status 的說明](../background-status/README.md#行為)；同時有請求時以等 Owner 為優先。長駐 shell 滿 3 分鐘、Monitor 到期時不會有新的回合，所以 hook 留一個程序到時候再判斷一次；它只會清掉進行中，不會設定別的，對話或 claude 程序換過就不動。
- **不動別人設的值：** `status`、`headline` 已經有別人設的值時，不覆蓋也不清除，兩者分開判斷。hook 寫的 `status` 是 `Waiting on you` 和 `In flight`，agent-deck 分別當成 `needs-input` 和 `in-progress` 的別名，畫面上顯示後者；只有這兩個寫法才是 hook 自己設的。`headline` 每次不同，所以 hook 把自己寫的記在 `~/.local/state/sohoffice-claude/fleet-status/<agent-deck session id>`，和對話、claude 程序一起；更新前先記下新舊兩個，更新失敗時下一個回合還認得。
- **一次只有一個在改：** 同一個 session 的 hook 和留到之後的判斷用 `<agent-deck session id>.lock` 輪流執行，所以後者不會清掉新的回合剛設的狀態。
- **不動的情況：** 不在 agent-deck 的 session 裡（沒有 `AGENTDECK_INSTANCE_ID`）；子代理（輸入帶 `agent_id`）；上層還有另一個 claude 程序，例如 session 用工具執行的 `claude -p`，它會繼承同一個 `AGENTDECK_INSTANCE_ID`。
- hook 出錯時只寫 stderr，並以 exit 0 結束，不會擋住回合或啟動。

## 為什麼這樣做

- **為什麼用註記：** Fleet 的 Status 檢視只依 `status` 註記分欄，不看 session 的執行狀態。註記用 `agent-deck session annotate --self` 寫，讀寫各約 50 ms（agent-deck v1.16.42 實測）。
- **為什麼不併進 background-status：** 它改的是 cmux 的分頁標題，只在 Mac 上有用；這個 hook 給 agent-deck 用，主要裝在 agent-host。

## 限制

- 只看得到 agent-deck 管理的 session；直接開在 cmux 裡的看不到。
- 沒照溝通規則寫「需要你做的事」的回覆不會被標出來。
- session 被強制終止、來不及執行 `SessionEnd` 時，會留在「In progress」，到下次啟動才清掉。
- 別人設了 `goal`、`state` 或 `decision` 註記的 session，agent-deck 的卡片改列那幾項，不顯示 `headline`；左側清單照常顯示。
- 註記反映的是最後一則回覆：背景工作結束喚醒 session 時，如果那則回覆沒有再列一次請求，註記就會消失，即使 Owner 還沒處理前一則的請求。
- idle-guard 擋下的訊息也會清掉註記；下一個回合結束時才再算。
- session 自己或別人設了 `status`（例如 `in-progress`）時，即使它在等 Owner，也留在那一欄；沒有別人設的 `headline` 時，卡片還是會顯示請求內容。

## 測試

```bash
python3 -B fleet-status/test-fleet-status.py
```

用假的 `agent-deck` 和 `claude`、暫時的 HOME 跑，不會碰到真的 agent-deck。涵蓋：有請求時設定狀態和請求內容、重複的回合不變、下一個回合開始時清掉；請求轉成純文字、總件數、過長時截斷；沒有請求時清掉；背景工作還在跑時設為進行中、有請求時以請求為優先、`SessionEnd` 時清掉、到期後自動清掉；留到之後的判斷遇到換過對話或程序、別人設的值、進行中的回合時不動，也不會清掉同時設的等 Owner 狀態；標題更新或清除失敗後，下一個回合仍能清掉；別人設的 `status`（包括 `needs-input`、`in-flight`）和 `headline` 不動；`SessionStart` 照 transcript 重算、`/clear` 後清掉、壓縮不動；上層還有 claude、子代理、不在 agent-deck 裡時完全不呼叫 agent-deck；輸入不是 JSON、agent-deck 出錯或不存在時 exit 0；安裝程式重複執行只註冊一次、保留其他設定和檔案權限。
