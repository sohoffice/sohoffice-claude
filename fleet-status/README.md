# fleet-status

- [用途](#用途)
- [安裝](#安裝)
- [在 Fleet 看](#在-fleet-看)
- [行為](#行為)
- [為什麼這樣做](#為什麼這樣做)
- [限制](#限制)
- [測試](#測試)

## 用途

Claude Code 的 hook：agent-deck 的 session 回合結束、把請求留給 Owner 時，在 `agent-deck web` 的 Fleet 把它放進「Needs input」欄；Owner 回覆後離開那一欄（#147）。

`agent-deck web` 自己看不出來：它只把互動選單當成提問，而我們的 session 把請求寫在回覆最後的「需要你做的事」底下。Command Center 的「NEEDS YOU」讀的是 conductor 的 `OPEN-ITEMS.md`，跟 session 無關，所以也不會列出它們。

## 安裝

```bash
just install-fleet-status
```

把 `fleet-status/fleet-status` 和 `background-status/owner_requests.py` 複製到 `~/.claude/fleet-status/`，並在 `~/.claude/settings.json` 註冊 `Stop`、`UserPromptSubmit`、`SessionStart` 三個 hook，其他設定保持不變。可以重複執行；這兩支腳本改了之後要再跑一次。已經在跑的 session 在下一個回合就會用到，不用重開。macOS 和 Linux 都能裝；hook 執行時 `agent-deck` 要在 `PATH` 上。

## 在 Fleet 看

打開 `agent-deck web` 的 Fleet，在「Status | Groups」切換鈕選 Status（預設是 Groups）。每個 session 依 `status` 註記分欄，等 Owner 的在「Needs input」欄，其他沒有註記的在「Untriaged」欄。Groups 檢視和左側清單也會在 session 底下顯示 `needs-input`。

## 行為

| 事件 | 做什麼 |
|---|---|
| `Stop`（回合結束） | 數回覆留給 Owner 的請求，有就設定 `status` 註記，沒有就清掉 hook 自己設的 |
| `UserPromptSubmit`（新的回合開始，包括背景工作結束喚醒 session） | 清掉 hook 自己設的註記 |
| `SessionStart`（啟動、`/resume`、`/clear`） | session 可能換了一段對話，所以從 transcript 的最後一則回覆再數一次；壓縮不算換對話，不動 |

- **怎麼數請求：** 用 `owner_requests.py`，和 cmux 側邊欄的請求數相同，見 [background-status 的說明](../background-status/README.md#等-owner-處理的請求)。
- **不動別人設的值：** `status` 已經有別的值時，不覆蓋也不清除。hook 寫的值是 `Waiting on you`，agent-deck 把它當成 `needs-input` 的別名，畫面上顯示 `needs-input`；只有這個寫法的值才是 hook 自己設的，所以不用另外記錄。
- **不動的情況：** 不在 agent-deck 的 session 裡（沒有 `AGENTDECK_INSTANCE_ID`）；子代理（輸入帶 `agent_id`）；上層還有另一個 claude 程序，例如 session 用工具執行的 `claude -p`，它會繼承同一個 `AGENTDECK_INSTANCE_ID`。
- hook 出錯時只寫 stderr，並以 exit 0 結束，不會擋住回合或啟動。

## 為什麼這樣做

- **為什麼用註記：** Fleet 的 Status 檢視只依 `status` 註記分欄，不看 session 的執行狀態。註記用 `agent-deck session annotate --self` 寫，讀寫各約 50 ms（agent-deck v1.16.42 實測）。
- **為什麼不併進 background-status：** 它改的是 cmux 的分頁標題，只在 Mac 上有用；這個 hook 給 agent-deck 用，主要裝在 agent-host。

## 限制

- 只看得到 agent-deck 管理的 session；直接開在 cmux 裡的看不到。
- 沒照溝通規則寫「需要你做的事」的回覆不會被標出來。
- 註記反映的是最後一則回覆：背景工作結束喚醒 session 時，如果那則回覆沒有再列一次請求，註記就會消失，即使 Owner 還沒處理前一則的請求。
- idle-guard 擋下的訊息也會清掉註記；下一個回合結束時才再算。
- session 自己或別人設了 `status`（例如 `in-progress`）時，即使它在等 Owner，也留在那一欄。

## 測試

```bash
python3 -B fleet-status/test-fleet-status.py
```

用假的 `agent-deck` 和 `claude`、暫時的 HOME 跑，不會碰到真的 agent-deck。涵蓋：有請求時設定、重複的回合不變、下一個回合開始時清掉；沒有請求時清掉；別人設的值（包括 `needs-input`）不動；`SessionStart` 照 transcript 重算、`/clear` 後清掉、壓縮不動；上層還有 claude、子代理、不在 agent-deck 裡時完全不呼叫 agent-deck；輸入不是 JSON、agent-deck 出錯或不存在時 exit 0；安裝程式重複執行只註冊一次、保留其他設定和檔案權限。
