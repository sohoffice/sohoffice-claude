# role-context

- [用途](#用途)
- [安裝](#安裝)
- [行為](#行為)
- [為什麼需要它](#為什麼需要它)
- [測試](#測試)

## 用途

Claude Code 的 SessionStart hook：每次 session 啟動、resume、`/clear` 和 compact 時，都把啟動工具交給它的角色提示再送進對話一次，讓每個角色 session 都清楚自己的角色。

## 安裝

```bash
just install-role-context
```

把 `role-context/role-context` 複製到 `~/.claude/role-context/role-context`，並在 `~/.claude/settings.json` 註冊為 SessionStart hook（不設 matcher，所以每種啟動方式都執行），其他設定保持不變。可以重複執行；腳本改了之後要再跑一次。已經在跑的 session 要重開才會載入。

## 行為

hook 往上找最近的 `claude` 程序，讀它原本的啟動參數（Linux 讀 `/proc/<pid>/cmdline`，macOS 讀 `sysctl kern.procargs2`，所以含空白的參數值會保持完整）：

| 情況 | 送進對話的內容 |
|---|---|
| 在 subagent 裡觸發（輸入帶有 `agent_id`），也就是 subagent 自己壓縮對話時 | 不送任何內容，也不記錄對話：角色屬於上層 session，不屬於 subagent（#120） |
| 有 `--append-system-prompt <文字>`（cmux、VS Code 擴充套件） | 那段文字 |
| 有 `--append-system-prompt-file <路徑>`（agent-deck） | 那個檔案的內容 |
| 兩者都沒有、是互動 session，而所在資料夾或上層有 `.claude/sessions.json` | 警告：列出專案的角色，要 session 在 Owner 指定角色前不開始工作，並提醒 Owner 用 `run-cmux-up --restart` 或 `run-deck-up` 重開 |
| 其他情況，包括 `claude -p` | 不送任何內容 |

有 `--name`（或 `-n`）的互動 session，hook 也記下它現在在哪段對話：寫到 `~/.local/state/sohoffice-claude/conversations/<transcript 資料夾>/<名稱>`，內容是對話 ID。每次啟動、`/clear`、`/resume` 和 compact 都會覆寫，所以記錄的永遠是 session 最後所在的那段。`run-deck-up` 和 `run-cmux-up` 接回角色時以它為準（#77）。

送進去的內容是一則加在對話尾端的訊息，不會改動系統提示，所以不會讓 prompt cache 失效。每次多花的只有角色提示本身的 token。hook 出錯時只寫到 stderr，並以 exit 0 結束，不會擋住 session 啟動。

## 為什麼需要它

`--append-system-prompt` 只在對話**建立**時生效。之後用 `--resume` 接回，會沿用建立當時存下的系統提示，新附加的內容會被忽略，加上 `--fork-session` 也一樣（#48 的驗證）。所以一段一開始不是用角色參數開的對話，即使之後用 `run-cmux-up --restart` 補上參數，也看不到角色提示。SessionStart hook 的 `additionalContext` 在 resume 時也會送到，因此由它負責每次把角色再送一次。

## 測試

```bash
python3 role-context/test-role-context.py
```

涵蓋：角色提示是文字、`=` 寫法、檔案；記錄對話（`--name`、`--name=`、`-n`，後來的覆寫先前的，沒有名稱、`claude -p`、格式不對的不記，名稱不能跳出資料夾，路徑和 `sessions_manifest.py` 讀的相同）；檔案讀不到；沒有角色但有 `sessions.json`（警告）；`claude -p`；什麼都沒有；讀取含空白的參數；hook 在 shell 底下時仍找到 claude；subagent 壓縮時不輸出也不記錄，主 session 每種啟動方式都照舊送出角色；安裝程式重複執行只註冊一次、保留其他設定。
