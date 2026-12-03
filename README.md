# sohoffice-claude

- [簡介](#簡介)
- [內容](#內容)
- [目錄結構](#目錄結構)
- [部署全域 skills](#部署全域-skills)
- [在 agent-deck 啟動專案 session](#在-agent-deck-啟動專案-session)
- [在 cmux 啟動專案 session](#在-cmux-啟動專案-session)
- [新增項目](#新增項目)

## 簡介

使用 Claude Code 時好用的工具：VS Code 擴充套件、全域的 Claude Code skills 等。每個項目各自獨立，有自己的 README 說明用途與安裝方式。

## 內容

| 項目 | 類型 | 說明 |
|---|---|---|
| [全域 skills](skills/) | Claude Code skills | 所有專案共用的 skills（checkout、commit-pr、harness、pr-review、requirement-design、task-execution、task-planning、testing-document），以 `just deploy-skills` 部署到 `~/.claude/skills/` |
| [Claude Sessions](vscode/claude-sessions/README.md) | VS Code 擴充套件 | 在側邊欄列出目前專案所有 Claude Code session 與狀態（busy、需要回應、idle、未執行），點一下就切到該 session 的終端機 |
| [run-deck-up](scripts/run-deck-up) | 腳本 | 讀專案的 `.claude/sessions.json`，把宣告的 session 一次在 agent-deck 啟動起來；在專案資料夾執行 `run-deck-up` |
| [run-cmux-sessions-up](scripts/run-cmux-sessions-up) | 腳本 | 讀專案的 `.claude/sessions.json`，把宣告的 session 開成 cmux 一個 workspace 裡的分頁；在專案資料夾執行 `run-cmux-sessions-up` |
| [Markdown Preview Fluent](vscode/markdown-preview-fluent/README.md) | VS Code 擴充套件 | 調整內建 Markdown 預覽的樣式：白底、易讀的字體、左側 H1 到 H3 導覽，以及在預覽編輯器中用 Cmd+Left/Right 上一頁、下一頁 |
| [md-preview](md-preview/README.md) | 腳本 | 本機的唯讀檔案瀏覽器：左側檔案樹，Markdown 照 GitHub 排版（含 Mermaid 與大綱），由 launchd 常駐；Claude session 用它把檔案給 Owner 看，以 `just install-md-preview` 安裝 |
| [session-watchdog](session-watchdog/README.md) | 腳本 | 每 10 分鐘檢查 agent-deck 的 Claude session：subagent 或 session 本身的對話紀錄 20 分鐘沒有寫入、工作又還沒結束時，傳訊請那個 session 確認；由 launchd 執行，以 `just install-session-watchdog` 安裝 |

## 目錄結構

```text
skills/<skill>/      全域 Claude Code skill，部署到 ~/.claude/skills/<skill>/
scripts/            部署與檢查 skills 的腳本（skills.sh）、在 agent-deck 啟動 session 的腳本（run-deck-up、deck-up.py）、在 cmux 啟動 session 的腳本（run-cmux-sessions-up、cmux-sessions-up.py），以及兩者共用的 sessions_manifest.py
vscode/<擴充套件>/   VS Code 擴充套件
md-preview/         本機檔案瀏覽器 md-preview 與它的 launchd 設定，以 just install-md-preview 安裝
session-watchdog/   找出停住的 session 與 subagent 並通知該 session 的腳本與它的 launchd 設定，以 just install-session-watchdog 安裝
```

## 部署全域 skills

全域 skills 一律在 `skills/` 修改並 commit，再執行：

```sh
just deploy-skills
```

- 把 `skills/` 底下的每個 skill 複製到 `~/.claude/skills/`：repo 裡刪除的檔案，部署後也會刪除；以前部署過、但 repo 已經移除的 skill，也會整個刪除。
- 不是這個 repo 部署的 skill 不會動到。`synced/` 是 Claude Code 自己管理的目錄，也不檢查。部署紀錄在 `~/.claude/skills/.sohoffice-claude-deployed`。
- 如果 `~/.claude/skills/` 在上次部署之後被 repo 以外的方式改過，會停下來並顯示差異。這包括部署出去的 skill 被修改或刪除，或多了一個 repo 沒有的 skill 目錄。處理方式：把修改搬回 `skills/` 再部署，或以 `just deploy-skills force` 捨棄那些修改。內容跟 repo 完全相同的 skill（例如別人手動複製過去）不算修改，不會擋下部署，部署時會更新它的紀錄。
- 只檢查、不部署：`just check-skills`。
- 執行中的 session 只在啟動時載入 skills，部署後要請它們重讀改過的 `SKILL.md`。

### 每天檢查

在 Claude 桌面版的 Code 分頁建立一個本機排程任務：每天執行、只在這台電腦上、工作資料夾設為這個 repo。任務的指示是執行 `just check-skills`；有差異時列出改了什麼並發 macOS 通知，但不修改、不部署任何東西。本機排程任務只在 app 開著、電腦醒著時執行；錯過的話，下次啟動或喚醒時會補跑最近一次。

## 在 agent-deck 啟動專案 session

專案用 `.claude/sessions.json` 宣告各角色的 session（格式見 harness skill 的〈Agent sessions〉）。要在 agent-deck 而不是 VS Code 擴充套件裡啟動它們：

先執行一次 `just install-run-deck-up`，把 `run-deck-up` 連結到 `~/.local/bin`。之後在專案資料夾（或它底下任何子資料夾）執行：

```sh
run-deck-up          # 往上找最近的 .claude/sessions.json
run-deck-up -n       # 只列出指令、不執行
run-deck-up -g DK    # 指定 agent-deck group（巢狀 group 可只給最後一段）
```

不想安裝的話，也可以用 `just run-deck-up <專案路徑> [group]`。

- 每個角色成為一個 agent-deck Claude session，標題是 `role`。group 沒指定時，沿用這個資料夾現有 session 所在的那個 group；沒有現有 session（或分散在多個 group）時，用 `sessions.json` 的 `project`。
- 已經在跑的 session 不重啟（以 tmux session 是否存在判斷）；停掉、出錯或從沒啟動過的，用 `agent-deck session start` 啟動，續用原本的對話。這兩種既有 session 都會補掛上角色提示，保留它原有的其他 instruction 檔；在跑的那個要到下次 restart 才生效。
- 同名但不是 Claude 的 session（例如 shell）不會被當成該角色：略過並列出，最後以 exit 1 結束。
- agent-deck 裡還沒有的 session，以 `agent-deck launch --resume-session` 續用同一個資料夾裡、名稱相同的最新一段對話。名稱可以是 `role`（agent-deck 取的），也可以是 `<project> <role>`（VS Code 擴充套件取的）。都找不到才建立全新的 session，並送出站立訊息。
- 角色提示（跟擴充套件附加的 system prompt 相同）寫到 `~/.local/state/deck-standup/<專案路徑>/<role>-<hash>.md`（每個專案資料夾、每個角色各一個，不會互相覆蓋），以 `--instructions-file` 交給 agent-deck，每次 start、restart、resume 都會重新附加；改了 `sessions.json` 之後再跑一次就會更新。
- 每個 session 一律用自動模式（`claude --permission-mode auto`），不看 agent-deck 設定檔的預設：新建的加上 `--auto-mode --skip-permissions=false`（agent-deck 的 `dangerous_mode` 會蓋過自動模式）；既有但 `auto_mode` 不是 true 的，因為 agent-deck 建立後就不能改 `auto_mode`，改在 extra-args 補上 `--permission-mode auto`（取代原有的 `--permission-mode`），同樣到下次 start 或 restart 才生效。既有 session 若帶 `--dangerously-skip-permissions`（包括沒存權限選項、沿用 agent-deck `dangerous_mode` 預設為 true 的），agent-deck 無法關掉，腳本不啟動它、列出來並以 exit 1 結束：刪掉該 session 再跑一次，就會以自動模式重建並續用原本的對話。
- `model`、`effort` 對應同名參數；`remoteControl` 以 `--extra-arg --remote-control "<project> <role>"` 傳給 claude；`parent` 對應 `--parent`，所以父 session 要排在前面。
- 同一個專案不要同時讓 VS Code 擴充套件自動啟動，否則每個角色會有兩個 session。

## 在 cmux 啟動專案 session

在 cmux 裡，一個專案是一個 workspace，每個互動角色是其中一個分頁。先執行一次 `just install-run-cmux-sessions-up`，把 `run-cmux-sessions-up` 連結到 `~/.local/bin`。之後在專案資料夾（或它底下任何子資料夾）執行：

```sh
run-cmux-sessions-up             # 往上找最近的 .claude/sessions.json
run-cmux-sessions-up -n          # 只列出 cmux 指令、不執行
run-cmux-sessions-up --restart   # 參數不對的分頁也關掉重開，接回原本的對話
```

- **workspace：** 用標題是 `sessions.json` 的 `project` 的那個 workspace。沒有的話，找含有某個角色分頁的 workspace，並改名成 `project`；兩者都沒有，就以專案資料夾為 cwd 建一個新的。
- **分頁：** 每個角色一個分頁，以 `claude --name "<project> <role>"` 執行，參數跟 VS Code 擴充套件相同：`--append-system-prompt` 角色提示、`--model`、`--effort`、`--remote-control="<project> <role>"`（`remoteControl` 為 true 時；寫成一個參數，因為分開寫的話 cmux 記錄時會漏掉名稱），一律加 `--permission-mode auto`。角色分頁依 `sessions.json` 的順序排在最前面。
- **cmux 重開時：** cmux 會記下每個分頁的 Claude 對話和**啟動參數**，重開時用 `claude --resume <對話> <啟動參數>` 自動接回。所以分頁只要經過這個腳本開過一次，之後重開 cmux 也會保留角色提示、model 和 effort。不經過腳本、只用 `claude` 開的分頁就沒有這些設定。
- **已經在跑的分頁：** 啟動參數和 `sessions.json` 相符就不動。不相符時列出來，最後以 exit 1 結束；加 `--restart` 會強制關掉它，用同一段對話重開，正在進行的工作會被中斷。執行腳本的那個分頁不論 claude 是否在跑，都不會被關，要從別的分頁再跑一次。
- **claude 已結束的分頁：** 關掉後重開，接回同一段對話。
- **還沒有分頁的角色：** 續用這個資料夾裡名稱是 `<project> <role>` 或 `<role>` 的最新一段對話。都找不到才建立全新的 session，並送出站立訊息。
- **等待啟動：** 每個新開的分頁要等 claude 顯示提示列才處理下一個，所以每個角色可能要等幾十秒。90 秒內沒出現就列出來，並以 exit 1 結束。
- 同一個專案只用一種方式啟動：cmux、agent-deck 或 VS Code 擴充套件擇一，否則每個角色會有兩個 session。

## 新增項目

1. 依類型放進對應的目錄，例如 VS Code 擴充套件放在 `vscode/<名稱>/`；新的類型就新增一個頂層目錄，並補進〈[目錄結構](#目錄結構)〉。
2. 每個項目附一份 README，開頭是目錄，說明用途、安裝與設定。
3. 在〈[內容](#內容)〉的表格加一列。
