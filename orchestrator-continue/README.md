# orchestrator-continue

- [用途](#用途)
- [安裝](#安裝)
- [用法](#用法)
- [專案設定](#專案設定)
- [運作方式](#運作方式)
- [什麼會取消它](#什麼會取消它)
- [測試](#測試)

## 用途

讓協調者做完一件事之後，自己清空對話，接著做下一件事，不必等 Owner 打 `/clear` 再告訴它下一步。

協調者在一輪的最後一步執行它，並把下一件事寫進一個檔案。它馬上脫離工作階段，在背景依序：

1. 等這一輪結束。
2. 給人一段緩衝時間插手。
3. 避開專案的夜間停工時段。
4. 在工作階段裡執行 `/clear`。
5. 把下一件事送進新的對話。

全域 skill `orchestrator-continue` 說明協調者什麼時候執行它、交接的內容要寫什麼。各專案的工作規則訂出停止點和下一件事從哪裡來。

可以在兩種環境使用：

- **cmux 分頁：** 有 `CMUX_SURFACE_ID` 時，用 `cmux send` 和 `cmux paste`。
- **agent-deck 的工作階段：** 有 `AGENTDECK_INSTANCE_ID` 時，用 `agent-deck session command` 和 `agent-deck session send`。

macOS 和 Linux 都能用。只用 Python 標準函式庫和 `ps`。

## 安裝

```bash
just install-orchestrator-continue
```

把 `orchestrator-continue/orchestrator-continue` 連結到 `~/.local/bin/`。每台跑協調者的機器都要安裝。

## 用法

```text
orchestrator-continue --next-file <檔案> [--now] [--grace 秒數] [--settle 秒數]
orchestrator-continue --status
orchestrator-continue --cancel
```

- `--next-file`：下一件事，英文；`-` 代表從標準輸入讀。
- `--now`：跳過緩衝時間和夜間停工時段，用在 Owner 剛說「繼續」的時候。仍然會等這一輪結束。
- `--grace`：緩衝時間，預設用專案的設定，沒有設定就是 600 秒。
- `--settle`：等這一輪結束的上限，預設 300 秒。超過就放棄，因為工作階段還在做事。
- `--status`：顯示等待中的那一次和記錄的最後幾行。
- `--cancel`：停掉等待中的那一次。

要在專案的 git checkout 裡執行。每個工作階段同時只有一次在等待，新的會取代舊的。狀態和記錄放在 `<git common dir>/claude-continue/`，以分頁或工作階段的 ID 命名：`.pid`、`.log`，以及要送出的訊息 `.md`。

## 專案設定

可以在 `<repository>/.claude/orchestrator-continue.json` 設定：

```json
{
  "grace": 600,
  "quietHours": ["22:00", "08:00"],
  "timezone": "Asia/Taipei",
  "instructions": "Choose the next piece of work as the way-of-working skill says."
}
```

| 欄位 | 意思 | 沒設定時 |
| :--- | :--- | :--- |
| `grace` | 緩衝秒數 | 600 |
| `quietHours` | 夜間停工時段，開始和結束，可以跨過午夜 | 沒有停工時段 |
| `timezone` | 停工時段用的時區，IANA 名稱 | 機器的時區 |
| `instructions` | 加在新對話訊息裡的說明，例如挑下一件事的規則在哪 | 不加 |

## 運作方式

1. **等這一輪結束。** 下面三個條件連續兩次檢查都成立（每 15 秒一次），而且中間對話紀錄沒有寫入，就算這一輪結束：
   - Claude Code 自己的紀錄 `~/.claude/sessions/<pid>.json` 說工作階段 `idle`。回覆中是 `busy`；背景的子代理或命令在跑時是 `shell`（2026-12-14 在 Mac 上實測）。
   - 沒有 Bash 工具的命令在跑。
   - 在 agent-deck 裡，輸入框是空的。
2. **緩衝時間。** 期間有任何動作就取消，見下一節。
3. **夜間停工時段。** 時段內一樣持續檢查，有動作就取消。
4. **清空。**
   - 送出 `/clear`，再確認 Claude Code 紀錄裡的 `sessionId` 換成新的。60 秒內沒換，就什麼都不送，並寫進記錄。
   - 確認後送出訊息。訊息開頭說明它是怎麼來的，也說明它不是 Owner 傳的；接著是專案的 `instructions`，最後是協調者寫的下一件事。
   - 送不出去會重試 120 秒；還是不行，就改送一行，指向存著訊息的檔案。

cmux 遇到輸入框裡有草稿、或有問題對話框開著時，會拒絕送出。所以 Owner 正在打字時，`/clear` 不會送出去，這一次就此結束，什麼都不送，記錄裡會寫明。

Claude 程序的找法：在 cmux 裡用 `CMUX_CLAUDE_PID`；在其他環境，從自己往上找 `ps` 裡第一個 `claude` 程序。不需要用 agent-deck 的 ID 去 `/proc` 裡找，所以沒有用到 session-watchdog 的那段查法。

## 什麼會取消它

從這一輪結束到清空之前，以下任何一件事都會取消它：

- Claude Code 說工作階段不是 `idle`：有人傳訊息、收到別的工作階段的訊息、子代理或背景命令在跑。
- 對話紀錄或子代理的紀錄寫入了使用者、助理或佇列的項目，或者紀錄出現、消失、變短。Claude Code 在兩輪之間自己寫的項目不算，例如閒置摘要、標題、檔案歷史快照。
- 對話換了，例如有人自己打了 `/clear`。
- 有 Bash 命令在跑。
- 在 agent-deck 裡，輸入框不是空的。
- Claude 程序結束。
- 又啟動了新的一次，或執行了 `--cancel`。

被取消後，協調者在下一個「結束時沒有工作在跑」的輪次再啟動一次。

## 測試

```bash
python3 orchestrator-continue/test-orchestrator-continue.py
```

用假的 `cmux` 和一個代替 Claude 的程序，測試以下各項：

- 時段判斷，包含跨過午夜。
- 找 Claude 程序和 Bash 命令。
- 判斷對話紀錄裡的哪些項目算是動作。
- 完整流程：
  - 緩衝之後清空並送出。
  - 緩衝期間有訊息或忙碌時會取消。
  - `--now` 會跳過緩衝和停工時段。
  - 停工時段會讓它等著。
  - 新的一次會取代舊的。
  - 輸入框有草稿、`/clear` 被拒絕時，不會清空也不會送出。
  - 清空沒成功時不會送出。
  - 送不出去時改送一行。
  - Claude 程序結束時會取消。
  - 錯誤的用法會被拒絕。
