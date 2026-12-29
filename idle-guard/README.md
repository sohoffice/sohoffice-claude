# idle-guard

- [用途](#用途)
- [安裝](#安裝)
- [行為](#行為)
- [怎麼分辨 Owner 輸入的提示](#怎麼分辨-owner-輸入的提示)
- [費用怎麼算](#費用怎麼算)
- [測試](#測試)

## 用途

Claude Code 的 `UserPromptSubmit` hook：對話閒置超過 1 小時後，主對話的提示快取已經過期，下一句話會把整段對話重新寫入快取（通常 8 萬到 30 萬詞元，以 Opus 5.5 計約 US$0.6–2.4）。hook 先擋下 Owner 在這時送出的第一句話，不呼叫模型，說明要重寫多少詞元、約多少錢，並建議改用 `/clear` 開新對話（#56）。

## 安裝

```bash
just install-idle-guard
```

把 `idle-guard/idle-guard` 複製到 `~/.claude/idle-guard/idle-guard`，並在 `~/.claude/settings.json` 註冊為 `UserPromptSubmit` hook。其他設定（包括其他 `UserPromptSubmit` hook，例如 background-status）保持不變。可以重複執行；腳本改了之後要再跑一次。已經在跑的 session 要重開才會載入。每台跑 Claude 的機器（Mac 和 modern-caffeine 的 agent 帳號）都要裝。

## 行為

| 情況 | 結果 |
|---|---|
| 上一次回覆在 1 小時內 | 放行 |
| 上一次回覆超過 1 小時，Owner 送出一句話 | 擋下，說明閒置多久、要重寫的詞元數和費用，建議 `/clear` |
| 被擋下後 10 分鐘內，同一個 session 再送一次（內容不限） | 放行 |
| 被擋下超過 10 分鐘才再送 | 還是閒置的話，再擋一次 |
| 主對話最後一次壓縮之後還沒有新的回覆，不論閒置多久 | 放行 |
| 從遠端（Remote Control：claude.ai/code 或手機）送出的提示 | 放行 |
| slash command（例如 `/clear`、`/compact`）、`!` 開頭的 shell 指令 | 放行 |
| Claude Code 自己送的提示：背景工作通知、排程、其他 session 的訊息 | 放行 |
| 腳本打進 session 的訊息：開頭是 `[小寫-名稱]` 或 `[agent-deck from:…]` | 放行 |
| 子代理（輸入帶有 `agent_id`）、新的對話（還沒有回覆） | 放行 |

擋下時，Claude Code 顯示 hook 的說明，後面接著 `Original prompt:` 和剛才送出的文字，可以從那裡複製再送。閒置時間從 transcript 裡主對話最後一則回覆算起。子代理的回覆不算；Claude Code 自己寫的 assistant 列（`model` 為 `<synthetic>`，例如 API 錯誤、用量上限或 `No response requested.`）也不算，因為它們沒有更新快取。被擋下的時間記在 `~/.local/state/sohoffice-claude/idle-guard/<session id>`，放行時刪掉。hook 出錯時只寫到 stderr，並以 exit 0 結束，不會擋下提示。

壓縮之後還沒有新回覆時放行，是因為對話已經縮小，而且摘要就是為了接著做（#130）。手動的 `/compact`、自動壓縮和 Claude Code 的 [idle compaction](https://code.claude.com/docs/en/settings-reference#idlecompaction) 都一樣。idle compaction 在閒置約 54 分鐘、快取過期前先壓縮對話；它預設要 200,000 詞元才觸發，`autoCompactWindow` 設成 200,000 時到不了，要在 `~/.claude/settings.json` 的 `env` 用 `CLAUDE_CODE_IDLE_COMPACT_MIN_TOKENS` 調低。大小不到門檻的對話，仍由這個 hook 提醒。

遠端送來的提示放行，是因為遠端不會顯示擋下的說明，Owner 只會覺得那句話沒有反應，也不知道要再送一次（#165）。代價是在遠端接著用閒置過久的對話時，不會先看到重寫快取的費用。

## 怎麼分辨 Owner 輸入的提示

hook 收到的輸入沒有欄位說明提示從哪裡來，transcript 的那一列也要在 hook 跑完後才寫入，所以只能看提示文字的開頭。2026-12-23 在本機實測：背景工作完成時，hook 收到以 `<task-notification>` 開頭的提示。其他開頭取自本機 transcript 裡 Claude Code 自己寫的提示：

- 以 `<` 開頭：背景工作通知（`<task-notification>`）、排程（`<scheduled-task`）等標籤
- `[SYSTEM NOTIFICATION`
- `Another Claude session sent a message`：其他 session 的訊息
- `The coordinator sent a message`
- `Your claude.ai usage limit has reset`

腳本用 `agent-deck session send` 打進 session 的訊息，在 hook 看來和 Owner 打的字一樣，所以也看開頭（#117）。以方括號括住的小寫名稱開頭、名稱裡至少有一個 `-` 的訊息會放行，例如這個 repo 的 session-watchdog 送的 `[session-watchdog]`、orchestrator-continue 的 `[orchestrator-continue]`，以及專案自己的腳本，例如 `[orchestrator-checkin]`。別的 agent-deck session 送來的 `[agent-deck from:<id>]` 也放行。這裡用的是格式而不是名稱清單，所以專案的腳本只要照這個格式開頭，不必把名稱加進這個 repo。`[x]`、`[todo]`、`[WIP]` 這類沒有 `-` 或有大寫字母的開頭仍然會擋。

提示是不是從遠端送來的，也沒有欄位可看，所以要兩個條件都成立：hook 的環境有 `CLAUDE_CODE_BRIDGE_SESSION_ID`（[官方文件](https://code.claude.com/docs/en/env-vars)：Remote Control 連線中才有），而且 transcript 最後 10 秒內有 `queue-operation` 列。遠端的提示會先進佇列再跑 hook，在閒置的 session 終端機打的字不會。後一個條件文件沒有寫，是 2026-12-29 從本機 transcript 量到的：hook 擋下的紀錄比佇列的列晚不到 0.5 秒。這一列約在提示進佇列 0.1 秒後才寫進檔案，hook 可能已經開始跑，所以準備擋下之前最多再等 1 秒；在本機打的提示只有會被擋下時才多等這 1 秒。Claude Code 改掉這個行為的話，遠端的提示會恢復成被擋下。cmux 和 agent-deck 的 session 都適用。

orchestrator-continue 在 `/clear` 之後送出的下一件工作進的是新對話，本來就不會被擋。Owner 自己打的話若剛好以 `<` 或上面的格式開頭，也會放行。

## 費用怎麼算

詞元數是最後一則回覆的 `input_tokens`、`cache_creation_input_tokens` 和 `cache_read_input_tokens` 相加，也就是那時整段對話的大小。費用是這些詞元的快取寫入價：Claude 訂閱的主對話用 1 小時快取，寫入價是基本輸入價的 2 倍；最後一則回覆只寫了 5 分鐘快取時用 1.25 倍。基本輸入價取自 [價目表](https://platform.claude.com/docs/en/about-claude/pricing)（2026-12-23），寫在 `idle-guard` 的 `BASE`；不在表上的模型只列詞元數。用訂閱時，這是同樣用量換算成 API 價格的金額，表示用量的大小。

## 測試

```bash
python3 -B idle-guard/test-idle-guard.py
```

涵蓋：閒置超過 1 小時擋下並列出詞元數和費用；1 小時內放行；擋下後 10 分鐘內放行一次，超過 10 分鐘再擋；Claude Code 自己送的提示、腳本打進 session 的訊息、slash command、`!` 指令、子代理和新對話放行，遠端送來的提示放行（包括佇列的列晚寫入檔案時）、Remote Control 連線中在本機打的照舊擋下，Owner 打的 `[x]`、`[todo]` 這類開頭仍會擋；子代理的回覆和 Claude Code 自己寫的 assistant 列不算；壓縮後還沒有新回覆時放行，有了新回覆就從那則回覆算起；5 分鐘快取和不認得的模型的算法；輸入或 transcript 壞掉時不擋；輸出在 10,000 字元的上限內；安裝程式只註冊一次、保留其他 hook 和設定檔權限，註冊的指令能執行。
