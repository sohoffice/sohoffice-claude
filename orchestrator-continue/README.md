# orchestrator-continue

- [用途](#用途)
- [安裝](#安裝)
- [用法](#用法)
- [專案設定](#專案設定)
- [運作方式](#運作方式)
- [滿意度調查要關掉](#滿意度調查要關掉)
- [送不出去時怎麼通知](#送不出去時怎麼通知)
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

- **cmux 分頁：** 有 `CMUX_SURFACE_ID`，而且 `CMUX_CLAUDE_PID` 是這個工作階段的 Claude 程序時，用 `cmux send` 和 `cmux paste`。
- **agent-deck 的工作階段：** 不符合上面的條件、但有 `AGENTDECK_INSTANCE_ID`，而且該工作階段的 tmux 窗格裡只有這一個 Claude 程序時，用 `agent-deck session command` 和 `agent-deck session send`。

macOS 和 Linux 都能用。只用 Python 標準函式庫和 `ps`。

## 安裝

```bash
just install-orchestrator-continue
```

把 `orchestrator-continue/orchestrator-continue` 連結到 `~/.local/bin/`。每台跑協調者的機器都要安裝。用 agent-deck 的機器還要裝 [fleet-status](../fleet-status/README.md)（`just install-fleet-status`），[送不出去時的通知](#送不出去時怎麼通知)靠它顯示。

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

`--status` 和 `--cancel` 只用分頁或工作階段的 ID 找那一次，不檢查 agent-deck 的窗格，所以 agent-deck 或 tmux 一時讀不到時也能用。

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
   - 在 agent-deck 裡，它看到的是閒置的輸入框。

   等待期間，只要有人傳訊息給這個工作階段，或對話換了（例如有人自己打了 `/clear`），就取消。傳訊息指的是：啟動之後對話紀錄裡出現了佇列項目，或不是工具結果的使用者項目。自動壓縮寫進去的摘要不算；人手動執行 `/compact` 會留下命令本身，仍然算（#161）。加 `--now` 時也一樣。
2. **緩衝時間。** 期間有任何動作就取消，見下一節。緩衝時間不計入電腦睡眠的時間：闔上筆電再打開，剩下的時間會照樣走完。

   工作階段閒置約 55 分鐘後，Claude Code 可能自己壓縮對話。這不算動作（#163）：壓縮進行時它回報 `busy`，但對話紀錄沒有寫入，結束時才一次寫進摘要。所以只有 `busy`（或 agent-deck 看到的不是閒置的輸入框）、沒有其他動作時，先等它回到閒置，超過 5 分鐘才取消；還沒回到閒置之前，不會清空。人手動執行 `/compact` 會留下命令本身，仍然取消。

   等這一輪結束和緩衝期間，剛好讀不到 Claude Code 的紀錄時（例如它正在改寫），那一次不算數，下一次再讀；連續 4 次都讀不到才取消。
3. **夜間停工時段。** 時段內一樣持續檢查，有動作就取消；閒置時的自動壓縮一樣不算。
4. **清空。**
   - 送出 `/clear`，再確認 Claude Code 紀錄裡的 `sessionId` 換成一個新的值。送出的指令還在跑時就開始每秒看一次 `sessionId`，一換就往下走；agent-deck 這時若還在確認畫面，就停掉它，不等它回報（#97）。指令結束後 60 秒內沒換，或讀不到紀錄，就什麼都不送，並寫進記錄。指令的結果先於 `sessionId` 判斷：cmux 的 `/clear` 回報失敗時，就此結束，什麼都不送：這時對話若換了，是人自己清空的。agent-deck 則看 `session command --json` 的結果：`ok` 是 `true` 才算送出；失敗時，`code` 是 `verify_timeout`，或 `steps` 裡有 `submitted`（例如送出後才看到對話框的 `dialog_open`），代表已經送出、只是沒看到結果，所以再看 10 秒的 `sessionId`；`code` 是 `type_mismatch` 時，照下面說的看過輸入框再決定；其他失敗（例如有草稿時的 `composer_draft`）和讀不懂的結果，都就此結束，什麼都不送。
   - 確認後送出訊息。訊息開頭說明它是怎麼來的，也說明它不是 Owner 傳的，以及它可能被標成貼上的文字（agent-deck 送出的訊息會包在 `<pasted_content>` 裡），但仍然是要接著做的事；接著是專案的 `instructions`，最後是協調者寫的下一件事。
   - 每次送出之前，都確認 Claude 程序還在、對話沒有再換，而且新對話裡除了 `/clear` 之外還沒有任何訊息或回覆；不符合就停下，不再送。例如 Owner 在清空後馬上 `/resume` 到別的對話：這時記錄裡會寫明對話已經清空，以及下一件事存在哪個檔案。
   - 讀不到 Claude Code 的紀錄時（例如它剛好在改寫），先不送，隔一下再讀，最多等 120 秒。
   - cmux 送不出去時，在上面的條件下重試 120 秒；還是不行，就改送一行，指向存著訊息的檔案。cmux 遇到草稿會拒絕送出，所以失敗代表沒有留下東西。
   - agent-deck 送出失敗時，只有錯誤以 `input prompt unavailable; no keys typed` 結尾才重試，條件和 cmux 一樣，也是 120 秒（#170）：它在打第一個字之前就看不到可用的輸入框（例如看到選單），所以沒有留下東西。每次都把它當時看到的 `status` 和 `substate` 寫進記錄，方便查原因。120 秒後仍不行就放棄，不改送一行，因為同一個檢查也會擋下那一行。
   - agent-deck 的其他失敗都不重送：訊息可能其實已經進了佇列或打進輸入框，重送會送兩次。
   - 放棄時，記錄裡會寫明訊息檔案在哪，並[通知 Owner](#送不出去時怎麼通知)。

cmux 遇到輸入框裡有草稿、或有問題對話框開著時，會拒絕送出；agent-deck 的 `session command` 遇到草稿也會拒絕 `/clear`。所以 Owner 正在打字時，`/clear` 不會送出去，這一次就此結束，什麼都不送，記錄裡會寫明。緩衝期間的草稿不會取消它：agent-deck 有草稿時回報的也是閒置的輸入框，cmux 則看不到草稿。

Claude 程序的找法：從自己往上找 `ps` 裡第一個 `claude` 程序。不需要用 agent-deck 的 ID 去 `/proc` 裡找，所以沒有用到 session-watchdog 的那段查法。

要用 cmux 還是 agent-deck：環境變數會往下繼承，所以從 cmux 分頁裡啟動的 agent-deck 工作階段，也會帶著那個分頁的 `CMUX_SURFACE_ID`。因此只有 `CMUX_CLAUDE_PID` 正好是上面找到的 Claude 程序時才用 cmux。`AGENTDECK_INSTANCE_ID` 也會繼承，所以用 agent-deck 之前，先用 `agent-deck session show --json` 找到工作階段的 tmux，再用 `tmux list-panes` 確認這個 Claude 程序在它的窗格裡，而且那些窗格底下沒有別的 Claude 程序。有第二個時（例如分割窗格再開一個，或從 Claude 裡再啟動 Claude），它們帶著同一個 ID，`/clear` 可能送到另一個，所以拒絕執行。都不符合也拒絕執行。

在 agent-deck 裡，Claude Code 的主題是 `dark-ansi` 時，`/clear` 後面的灰色參數提示 `[name]` 會被 agent-deck（1.16.41 實測，1.16.45 的程式碼相同）當成別人打的字，所以每次都回報 `type_mismatch`，把 `/clear ` 留在輸入框裡不送出。遇到這個結果時，orchestrator-continue 用 tmux 自己看一次輸入框：游標緊接在 `/clear ` 後面、後面的字都是灰色（dim）的提示、輸入框只有這一行，而且沒有人在往回捲動畫面，才按下 Enter；只要有一項不符合，就當成有人打了字，什麼都不送，輸入框也不動（#157）。在 cmux 裡沒有這個問題。

另外，Claude Code 2.1.355 之後，`/clear` 已經生效，agent-deck（1.16.41 實測，1.16.46 的版本說明也沒有提到修正）仍等滿 2 分鐘才回報 `verify_timeout`。所以 orchestrator-continue 不等它回報，看到 `sessionId` 換了就送出下一件事（#97）。

對話紀錄的位置：啟動時從 Claude Code 的紀錄取得 `sessionId` 和 `cwd`，在 `~/.claude/projects/` 下用 `cwd` 推算的資料夾裡找；找不到就在所有專案資料夾裡找，還是沒有就拒絕執行，因為看不到對話紀錄就無法發現有人說話。session-watchdog 也從同一份紀錄推算路徑，但兩支腳本分開安裝，找不到時的做法也不同（它改用 agent-deck 記下的路徑），所以這十幾行不共用。

## 滿意度調查要關掉

Claude Code 的滿意度調查（`How is Claude doing this session?`）可能在 `/clear` 之後約 2 秒跳出，而且不會在重試的 120 秒內自己消失。agent-deck 把它當成開著的選單，每次都不打字，所以下一件事送不出去（#172）。

因此使用 orchestrator-continue 的機器，都要在 `~/.claude/settings.json` 的 `env` 設 `"CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY": "1"`。執行中的 session 也會生效，不必重新啟動。不要為此改用 `DISABLE_TELEMETRY` 或 `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`，它們關掉的不只調查。

其他選單仍可能擋住送出，由上面的重試和下一節的通知處理。

## 送不出去時怎麼通知

`/clear` 之後，下一件事可能沒有送到時，工作階段會閒置在空的對話裡，所以除了寫進記錄，也讓 Owner 看得到，內容包含存著下一件事的檔案路徑（#170）：

| 工作階段在哪裡 | 怎麼顯示 | 什麼時候消失 |
| :--- | :--- | :--- |
| cmux 分頁 | `cmux notify`：桌面通知，側邊欄標出那個分頁 | 看過那個分頁之後 |
| agent-deck | `fleet-status --ask`：名稱前面加上 `(1)`，Fleet 把它放進「Needs input」欄並顯示內容 | 下一個回合開始時 |
| agent-deck，另有 `@agent-deck` 或 `@<機器>` 的 cmux 分頁或分身 | 同上，分頁也顯示 badge，分身的名稱和 Fleet 卡片也一樣 | 同上 |

- **會通知：** 每次送出都失敗、agent-deck 的失敗看不出有沒有送到、Claude 程序結束、一直讀不到紀錄，以及 `/clear` 已送出卻沒看到對話換掉。
- **不通知：** 有人已經接手，也就是對話又換了，或新對話裡已經有訊息或回覆；`/clear` 被拒絕，這時對話沒有清空；還沒清空就取消。
- 通知失敗時再試 3 次，每次之前都先確認沒有人接手，結果都寫進記錄；沒有安裝 fleet-status 時，只寫進記錄。

## 什麼會取消它

從這一輪結束到清空之前，以下任何一件事都會取消它。這一輪還沒結束時，有人傳訊息或對話換了，也會取消，見〈運作方式〉第 1 步。

- Claude Code 說工作階段既不是 `idle` 也不是 `busy`，例如背景命令在跑時的 `shell`；或 `busy` 超過 5 分鐘。有人傳訊息或收到別的工作階段的訊息時，對話紀錄會馬上寫入，由下一項取消，不必等 5 分鐘。
- 對話紀錄或子代理的紀錄寫入了使用者、助理或佇列的項目，或者紀錄出現、消失、變短。Claude Code 在兩輪之間自己寫的項目不算，例如閒置摘要、標題、檔案歷史快照、自動壓縮的摘要。
- 對話換了，例如有人自己打了 `/clear`。
- 有 Bash 命令在跑。
- 在 agent-deck 裡，它回報的狀態不是閒置的輸入框，超過 5 分鐘。記錄寫的是 agent-deck 回報的狀態，不一定是真正的原因：它曾把正在回覆訊息的工作階段報成 `model-unavailable`。
- Claude 程序結束。
- 又啟動了新的一次，或執行了 `--cancel`。

被取消後，協調者在下一個「結束時沒有工作在跑」的輪次再啟動一次。

## 測試

```bash
python3 orchestrator-continue/test-orchestrator-continue.py
```

用假的 `cmux`、假的 `agent-deck` 和一個代替 Claude 的程序，測試以下各項：

- 時段判斷，包含跨過午夜。
- 找 Claude 程序和 Bash 命令，以及選 cmux 或 agent-deck（含 Claude 程序不在該 agent-deck 工作階段、或那裡還有別的 Claude 時拒絕）。
- 設定檔的檢查。
- 判斷對話紀錄裡的哪些項目算是動作、傳訊息，或新對話已經用過。
- 完整流程：
  - 緩衝之後清空並送出。
  - 這一輪結束前有人傳訊息、或對話換了時會取消，加 `--now` 也一樣。
  - 這一輪結束前自動壓縮時照常清空並送出，人手動壓縮時會取消；緩衝時間和夜間停工時段裡也一樣。
  - 緩衝期間有訊息或忙碌時會取消。
  - `--now` 會跳過緩衝和停工時段。
  - 停工時段會讓它等著。
  - 新的一次會取代舊的。
  - 輸入框有草稿、`/clear` 被拒絕時，不會清空也不會送出。
  - 清空沒成功、或清空後讀不到紀錄時不會送出。
  - 紀錄短暫讀不到時再讀一次，一直讀不到就取消或放棄。
  - 送不出去時改送一行，還是不行就通知 Owner；送出失敗但訊息其實已經到了時，不再送。
  - 清空或送出沒成功時通知 Owner，通知失敗時再試；有人已經接手時不通知，在兩次通知之間接手也一樣。
  - Claude 程序結束時會取消。
  - agent-deck：清空並送出、看到的不是閒置的輸入框時取消、`/clear` 被拒絕或結果讀不懂時不送（人接著自己清空也一樣）、`/clear` 停在輸入框裡時只在後面只有灰色提示時按 Enter、`/clear` 逾時但已清空時照常送出、逾時也沒清空時不送、窗格讀不到時 `--status` 和 `--cancel` 仍能用、沒打任何字就被拒絕時重試到送出為止且只送到一次、一直被拒絕時放棄並通知、重試期間有人用了新對話就停、其他送出失敗不重送、沒有安裝 fleet-status 時寫進記錄。
  - 錯誤的用法、錯誤的設定和找不到對話紀錄時會拒絕執行，而且不會停掉已經在等的那一次。
