# compact-language

- [用途](#用途)
- [安裝](#安裝)
- [行為](#行為)
- [為什麼需要它](#為什麼需要它)
- [測試](#測試)

## 用途

Claude Code 的 hook：壓縮對話時，讓摘要用使用者設定的語言寫，壓縮後再提醒一次回覆用什麼語言，讓 session 在壓縮後不會改用英文回覆（#85）。

## 安裝

```bash
just install-compact-language
```

把 `compact-language/compact-language` 複製到 `~/.claude/compact-language/compact-language`，並在 `~/.claude/settings.json` 註冊兩個 hook：`PreCompact`（不設 matcher，手動和自動壓縮都執行），以及 `SessionStart`、`matcher: compact`。其他設定保持不變。可以重複執行；腳本改了之後要再跑一次。已經在跑的 session 要重開才會載入。每台跑 Claude 的機器（Mac 和 modern-caffeine）都要裝。

語言取自同一個檔案的 `language` 設定，例如 `"language": "Traditional Chinese"`。沒有設定時 hook 什麼都不印，安裝程式也會提醒。

## 行為

| 事件 | 印出的內容 |
|---|---|
| `PreCompact` | 寫摘要的指示：摘要用設定的語言寫；指令、檔名、路徑、變數、識別碼、issue 和 PR 編號、commit、程式碼和別人的原話維持原樣；摘要裡寫明給使用者的回覆，以及 Slack、issue、PR 等給人看的文字，一律用這個語言 |
| `SessionStart`（壓縮後） | 一段提醒：剛壓縮過，之後的回覆和給人看的文字用設定的語言，必須照打的名稱維持原樣 |
| 收到的資料帶有 `agent_id`（子代理） | 不印任何內容，子代理的報告維持英文 |
| 沒有設定 `language`，或其他事件 | 不印任何內容 |

Claude Code 把 `PreCompact` hook 的輸出加進寫摘要的指示，把 `SessionStart` hook 的輸出加進壓縮後的對話。hook 出錯時只寫到 stderr，並以 exit 0 結束，不會擋住壓縮或啟動。

## 為什麼需要它

`language` 設定寫進系統提示，但壓縮的摘要預設用英文寫。壓縮後對話裡幾乎全是英文摘要，session 就常跟著改用英文回覆。sohoffice-lab 先在專案層級加了這兩個 hook（sohoffice/sohoffice-lab#205），實測手動 `/compact` 後摘要改成繁體中文；這裡把它做成全域的，語言改跟著 `language` 設定。

## 測試

```bash
python3 -B compact-language/test-compact-language.py
```

涵蓋：`PreCompact` 印出寫摘要的指示，`SessionStart` 印出提醒；子代理、其他事件、沒有設定語言時什麼都不印；輸入不是 JSON 時仍印出寫摘要的指示；設定檔壞掉時不印、只寫 stderr、exit 0；輸出在 10,000 字元的上限內；安裝程式註冊兩個 hook、保留其他設定和檔案權限、重複執行只註冊一次、註冊的指令能執行、沒有設定語言時提醒。
