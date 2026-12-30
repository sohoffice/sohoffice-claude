# skills-sync

- [用途](#用途)
- [安裝](#安裝)
- [每次執行做什麼](#每次執行做什麼)
- [紀錄](#紀錄)
- [測試](#測試)
- [限制](#限制)

## 用途

讓一台機器的全域 skills 和全域規則（`~/.claude/CLAUDE.md` 等，見[根目錄 README](../README.md#部署全域-skills)）自動跟上 sohoffice-claude 最新的 `main`，不用有人在那台機器上執行 `just deploy-skills`。

起因：antoninus 的 harness 搬到 agent-host（sohoffice/sohoffice-lab#116），而 orchestrator 等 session 還在 Mac 上。`just deploy-skills` 只部署到執行它的那台機器，所以 harness 合併的全域 skill 改動，沒有人會部署到 Mac（Owner 2026-12-05 決定，#50）。

## 安裝

在要同步的那個主 clone 裡執行：

```sh
just install-skills-sync
```

- 把 `skills-sync` 複製到 `~/.claude/skills-sync/skills-sync`；同步的對象是執行安裝的那個 clone，所以要在主 clone 執行，不要在 worktree 執行。
- 安裝服務 `local.skills-sync`：載入時執行一次，之後每 10 分鐘一次。macOS 上是 launchd agent，Linux 上是 systemd 使用者 timer，都由 `scripts/service.sh` 產生，見根目錄 README 的〈[常駐服務](../README.md#常駐服務)〉。
- 重複執行沒有問題；改了 `skills-sync` 之後要再執行一次。

## 每次執行做什麼

1. 主 clone 不在 `main`，或有還沒 commit 的追蹤檔案改動：記一行「skipped」就結束，不動 clone。
2. `git fetch origin main`，落後的話 fast-forward 到 `origin/main`。本機的 `main` 有 `origin/main` 沒有的 commit（超前或分岔）時不部署，記下原因、結束，所以只會部署已經在遠端 `main` 上的內容。
3. HEAD 不是上次成功部署的 commit 時，執行 `scripts/skills.sh deploy`，跟 `just deploy-skills` 一樣：`~/.claude/skills` 或部署出去的全域規則在上次部署後被 repo 以外的方式改過時會停下來，不會用 `force`。成功才記下這個 commit（`~/.claude/skills-sync/deployed-commit`），所以停下來的部署，下次執行會再試，直到有人處理那些改動。

執行中的 session 不會自己重讀 skill；harness 廣播時要說明，另一台機器上的部署會在 10 分鐘內完成（harness skill 的〈Message content〉）。

## 紀錄

`~/.claude/skills-sync/skills-sync.log`，只在有動作時寫：`updated <舊>..<新>`、`deployed <commit>: <數量> skills and CLAUDE.md`、`skipped: …`，或 fetch、fast-forward、部署失敗的原因。什麼都不用做的時候不寫。

## 測試

```sh
skills-sync/test-skills-sync.sh
```

用暫時的 bare repo 和 clone，`scripts/skills.sh` 換成記錄部署次數的 stub，不碰 `~/.claude`，也不連網路。真正的 `scripts/skills.sh` 由 `scripts/test-skills.sh` 測試。

## 限制

- 只部署全域 skills 和全域規則；其他項目（md-preview、session-watchdog、`gh-tickets` 等）的安裝仍要手動執行。`gh-tickets`、`doc-items` 和 `run-deck-up` 是連到主 clone 的 symlink，主 clone 更新後就跟著更新。
- 部署停下來時只寫紀錄，不另外通知；`just check-skills` 和每天的檢查（根目錄 README 的〈每天檢查〉）會看到同樣的差異。
- fetch 用主 clone 自己的 git 設定和憑證；在 macOS 上，launchd 以登入使用者的身分執行，可以用鑰匙圈裡的憑證。
