# version-check

- [用途](#用途)
- [安裝](#安裝)
- [檢查什麼](#檢查什麼)
- [開票的規則](#開票的規則)
- [票裡寫什麼](#票裡寫什麼)
- [手動執行](#手動執行)
- [紀錄](#紀錄)
- [測試](#測試)
- [限制](#限制)

## 用途

每天檢查一次這台機器的模型和工具是不是最新的，落後時在這個 repo 開一張票。只用腳本，不呼叫模型；只回報，不升級。

起因：2026-12-30 才發現 `pr-review` 鎖定的 Codex 模型和 modern-caffeine 的 Codex CLI 都落後了，因為沒有東西會定期檢查（#180）。

## 安裝

在主 clone 裡執行，每台要檢查的機器各裝一次：

```sh
just install-version-check
```

- 把 `version-check` 複製到 `~/.claude/version-check/version-check`，並安裝服務 `local.version-check`（見根目錄 README 的〈[常駐服務](../README.md#常駐服務)〉）。
- 服務每小時啟動一次，當天檢查過就立刻結束。所以機器睡眠、關機或沒有網路而錯過時，一小時內會補上。
- 需要登入過的 `gh`（用來開票）和 `codex`（用來讀模型清單）。
- 重複執行沒有問題；改了 `version-check` 之後要再執行一次。

## 檢查什麼

| 項目 | 目前的值 | 和什麼比 |
| :--- | :--- | :--- |
| Codex reviewer 的模型 | 部署在這台機器的 `pr-review/reviewers.json` | `codex debug models` 列出的同系列最新版，例如 `sol` 只和 `sol` 比 |
| Claude Code、Codex CLI | `claude --version`、`codex --version` | npm 上 `@anthropic-ai/claude-code`、`@openai/codex` 的 `latest` |
| `opus`、`sonnet`、`haiku` 別名 | 最近 7 天的對話記錄裡，實際回覆過的同系列最新模型 | [Claude 官方模型頁](https://platform.claude.com/docs/en/about-claude/models/overview.md)的〈Claude API ID〉那一列 |

- 沒有登入或沒有網路時，`codex debug models` 會改印舊的清單，而且照樣成功。所以只有 Codex 記錄的取得時間在一天以內才採用，否則算查不到。
- 對話記錄只讀每個檔案的最後 256 KB，只取每則回覆的時間和模型名稱。
- 最近 7 天沒有用過的系列無法比較，只寫進紀錄，不算落後，也不算查不到。

## 開票的規則

- **落後：** 當天就開票，有兩個例外。還在等的期間只寫進紀錄，不寫進票裡，也不會讓開著的票關不掉。
  - **Claude Code：** 它會自己更新，所以同一個版本隔天還是落後才算。
  - **別名：** 只能從最近 7 天的對話記錄看出來，新模型剛發布時一定還是舊的，所以連續落後 8 天才算。別名落後通常是因為 Claude Code 太舊，那一項隔天就會開票。
- **查不到：** 不會當成最新。已經有開著的票時，當天就寫進去；沒有票時，同一項連續查不到、到第三天才開票，偶爾一次連不上不會開票，也不會讓落後的天數重算。
- **只有一張票：** 已經有開著的票就更新它，每台機器只改自己的那一段。兩台機器剛好同時開票時，留下較早的那張，其他的在下一次檢查時也會關掉。只認目前 `gh` 帳號自己開、內容有標記的票。
- **自動關閉：** 每一段都沒有要處理的項目之後，由最後更新的那台機器關閉。
- **決定先不更新時：** 讓票開著，加上 `waiting` label 並留言說明。直接關掉的話，隔天會再開一張。

## 票裡寫什麼

這個 repo 是公開的，所以票裡只有機器標籤、版本號和固定的說明文字：目前的值、最新的值、怎麼處理。錯誤訊息只寫在本機的紀錄裡，因為可能有路徑。機器標籤是 `~/.config/sohoffice-claude/machine` 的內容；沒有設定的機器寫 `Mac` 或 `Linux`，不寫主機名稱。

票的 label 是 `harness` 和 `P2`。

## 手動執行

```sh
version-check/version-check --dry-run   # 只印出結果，不開票，也不留紀錄
version-check/version-check --force     # 今天檢查過也再檢查一次，例如剛更新完，要讓票馬上反映
```

## 紀錄

- `~/.claude/version-check/version-check.log`：每天每一項一行，最後一行是票的處理結果。
- `~/.claude/version-check/state.json`：最近完成檢查的日期，和每一項從哪天開始落後或查不到。

GitHub 連不上時記下原因、以 1 結束，下一個小時再試。

## 測試

```sh
python3 -B version-check/test-version-check.py
```

用暫時的家目錄、固定的查詢結果和記憶體裡的 GitHub，不連網路，也不碰安裝的檔案。

## 限制

- 不檢查 `agy` 的模型：`pr-review` 目前不用它（#64）。
- Codex 的模型清單由 Codex CLI 取得，CLI 太舊時可能看不到新的模型；CLI 落後本身會列在票裡。
- 別名真的落後時，最多晚 8 天才會開票（見〈[開票的規則](#開票的規則)〉）。
- 官方模型頁或 npm 的格式改變時，那一項會變成查不到，要修改腳本。
- 兩台機器同時更新同一張票時，其中一台的那一段可能被蓋掉，隔天會再寫回去。
