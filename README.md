# sohoffice-claude

- [簡介](#簡介)
- [內容](#內容)
- [目錄結構](#目錄結構)
- [部署全域 skills](#部署全域-skills)
- [查看安裝的版本](#查看安裝的版本)
- [在 agent-deck 啟動專案 session](#在-agent-deck-啟動專案-session)
  - [別台機器角色的分身](#別台機器角色的分身)
- [在 cmux 啟動專案 session](#在-cmux-啟動專案-session)
  - [別台機器上的角色](#別台機器上的角色)
- [在 macOS 和 Linux 上使用](#在-macos-和-linux-上使用)
  - [秘密](#秘密)
  - [常駐服務](#常駐服務)
  - [從手機開啟服務](#從手機開啟服務)
  - [路徑與外部工具](#路徑與外部工具)
  - [只有 macOS 才有的整合](#只有-macos-才有的整合)
  - [新帳號的使用者設定](#新帳號的使用者設定)
  - [從 Mac 連到 agent 帳號](#從-mac-連到-agent-帳號)
  - [session 分在兩台機器](#session-分在兩台機器)
  - [跨機器聯絡](#跨機器聯絡)
  - [把檔案交給 Owner（outbox）](#把檔案交給-owneroutbox)
- [新增項目](#新增項目)

## 簡介

使用 Claude Code 時好用的工具：VS Code 擴充套件、全域的 Claude Code skills 等。每個項目各自獨立，有自己的 README 說明用途與安裝方式。

## 內容

| 項目 | 類型 | 說明 |
|---|---|---|
| [全域 skills](skills/) | Claude Code skills | 所有專案共用的 skills（checkout、commit-pr、harness、orchestrator-continue、pr-review、requirement-design、runme、slidev、task-execution、task-planning、testing-document），以 `just deploy-skills` 部署到 `~/.claude/skills/` |
| [全域規則](global/AGENTS.md) | Claude Code、Codex、Antigravity 指示 | 所有專案共用的使用者層級指示（核心原則、溝通規則、文件規則、md-preview），以 `just deploy-skills` 部署到 `~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/config/AGENTS.md` |
| [Claude Sessions](vscode/claude-sessions/README.md) | VS Code 擴充套件 | 在側邊欄列出目前專案所有 Claude Code session 與狀態（busy、需要回應、idle、未執行），點一下就切到該 session 的終端機 |
| [run-deck-up](scripts/run-deck-up) | 腳本 | 讀專案的 `.claude/sessions.json`，把宣告的 session 一次在 agent-deck 啟動起來，別台機器的角色在那台機器啟動後，在本機建立分身接上；在專案資料夾執行 `run-deck-up` |
| [run-cmux-up](scripts/run-cmux-up) | 腳本 | 讀專案的 `.claude/sessions.json`，把宣告的 session 開成 cmux 一個 workspace 裡的分頁，別台機器的角色在那台機器啟動後以 SSH 接上；在專案資料夾執行 `run-cmux-up` |
| [Markdown Preview Fluent](vscode/markdown-preview-fluent/README.md) | VS Code 擴充套件 | 調整內建 Markdown 預覽的樣式：白底、易讀的字體、左側 H1 到 H3 導覽，以及在預覽編輯器中用 Cmd+Left/Right 上一頁、下一頁 |
| [outbox-pull](scripts/outbox-pull) | 腳本 | 在 Mac 上把 agent-host 的 session 留給 Owner 的檔案（例如 playtest build）從 `~/outbox/<name>/` 拉到 `~/Desktop/<name>-playtest`；以 `just install-outbox-pull` 安裝 |
| [md-preview](md-preview/README.md) | 腳本 | 本機的唯讀檔案瀏覽器：左側檔案樹，Markdown 照 GitHub 排版（含 Mermaid 與大綱），由 launchd（macOS）或 systemd（Linux）常駐；Claude session 用它把檔案給 Owner 看，以 `just install-md-preview` 安裝；Mac 看別台機器的 md-preview 用 `just install-md-preview-tunnel` 裝的常駐 SSH tunnel |
| [slides](slides/README.md) | 腳本 | 常駐的簡報伺服器：提供 `~/slides` 裡 build 好的簡報，本機和手機都能開，session 結束後也不會停；以 `just install-slides` 安裝 |
| [session-watchdog](session-watchdog/README.md) | 腳本 | 每 10 分鐘檢查 agent-deck 的 Claude session：subagent 或 session 本身的對話紀錄 20 分鐘沒有寫入、工作又還沒結束時，傳訊請那個 session 確認；由 launchd（macOS）或 systemd timer（Linux）執行，以 `just install-session-watchdog` 安裝 |
| [gh-tickets](gh-tickets/README.md) | 腳本 | 列出 GitHub project board 上符合條件的 issue，可依 issue type、label、board 的 Status 和 issue 狀態篩選，輸出 JSON；`gh-tickets-watch` 在背景等到有符合的 issue 才結束，讓 session 自己找到排隊中的工作、沒有工作時不花用量，兩者以 `just install-gh-tickets` 安裝 |
| [doc-items](doc-items/README.md) | 腳本 | 列出專案 `docs/` 裡的工作項目（需求、設計決定、測試案例），並只讀指定的項目或章節，讓 session 不必為了一個項目讀整份文件；也檢查有沒有項目超過大小上限；以 `just install-doc-items` 安裝 |
| [role-context](role-context/README.md) | Claude Code hook | SessionStart hook：每次啟動、resume、compact 時，把啟動工具交給 session 的角色提示再送進對話，因為 resume 不會套用新的 `--append-system-prompt`；沒有角色的角色 session 會收到警告。以 `just install-role-context` 安裝 |
| [compact-language](compact-language/README.md) | Claude Code hook | PreCompact 和壓縮後的 SessionStart hook：壓縮時讓摘要用 `language` 設定的語言寫，壓縮後再提醒一次，讓 session 壓縮後不改用英文回覆；子代理不受影響。以 `just install-compact-language` 安裝 |
| [idle-guard](idle-guard/README.md) | Claude Code hook | UserPromptSubmit hook：對話閒置超過 1 小時、提示快取過期後，先擋下 Owner 送出的第一句話，說明重寫快取要多少詞元和費用，建議改用 `/clear`；10 分鐘內再送一次就放行，Claude Code 自己送的提示和從遠端（Remote Control）送出的提示一律放行。以 `just install-idle-guard` 安裝 |
| [background-status](background-status/README.md) | Claude Code hook | Stop、StopFailure、Interrupt、SessionStart、SessionEnd、UserPromptSubmit hook：本機 cmux 分頁裡的 session 回合結束、背景的 subagent、shell 或 Monitor 還在跑時，把狀態接在分頁標題後面，並加上回覆裡等 Owner 處理的請求數，給 cmux 側邊欄顯示；只裝在 Mac，以 `just install-background-status` 安裝 |
| [fleet-status](fleet-status/README.md) | Claude Code hook | Stop、UserPromptSubmit、SessionStart、SessionEnd hook：agent-deck 的 session 回合結束、回覆裡留著等 Owner 處理的請求時，設定它的 `status` 和 `headline` 註記，讓 `agent-deck web` 的 Fleet 把它放進「Needs input」欄並顯示請求內容，Owner 回覆後清掉；只剩背景工作還在跑時放進「In progress」欄；也在 agent-deck 清單的名稱前面顯示請求數，例如 `(3) orchestrator`。以 `just install-fleet-status` 安裝 |
| [agent-deck-web](agent-deck-web/README.md) | 服務 | 常駐的 `agent-deck web`，只在 tailnet 內開放：Owner 從 Mac 或 iPad 在一個網頁看所有 agent-deck session，別台機器上的角色以分身顯示。以 `just install-agent-deck-web` 安裝 |
| [cmux 側邊欄](cmux-sidebar/README.md) | cmux 自訂側邊欄 | 依群組列出 cmux 工作區，每個工作區底下列出它的 agent session 和狀態（Running、Idle 等），本機和別台機器上回合結束、背景工作還在跑的 session 顯示 Waiting for subagent、Waiting for shell 或 Monitoring；點 session 就切到它的分頁。以 `just install-cmux-sidebar` 安裝 |
| [orchestrator-continue](orchestrator-continue/README.md) | 腳本 | 協調者做完一件事後，等這一輪結束、給人一段緩衝時間插手，再自己清空對話並送出下一件事，停住時通知 Owner；cmux 和 agent-deck 都能用，以 `just install-orchestrator-continue` 安裝 |
| [skills-sync](skills-sync/README.md) | 腳本 | 每 10 分鐘把主 clone 更新到最新的 `main`，有新的 commit 就部署全域 skills 和全域規則，讓 harness 不在的那台機器也跟得上；由 launchd（macOS）或 systemd timer（Linux）執行，以 `just install-skills-sync` 安裝 |
| [version-check](version-check/README.md) | 腳本 | 每天檢查一次這台機器的 Codex reviewer 模型、Claude Code、Codex CLI 和 Claude 模型別名是不是最新的，落後時在這個 repo 開一張票，兩台機器共用；由 launchd（macOS）或 systemd timer（Linux）執行，以 `just install-version-check` 安裝 |

## 目錄結構

```text
skills/<skill>/      全域 Claude Code skill，部署到 ~/.claude/skills/<skill>/
global/AGENTS.md    全域規則，部署到 ~/.claude/CLAUDE.md、~/.codex/AGENTS.md、~/.gemini/config/AGENTS.md；不叫 CLAUDE.md，Claude Code 才不會把它當成這個資料夾的指示自動載入
AGENTS.md、CLAUDE.md 這個 repo 給 agent 的指示：AGENTS.md 是內容，CLAUDE.md 只用 @AGENTS.md 匯入它，Codex 和 Antigravity 讀 AGENTS.md
scripts/            部署與檢查 skills 的腳本（skills.sh）、在 agent-deck 啟動 session 的腳本（run-deck-up、deck-up.py）、在 cmux 啟動 session 的腳本（run-cmux-up、cmux-up.py，以及接上別台機器 session 的 remote_sessions.py），以及兩者共用的 sessions_manifest.py；列出各元件安裝版本的 installed-versions.py；常駐服務共用的安裝程式（service.sh）
vscode/<擴充套件>/   VS Code 擴充套件
md-preview/         本機檔案瀏覽器 md-preview，以 just install-md-preview 安裝
slides/             常駐的簡報伺服器，提供 ~/slides，以 just install-slides 安裝
session-watchdog/   找出停住的 session 與 subagent 並通知該 session 的腳本，以 just install-session-watchdog 安裝
gh-tickets/         依 type、label、Status 列出 project board 上 issue 的腳本，和在背景等待排隊工作的 gh-tickets-watch，以 just install-gh-tickets 安裝
doc-items/          專案文件工作項目的索引、只讀一個項目和檢查項目大小的腳本，以 just install-doc-items 安裝
role-context/       每次 session 啟動都送回角色提示的 SessionStart hook，以 just install-role-context 安裝
compact-language/   讓壓縮的摘要和之後的回覆維持設定語言的 hook，以 just install-compact-language 安裝
idle-guard/         閒置 1 小時後擋下第一句話、建議 /clear 的 hook，以 just install-idle-guard 安裝
background-status/  把本機 session 的背景工作和等 Owner 處理的請求數接在 cmux 分頁標題後面的 hook，以 just install-background-status 安裝
fleet-status/       讓 agent-deck web 的 Fleet 標出等 Owner 決定和背景工作還在跑的 session、在 agent-deck 清單顯示請求數的 hook，以 just install-fleet-status 安裝
agent-deck-web/     常駐的 agent-deck web 網頁，以 just install-agent-deck-web 安裝
orchestrator-continue/ 協調者自己清空對話並接下一件事的腳本，以 just install-orchestrator-continue 安裝
skills-sync/        定時把主 clone 更新到最新 main 並部署全域 skills 和全域規則的腳本，以 just install-skills-sync 安裝
version-check/      每天檢查模型和工具的版本、落後時開票的腳本，以 just install-version-check 安裝
cmux-sidebar/       cmux 的自訂側邊欄 agents-tree，以 just install-cmux-sidebar 安裝
```

## 部署全域 skills

全域 skills 一律在 `skills/` 修改，全域規則一律在 `global/AGENTS.md` 修改，經過 PR 合併後，再執行：

```sh
just deploy-skills
```

- 把 `skills/` 底下的每個 skill 複製到 `~/.claude/skills/`：repo 裡刪除的檔案，部署後也會刪除；以前部署過、但 repo 已經移除的 skill，也會整個刪除。
- 不是這個 repo 部署的 skill 不會動到。`synced/` 是 Claude Code 自己管理的目錄，也不檢查。部署紀錄在 `~/.claude/skills/.sohoffice-claude-deployed`。
- 如果 `~/.claude/skills/` 在上次部署之後被 repo 以外的方式改過，會停下來並顯示差異。這包括部署出去的 skill 被修改或刪除，或多了一個 repo 沒有的 skill 目錄。處理方式：把修改搬回 `skills/` 再部署，或以 `just deploy-skills force` 捨棄那些修改。內容跟 repo 完全相同的 skill（例如別人手動複製過去）不算修改，不會擋下部署，部署時會更新它的紀錄。
- `global/AGENTS.md` 複製到三個地方，每份都跟 skill 一樣記在部署紀錄裡（#98、#103）：
  - Claude Code 的 `~/.claude/CLAUDE.md`，名稱是 `CLAUDE.md`。
  - Codex 的 `~/.codex/AGENTS.md`，名稱是 `codex:AGENTS.md`。
  - Antigravity（`agy`）的 `~/.gemini/config/AGENTS.md`，名稱是 `agy:AGENTS.md`。
  
  任何一份部署後被直接修改或刪除，下一次部署會停下來並顯示差異；從沒部署過、內容又跟 repo 不同的也一樣，要搬回 `global/AGENTS.md` 或以 `force` 覆蓋。
- 三個工具讀到的全域規則是同一份。當審查者時，Claude 不讀任何設定檔，也就不讀 `~/.claude/CLAUDE.md`（`--setting-sources ""`，#197）；Codex 的 `--ignore-user-config` 只跳過 `config.toml`，仍然會讀 `~/.codex/AGENTS.md`（2026-12-26 以 codex-cli 0.174.0 實測，#109）。Codex 因此會照規則在輸出裡加 `▸` 階段行和執行摘要；審查的結論以 GitHub 上的 review 或核准留言為準，不看輸出，所以不另外排除。
- 只檢查、不部署：`just check-skills`。
- 測試：`scripts/test-skills.sh` 以暫時的 repo 和部署目標驗證全域規則三份的部署、手動修改與刪除的偵測，不碰 `~/.claude`、`~/.codex`、`~/.gemini`。
- 執行中的 session 只在啟動時載入 skills 和全域規則，部署後要請它們重讀改過的檔案。
- 不在 harness 那台機器上的 session：裝了 [skills-sync](skills-sync/README.md) 的機器會在 10 分鐘內自己部署。

### 每天檢查

在 Claude 桌面版的 Code 分頁建立一個本機排程任務：每天執行、只在這台電腦上、工作資料夾設為這個 repo。任務的指示是執行 `just check-skills`；有差異時列出改了什麼並發 macOS 通知，但不修改、不部署任何東西。本機排程任務只在 app 開著、電腦醒著時執行；錯過的話，下次啟動或喚醒時會補跑最近一次。

## 查看安裝的版本

```sh
just installed-versions
```

每個元件列一行：安裝的是哪個 commit，以及是不是最新。只讀取，不安裝也不修改任何元件；macOS 和 Linux 都能用。

- **複製安裝的元件**（全域 skills 和規則、md-preview、slides、各 hook 和服務、cmux 側邊欄）：安裝的檔案沒有版本號，所以拿內容和 `origin/main` 的歷史比對，列出最後一個改過這個元件、內容又完全相同的 commit。
  - `latest`：和最新的 `main` 相同。
  - `outdated, N behind ...`：這個元件之後又改了 N 次；後面列出更新用的指令，先在主 clone 執行 `git pull` 再執行它。
  - `matches no version on main`：和 `main` 的任何一版都不同，例如安裝後被直接修改，或從還沒合併的分支安裝。
  - `not on main yet`：`main` 還沒有這個元件。
- **連結安裝的指令**（`run-deck-up`、`run-cmux-up`、`outbox-pull`、`gh-tickets`、`gh-tickets-watch`、`doc-items`、`orchestrator-continue`）：直接從 clone 執行，所以列出那個 clone 目前的 commit、是否落後 `main`、有沒有還沒 commit 的修改；commit 和 `main` 不同、又不在 `main` 分支時，也列出它在哪個分支。
- 執行時先 `git fetch`；連不上時和上次取得的 `main` 比較，並在第一行說明。
- 比的是安裝的檔案。執行中的 session 或服務可能還在用啟動時載入的舊內容。
- 不包含 VS Code 擴充套件和 md-preview 的 SSH tunnel。
- 測試：`python3 scripts/test-installed-versions.py` 用暫時的 repo 和家目錄，不碰安裝的檔案；`justfile` 或 `install.sh` 新增了要安裝的東西而這裡沒列到時，測試會失敗。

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
- 已經在跑的 session 不重啟（以 tmux session 是否存在判斷）；停掉、出錯或從沒啟動過的，用 `agent-deck session start` 啟動，續用 role-context 記錄的對話（見下面的「角色的對話」）。agent-deck 記的對話和記錄不同時，先用 `agent-deck session set <id> claude-session-id <對話>` 改過來再啟動，並列出換成哪一段（`-n` 也列出）；沒有記錄時照 agent-deck 記的接回，不改用最近寫入的。這兩種既有 session 都會補掛上角色提示，保留它原有的其他 instruction 檔；在跑的那個要到下次 restart 才生效。
- **名稱前面的件數：** 名稱可能帶著等 Owner 處理的請求數，例如 `(3) orchestrator`（#159，見 [fleet-status](fleet-status/README.md#在-agent-deck-清單看)）。找現有的 session、分身和角色的對話時都忽略它，`run-cmux-up` 也一樣，所以重跑不會多開；停掉的 session 會先拿掉件數再啟動，claude 才會用原本的名稱。
- 同名但不是 Claude 的 session（例如 shell）不會被當成該角色：略過並列出，最後以 exit 1 結束。
- group 在跑的 session 已經到上限（`max_concurrent`）時，agent-deck 只讓新啟動的排隊，並以 exit 0 結束。腳本把這樣的 session（分身也一樣）列成 `queued, not started`，附上目前的上限和調整的指令，最後以 exit 1 結束。上限是使用者的設定，腳本不改。用 `agent-deck session stop` 停掉同 group 的另一個 session 時，agent-deck 會自己啟動一個排隊中的；用 `agent-deck group update <group> --max-concurrent <N>` 調高上限則不會，要再執行一次 `run-deck-up`。
- agent-deck 裡還沒有的 session，以 `agent-deck launch --resume-session` 續用這個角色的對話。都找不到才建立全新的 session，並送出站立訊息。
- **角色的對話：** [role-context](role-context/README.md) hook 在 session 每次啟動、`/clear`、`/resume` 和 compact 時，記下它現在在哪段對話。有記錄就用記錄的那段。沒有記錄時（例如那台機器還沒裝 role-context）：agent-deck 已有的 session 照它記的接回；還沒有的 session，才用同一個資料夾裡、名稱相同、最近寫入的一段。名稱可以是 `role`（agent-deck 取的），也可以是 `<project> <role>`（VS Code 擴充套件取的）。不只看最近寫入，是因為 agent-deck 自己記的對話在 `/clear` 之後不會更新，接錯一次後，舊對話被寫入就成了最新的（#77）。
- **說明接回哪段對話：** 每個角色（包括已經在跑的）都印出對話 ID，下一行是 `last active <月-日 時:分>: <進度>`，取自那段對話的最後一則回覆：執行摘要的第一句，沒有就用最後一行 `▸` 階段，再沒有就用第一行（#190）。`-n` 也會印出。剛 `/clear`、還沒有回覆的對話只印 ID。這樣不用切過去，就看得出接回的是不是想要的那段。別台機器的角色由那台機器的 `run-deck-up` 印出。
- 角色提示（跟擴充套件附加的 system prompt 相同）寫到 `~/.local/state/deck-standup/<專案路徑>/<role>-<hash>.md`（每個專案資料夾、每個角色各一個，不會互相覆蓋），以 `--instructions-file` 交給 agent-deck，每次 start、restart、resume 都會重新附加；改了 `sessions.json` 之後再跑一次就會更新。
- 測試：`python3 scripts/test-deck-up.py` 以假的 agent-deck 驗證接回哪段對話（記錄的、agent-deck 記的、最近寫入的），在跑的 session 不受影響，以及到上限時的輸出和 exit code。
- 每個 session 一律用自動模式（`claude --permission-mode auto`），不看 agent-deck 設定檔的預設：新建的加上 `--auto-mode --skip-permissions=false`（agent-deck 的 `dangerous_mode` 會蓋過自動模式）；既有但 `auto_mode` 不是 true 的，因為 agent-deck 建立後就不能改 `auto_mode`，改在 extra-args 補上 `--permission-mode auto`（取代原有的 `--permission-mode`），同樣到下次 start 或 restart 才生效。既有 session 若帶 `--dangerously-skip-permissions`（包括沒存權限選項、沿用 agent-deck `dangerous_mode` 預設為 true 的），agent-deck 無法關掉，腳本不啟動它、列出來並以 exit 1 結束：刪掉該 session 再跑一次，就會以自動模式重建並續用原本的對話。
- `sessions.json` 裡標了別台機器（`machine`）的 session：在沒有標籤的機器（Mac）上，到那台機器啟動，再在本機建立分身，見下一節；在有標籤的機器上不啟動，列成「`<role>`: runs on `<機器>`; skipped on this machine」，`-n` 也一樣。見〈[session 分在兩台機器](#session-分在兩台機器)〉。
- `model`、`effort` 對應同名參數；`remoteControl` 以 `--extra-arg --remote-control "<project> <role>"` 傳給 claude；`parent` 對應 `--parent`，所以父 session 要排在前面。
- 同一個專案不要同時讓 VS Code 擴充套件自動啟動，否則每個角色會有兩個 session。

### 別台機器角色的分身

在 Mac 上執行 `run-deck-up`，標了別台機器的角色也一起處理，讓 [agent-deck-web](agent-deck-web/README.md) 在一個網頁顯示兩台機器的 session（#151）。

- **啟動：** 連線前的檢查、在那台機器啟動 session、查出它的 ID，都和 `run-cmux-up` 相同，見〈[別台機器上的角色](#別台機器上的角色)〉的第 1 到 5 步。本機 agent-deck 已經有同名的 claude 在跑時，那個角色不在遠端啟動。
- **分身：** 每個角色一個本機的 agent-deck session，標題 `<role> @<machine>`，工具是 `shell`，執行 `scripts/remote_sessions.py mirror`，以 `ssh -t` 接上那台機器的 `agent-deck session attach <id>`。已經接對的不動，停掉的再啟動，接到舊 session 的改接後重啟；重複執行不會多開。同名但不是分身的 session 不動，列出來並以 exit 1 結束。
- **註記：** 每 10 秒把遠端 session 的 `status`、`headline` 註記帶到分身（讀不到時每 60 秒），所以它等 Owner 時，分身也在「Needs input」欄，Owner 回覆後一起清掉。別人在分身上設的值不動；分身寫過的值記在 `~/.local/state/sohoffice-claude/mirrors/<分身的 ID>`。斷線時保留最後的值。
- **件數：** 同時從那台機器的 transcript 數出等 Owner 處理的請求，放在分身的名稱前面，例如 `(3) orchestrator @modern-caffeine`（#159）。回合進行中、Owner 回覆後或在 cmux 清掉 badge 後拿掉，讀不到時不變。不改那台機器上的 session。
- **斷線：** 自己重連，等 5 秒起、每次加倍、最多 60 秒，不用按 Enter，因為分身平常沒有人看著。網路中斷約 45 秒後 ssh 才發現。斷線期間打的字會丟掉，不會送進 session。遠端的 attach 因為別的原因結束時（例如在網頁的終端機裡按了 `Ctrl+Q`），也一樣自己接回去。
- **不停止遠端的 session：** 停掉或刪掉分身，遠端照跑。
- **畫面大小：** 沒有人看的分身也算一個接著的終端機，重連時可能暫時改變遠端畫面的大小，之後以最近有動作的一方為準。
- 測試：`python3 -B scripts/test-mirror.py`，不連線也不啟動任何東西。

## 在 cmux 啟動專案 session

在 cmux 裡，一個專案是一個 workspace，每個互動角色是其中一個分頁。先執行一次 `just install-run-cmux-up`，把 `run-cmux-up` 連結到 `~/.local/bin`。之後在專案資料夾（或它底下任何子資料夾）執行：

```sh
run-cmux-up             # 往上找最近的 .claude/sessions.json
run-cmux-up -n          # 只列出 cmux 指令、不執行
run-cmux-up --restart   # 參數不對的本機分頁也關掉重開，接回原本的對話
```

- **只在 macOS：** cmux 只有 macOS 版；沒有 `cmux` 的機器上，腳本說明要改用 `run-deck-up`，正常結束。
- **別台機器的角色：** `sessions.json` 標了別台機器（`machine`）的角色，在那台機器上啟動，再在這個 workspace 開分頁接上；見下面的〈[別台機器上的角色](#別台機器上的角色)〉。
- **workspace：** 用標題是 `sessions.json` 的 `project` 的那個 workspace。沒有的話，找含有某個角色分頁的 workspace，並改名成 `project`；兩者都沒有，就以專案資料夾為 cwd 建一個新的。
- **分頁：** 每個角色一個分頁，以 `claude --name "<project> <role>"` 執行，參數跟 VS Code 擴充套件相同：`--append-system-prompt` 角色提示、`--model`、`--effort`、`--remote-control="<project> <role>"`（`remoteControl` 為 true 時；寫成一個參數，因為分開寫的話 cmux 記錄時會漏掉名稱），一律加 `--permission-mode auto`。角色分頁依 `sessions.json` 的順序排在最前面。
- **cmux 重開時：** cmux 會記下每個分頁的 Claude 對話和**啟動參數**，重開時用 `claude --resume <對話> <啟動參數>` 自動接回。所以分頁只要經過這個腳本開過一次，之後重開 cmux 也會保留角色提示、model 和 effort。不經過腳本、只用 `claude` 開的分頁就沒有這些設定。注意：`--append-system-prompt` 只在對話建立時生效，`--resume` 接回的對話沿用建立時的系統提示；所以角色提示要靠 [role-context](role-context/README.md) hook 在每次啟動時再送一次。
- **已經在跑的分頁：** 啟動參數和 `sessions.json` 相符就不動。不相符時列出來，最後以 exit 1 結束；加 `--restart` 會強制關掉它，用同一段對話重開，正在進行的工作會被中斷。執行腳本的那個分頁不論 claude 是否在跑，都不會被關，要從別的分頁再跑一次。
- **claude 已結束的分頁：** 關掉後重開，接回 role-context 記錄的對話；沒有記錄才用 cmux 記的那段，因為 cmux 漏收 hook 時，它的記錄會停在 `/clear` 之前。`--restart` 也一樣。工作區只有這一個分頁時，cmux 不讓人關掉它，所以先開一個空白分頁撐著，重開後再關掉。
- **說明接回哪段對話：** 和 `run-deck-up` 一樣，每個本機角色都印出對話 ID、最後活動時間和進度，見上面的同名項目（#190）。
- **還沒有分頁的角色：** 續用這個資料夾裡名稱是 `<project> <role>` 或 `<role>` 的對話：先用 role-context 記錄的那段，沒有記錄才用最近寫入的一段（見上面的「角色的對話」）。都找不到才建立全新的 session，並送出站立訊息。
- **等待啟動：** 每個新開的分頁要等 claude 顯示提示列才處理下一個，所以每個角色可能要等幾十秒。90 秒內沒出現就列出來，並以 exit 1 結束。
- 同一個專案只用一種方式啟動 claude：cmux、agent-deck 或 VS Code 擴充套件擇一，否則每個角色會有兩個 session。在 agent-deck 啟動的角色，cmux 仍然可以開分頁接上，見下一節。
- 測試：`python3 -B scripts/test-cmux-up.py` 以假的 cmux、agent-deck、ps 驗證，不啟動任何東西。

### 在本機 agent-deck 裡跑的角色

想在 Mac 的 cmux 工作，又能從 iPad 的 [agent-deck-web](agent-deck-web/README.md) 操作同一個 session 時，讓角色在這台 Mac 的 agent-deck 裡跑，cmux 只開分頁接上（#154）。兩邊看到的是同一個畫面，都能打字。

- **怎麼判斷：** agent-deck 裡有標題是 `role`、路徑是這個專案資料夾、工具是 `claude`、沒有封存，而且 tmux session 還在的 session，`run-cmux-up` 就替那個角色開接上它的分頁，不另外啟動 claude。沒在跑的記錄不算，角色照舊在 cmux 分頁裡啟動。
- **`"launcher": "agent-deck"`：** 整個專案固定在 agent-deck 跑時，在 `sessions.json` 最外層加上這個欄位。Mac 重開機後 agent-deck 的 session 都停了，只看有沒有在跑的話，`run-cmux-up` 會改在分頁裡啟動 claude。有這個欄位時，它先執行 `run-deck-up`（包括別台機器角色的分身），再逐一接上；接不上（例如還在排隊）就列出來並以 exit 1 結束，不在分頁裡啟動 claude。VS Code 擴充套件不看這個欄位。
- **分頁：** 標題 `<project> <role> @agent-deck`，執行 `scripts/remote_sessions.py attach - <id>`，也就是本機的 `agent-deck session attach <id>`，不經過 SSH。辨認分頁、重複執行、`Ctrl+Q`、標題後面的狀態和請求數，都和〈[別台機器上的角色](#別台機器上的角色)〉的分頁相同。關掉分頁，session 照跑；再執行一次就接回來。停掉 session，它的分頁過幾秒會自己關掉。
- **同一角色有兩個 claude：** cmux 分頁裡也在跑，或 agent-deck 裡有兩個在跑時，列出它們並以 exit 1 結束，不替你選。角色從 cmux 移到 agent-deck 時，先等它閒置，再關掉它的分頁，然後啟動。原本的分頁裡 claude 已經結束的，接上之後由腳本關掉，免得 cmux 重開時又把那個 claude 接回來。
- **`--restart`** 不作用在這些 session；要重啟用 `agent-deck session restart <id>`。

### 別台機器上的角色

在 Mac 的專案資料夾執行一次 `run-cmux-up`，就同時處理本機和別台機器的角色。例如 DK 的角色標了 `"machine": "modern-caffeine"`：它們在 modern-caffeine 的 `agent` 帳號裡以 agent-deck 執行，Mac 的 cmux 裡各有一個分頁接上。

- **目的地：** 一律是 `<帳號>@<machine>`，帳號明寫，預設 `agent`，可用環境變數 `SOHOFFICE_REMOTE_USER` 改。不靠 ssh 設定的預設帳號，因為 `modern-caffeine` 在 Owner 的設定裡預設是唯讀的 `claude` 帳號。帳號不寫進 `sessions.json`。帳號和 `machine` 只能是一般的名稱，看起來像 ssh 選項的一律拒絕。
- **遠端資料夾：** Mac 上專案資料夾相對於家目錄的路徑，例如 `~/workspaces/duck-king-1721`。專案資料夾不在家目錄底下就不處理。
- **每台別的機器，依序：**
  1. **金鑰檢查：** 以 `ssh -G` 看實際生效的設定，要有 `identitiesonly yes`、至少一個 `identityfile`，而且沒有任何一個是 `sohoffice-claude_ed25519`（那把只給 `claude` 帳號）。不符合就不連線，說明原因和 `~/.ssh/config` 要怎麼改；設定方法見〈[從 Mac 連到 agent 帳號](#從-mac-連到-agent-帳號)〉。
  2. **連線測試：** `BatchMode=yes`、10 秒逾時。連不上就列出 ssh 的錯誤，不動那台機器的 session 和分頁。
  3. **重複檢查：** 本機 cmux 裡已經有分頁在跑某個角色的 claude，那個角色就不在遠端啟動（`run-deck-up --skip <role>`），並列出來。否則 Remote Control 會出現兩個同名的 session。
  4. **在那台機器啟動：** 以登入 shell 執行 `run-deck-up`，輸出原樣顯示。它用那台機器自己的標籤和 `sessions.json`。
  5. **查出 session：** 讀那台機器上的 `sessions.json` 和 `agent-deck list`。和 Mac 這份 `sessions.json` 不一致時（例如那邊還沒 pull），列出差異，以那台機器的為準。
  6. **開分頁：** 每個角色一個分頁，標題 `<project> <role> @<machine>`，執行 `scripts/remote_sessions.py attach`，以 `ssh -t` 在那台機器上執行 `agent-deck session attach <id>`。分頁以裡面跑的 ssh 指令辨認，不靠標題：已經接上的不動；斷線的關掉重開；沒有的才開。Remote Control 名稱不變，仍是 `<project> <role>`。
- **離開與斷線：**
  - 按 `Ctrl+Q`（agent-deck 的 detach）離開，分頁就關掉，遠端的 session 照跑。
  - 連線斷掉時，分頁顯示「Disconnected」，按 Enter 才重新連線，連線前重做金鑰檢查，不會自動一直重試。
  - 再執行一次 `run-cmux-up` 也會重開斷線的分頁。
- **狀態：** cmux 的 hook 看不到別台機器上的 session，所以分頁裡的 `remote_sessions.py` 在連線期間每 10 秒讀一次 agent-deck 的狀態，回合結束時再到那台機器從 transcript 判斷背景工作和等 Owner 處理的請求數（#90、#92），接在自己分頁標題的後面，例如 `duck-king harness @modern-caffeine · idle`，給 [cmux 側邊欄](cmux-sidebar/README.md)顯示。
  - 狀態是 agent-deck 的 `running`、`waiting`、`idle`、`stopped`、`error`，只是 `waiting` 只留給要有人處理的 substate：`interactive-menu`（開著問題或權限提示）、`usage-limit`、`model-limit`、`account-blocked`（用量上限、model 不能用、帳號被擋，停住了）。agent-deck 的 `waiting` 也包括做完一輪、停在空提示列、還沒在 agent-deck 裡看過的 session，這種算 `idle`。回合已經結束、背景工作還在跑時，顯示成 `subagent`（subagent 或 workflow）、`shell`（背景 shell，直到它結束；長駐的 shell，例如 dev server，只算啟動後 3 分鐘，之後算 `idle`）或 `monitoring`（Monitor）：跟本機分頁一樣從 transcript 判斷，只算 agent-deck 的 tmux session 裡那個 claude 程序啟動後開的工作；讀不到 transcript 或找不到那個程序時，才用 agent-deck 的 `background_work.kind`，因為它會漏報（#92）。agent-deck 沒列出這個 session 時是 `not running`，連不上或讀不到時是 `offline`，agent-deck 之後新增的狀態是 `unknown`。
  - 以同一組金鑰檢查和 ssh 選項，加上 `BatchMode=yes`、5 秒連線逾時，不會跳出提示、也不會卡住；`offline` 時改成每 60 秒讀一次。
  - 同一台機器的分頁共用一條 SSH 連線（`~/.ssh/sohoffice-cm/` 下的 ControlPath，閒置 60 秒後關閉；家目錄路徑長到 socket 放不下時不共用，每次各自登入），不會每 10 秒重新登入一次。在遠端只執行 `agent-deck list --json`。
  - 由分頁自己的程式改名，是因為 cmux 預設（`cmuxOnly`）只讓從 cmux 終端機啟動的程式操作它；背景服務做不到。
  - `run-cmux-up` 以分頁裡跑的指令辨認分頁，不看標題，所以狀態不影響它；比對標題時先去掉狀態，名稱正確就不改，不正確才改回 `<project> <role> @<machine>`，下一次讀取再接上狀態。
  - 這個功能加入前開的分頁沒有狀態；關掉分頁再執行一次 `run-cmux-up` 就會有。
- **ssh 選項：** 一律加 `-o ForwardAgent=no -o ClearAllForwardings=yes`：不轉送 ssh-agent，所以遠端的 session 拿不到 Mac 的金鑰；也不開 port forward。
- **`-n`：** 只做唯讀的事：金鑰檢查、連線測試、遠端的 `run-deck-up -n`、讀 `agent-deck list`；列出會執行的 cmux 指令，不開分頁、不改遠端的 session。
- **`--restart`：** 只作用在本機分頁。遠端的 session 一律不停止、也不重啟；要停就 `ssh -t agent@modern-caffeine agent-deck`。
- 有問題時 exit 1；本機的角色照常處理。
- `scripts/test-remote-sessions.sh` 以假的 ssh 驗證金鑰檢查和連線測試；`scripts/test-remote-status.sh` 以假的 ssh、cmux、tmux 和 ps 驗證狀態的讀取、從 transcript 判斷背景工作，以及分頁改名。

## 在 macOS 和 Linux 上使用

這個 repo 的工具在 macOS 和 Linux（agent-host：Ubuntu 24.04，無特權的 `agent` 帳號）上都能用，而且是同一套程式：腳本在需要的地方依 `uname -s`（Python 是 `sys.platform`）選擇做法，沒有分 macOS 版和 Linux 版。和作業系統有關的部分只放在三個地方：`skills/pr-review/secret-get.sh`（秘密）、`scripts/service.sh`（常駐服務）、`scripts/sessions_manifest.py`（機器標籤）。

### 秘密

腳本一律用 `skills/pr-review/secret-get.sh <名稱>` 讀秘密，目前只有 Slack bot token（`slack-sohoffice-bot`，由 `slack-post.sh`、`slack-upload.sh` 讀）。token 只放進 curl 的 header（`-K <(...)`），不會出現在命令列參數或 log 裡。

| 系統 | 存放位置 | 由 Owner 放置的方式 |
|---|---|---|
| macOS | login Keychain，服務名稱就是秘密名稱 | `security add-generic-password -s slack-sohoffice-bot -a <帳號> -w` |
| Linux | `${XDG_CONFIG_HOME:-~/.config}/sohoffice-claude/secrets/<名稱>`，檔案 0600、目錄 0700，都屬於目前的使用者 | `install -d -m 700 ~/.config/sohoffice-claude/secrets`，再用 `install -m 600 /dev/stdin ~/.config/sohoffice-claude/secrets/slack-sohoffice-bot` 從標準輸入寫入 |

- Linux 上目錄或檔案的擁有者、權限不對（例如 0644）時，拒絕讀取、說明原因，不印出內容。
- 秘密由 Owner 自己放。Claude 不讀、不印、也不建立這些秘密。
- Linux 的檔案比 Keychain 容易外洩：同一個帳號的任何程序都讀得到。token 外洩時，到 Slack 重發 token，再換掉兩台機器上的值。
- reviewer GitHub App 的設定目錄（例如 `~/.config/sohoffice-next-reviewer` 裡的 `app-id`、`private-key.pem`）本來就是檔案，兩個系統都一樣，由 Owner 複製到該帳號。

### 常駐服務

`just install-md-preview`、`just install-md-preview-tunnel`（只在 macOS）、`just install-slides`、`just install-agent-deck-web`、`just install-session-watchdog`、`just install-skills-sync`、`just install-version-check` 都用 `scripts/service.sh` 安裝服務：每個服務只描述一次（label、執行檔與參數、常駐或間隔、log），再依系統產生設定。

| | macOS | Linux |
|---|---|---|
| 設定檔 | `~/Library/LaunchAgents/<label>.plist`，以 `plutil -lint` 檢查 | `~/.config/systemd/user/<label>.service`；週期性的工作另有 `<label>.timer` |
| 載入 | `launchctl bootout` 再 `bootstrap` | `systemctl --user daemon-reload`、`enable`、`restart` |
| 常駐（md-preview、slides、agent-deck-web；md-preview-tunnel 只在 macOS） | `KeepAlive` | `Restart=always` |
| 定時（session-watchdog 和 skills-sync 每 10 分鐘，version-check 每小時） | `StartInterval`，載入時先跑一次 | timer 的 `OnUnitActiveSec`，載入時先跑一次 |

- label 兩邊相同：`local.md-preview`、`local.slides`、`local.agent-deck-web`、`local.session-watchdog`、`local.skills-sync`、`local.version-check`。只在 macOS 的 tunnel 是 `local.md-preview-tunnel.<host>`。查看 Linux 上的狀態：`systemctl --user status local.md-preview`、`systemctl --user list-timers local.session-watchdog.timer`。
- Linux 上服務要在登出後繼續跑，該帳號要開 linger（`loginctl enable-linger`）。這是主機設定的工作（agent-host 由 sohoffice/sohoffice-lab#101 設好），安裝腳本只檢查，沒開就警告，不會自己用 sudo。
- 停用：macOS `launchctl bootout gui/$(id -u)/<label>`；Linux `systemctl --user disable --now <label>.service`（或 `.timer`）。再刪掉上表的設定檔：macOS 上只要 plist 還在，下次登入又會啟動。

### 從手機開啟服務

Owner 的手機和平板經 Tailscale 開這些服務。每台機器用 Tailscale 內建的 `tailscale serve` 當唯一的 reverse proxy，把 HTTPS port 轉給只聽 `127.0.0.1` 的服務。同一種服務在每台機器用同一個 port，只有主機名稱不同：

| 服務 | HTTPS port | 轉到 | 機器 |
|---|---|---|---|
| [slides](slides/README.md) | 8450 | `127.0.0.1:3041` | Mac |
| [md-preview](md-preview/README.md) | 8451 | `127.0.0.1:8721` | Mac、agent-host |
| [agent-deck-web](agent-deck-web/README.md) | 8452 | `127.0.0.1:8420` | Mac |
| 保留給之後的服務 | 8453–8459 | | |

**設定一台機器：**

1. 在 Tailscale 管理後台的存取規則裡，允許 Owner 的裝置連到這台機器的 `tcp:8450-8459`。整段只要開一次。
2. 把這台機器的 Tailscale 名稱寫進設定檔，再重裝服務。服務只在啟動時讀它：

   ```sh
   mkdir -p ~/.config/sohoffice-claude
   echo '<機器>.<tailnet>.ts.net' > ~/.config/sohoffice-claude/tailnet-host
   just install-md-preview    # 有簡報的機器再執行 just install-slides，有 agent-deck-web 的再執行 just install-agent-deck-web
   ```

3. 開啟入口。設定會保留，重新開機後自動恢復。Linux 上由有 sudo 權限的 Owner 執行，前面加 `sudo`：

   ```sh
   tailscale serve --bg --https=8451 http://127.0.0.1:8721
   tailscale serve --bg --https=8450 http://127.0.0.1:3041    # 只在有簡報的機器
   tailscale serve --bg --https=8452 http://127.0.0.1:8420    # 只在有 agent-deck-web 的機器
   ```

設定檔存在時，`md-preview url` 和 `slides url` 印出手機也能開的網址。環境變數 `MD_PREVIEW_URL` 優先於設定檔，所以改用這個入口的機器要把舊的 `MD_PREVIEW_URL` 刪掉。

- **新增服務：** 服務只聽 `127.0.0.1` 並檢查 Host，從 8453 起取下一個 port，加進上面的表，再執行 `tailscale serve --bg --https=<port> http://127.0.0.1:<本機 port>`。一個服務用一個 port，不用子路徑。
- **查看和關閉：** `tailscale serve status` 列出目前開放了什麼；`tailscale serve --https=<port> off` 關掉一個。
- **不要對外公開：** 這些 port 一律不用 `tailscale funnel`，也不用 443。Funnel 會把服務公開到網際網路，而 md-preview 看得到 `~/workspaces` 裡的檔案。
- **誰看得到：** slides 和 md-preview 沒有登入，存取規則允許的裝置都能看；agent-deck-web 另外要 token。所以規則只列 Owner 自己的裝置。
- **機器名稱會公開：** HTTPS 憑證會記在公開的 Certificate Transparency 紀錄裡，任何人都查得到機器的完整 Tailscale 名稱，但連不進來。
- 實際的 Tailscale 名稱和 IP 不寫進這個公開的 repo。

### 路徑與外部工具

- 外部工具（`agent-deck`、`codex`、`claude`、`gh`、`tmux`）從 `PATH` 找。launchd 和 systemd 給服務的 `PATH` 很短：systemd unit 的 `PATH` 會加上 `~/.local/bin` 和 `/usr/local/bin`；session-watchdog 找 `agent-deck` 時，`PATH` 之後依序再試 `~/.local/bin`、`/opt/homebrew/bin`、`/usr/local/bin`。
- Claude 的 scratchpad 在 macOS 是 `/private/tmp/claude-<uid>`，在 Linux 是 `/tmp/claude-<uid>`（已在 agent-host 上確認）；md-preview 的 `scratchpad` 根目錄依系統選擇。
- worktree 一樣放在該帳號的 `~/checkouts`，md-preview 的 `checkouts` 根目錄跟著帳號的家目錄走。
- Owner 從 Mac 看 agent-host 的 md-preview：agent-host 設好〈[從手機開啟服務](#從手機開啟服務)〉的入口時，直接開它的 8451。沒有設定時用 SSH port forward，不開對外的埠。Mac 自己的 md-preview 已經佔用 8721，所以轉到別的本機埠：`just install-md-preview-tunnel agent@<agent-host> 18721` 裝一個常駐的 SSH tunnel，再開 `http://127.0.0.1:18721/`（見 md-preview 的〈[從 Mac 看別台機器](md-preview/README.md#從-mac-看別台機器)〉）。md-preview 接受任何埠上的 `127.0.0.1` 和 `localhost`。在 agent 帳號的 `~/.claude/settings.json` 的 `env` 設 `"MD_PREVIEW_URL": "http://127.0.0.1:18721"`，session 印出的網址就會是 Mac 上能直接開的那個。

### 只有 macOS 才有的整合

iTerm2、cmux、`osascript`、`open`、Brilliant、Claude in Chrome、computer use 只在 macOS。這個 repo 的腳本只有 `run-cmux-up` 用到其中之一（cmux）；沒有 cmux 時它說明改用 `run-deck-up`，正常結束。其他的不在這個 repo 的腳本裡。

### 新帳號的使用者設定

使用者層級的 `~/.claude/settings.json`、status line 腳本不在這個 repo 裡。在新的帳號（例如 agent-host 的 `agent`）上要自己設定：

- `just deploy-skills` 部署全域 skills 和全域規則；`just install-role-context` 註冊角色提示的 SessionStart hook；`just install-compact-language` 註冊讓壓縮摘要維持設定語言的 hook；`just install-idle-guard` 註冊閒置 1 小時後提醒改用 `/clear` 的 hook；`just install-background-status`（只在 Mac）註冊把背景工作和請求數接在 cmux 分頁標題後面的 hook；用 agent-deck 的機器執行 `just install-fleet-status`，註冊在清單顯示請求數、在 Fleet 標出等 Owner 決定和背景工作還在跑的 session 的 hook；`just install-run-deck-up` 連結 `run-deck-up`；`just install-md-preview`、`just install-session-watchdog`、`just install-version-check` 安裝服務，有簡報的機器再執行 `just install-slides`，要在網頁看 agent-deck session 的機器執行 `just install-agent-deck-web`，要從手機開的話照〈[從手機開啟服務](#從手機開啟服務)〉設定；Mac 上 `just install-md-preview-tunnel` 裝看 agent-host md-preview 的 tunnel；harness 不在這台機器上時，`just install-skills-sync` 讓全域 skills 和全域規則自動部署。
- 在 `~/.claude/settings.json` 的 `env` 加上 `"CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY": "1"`，關掉 Claude Code 的滿意度調查：agent-deck 會把它當成選單，擋住 `orchestrator-continue` 的續工（見它的〈[滿意度調查要關掉](orchestrator-continue/README.md#滿意度調查要關掉)〉）。執行中的 session 也會生效，不必重新啟動。
- `agent-deck` 的 hook 指向該帳號自己的 `agent-deck` 路徑（例如 `~/.local/bin/agent-deck`）。
- iTerm2 的 hook 只在 macOS 設定，Linux 上不要加。
- 機器標籤（見下一節）、Slack 秘密、reviewer App 設定目錄，由 Owner 放置。
- 在 Linux 上，以 `scripts/test-codex-hook.py` 確認 Codex 的 hook。
- Codex 的 workspace-write sandbox 靠 bubblewrap，需要 user namespace。Ubuntu 24.04 限制無特權帳號建立 user namespace（`kernel.apparmor_restrict_unprivileged_userns` 是 1），所以要由 Owner 用 sudo 裝系統的 bwrap，並給它這個 repo 的 [`apparmor/bwrap`](apparmor/bwrap) profile：

  ```bash
  sudo apt install bubblewrap
  sudo install -m 644 apparmor/bwrap /etc/apparmor.d/bwrap
  sudo apparmor_parser -r /etc/apparmor.d/bwrap
  ```

  Codex 優先用 `PATH` 上的 `bwrap`，找不到才用它自帶的那份。這個 profile 是 AppArmor 上游的 `bwrap-userns-restrict`，只把 abi 從 5.0 改成 Ubuntu 24.04 有的 4.0：bwrap 本身可以建立 user namespace、用 namespace 內的 capabilities 架好 sandbox，但它啟動的程式會疊上 `unpriv_bwrap` profile，所有 capability 都被拒絕，所以 bwrap 不能拿來繞過這項限制。不要改用 `flags=(unconfined)` 加 `userns` 的 profile：那樣任何帳號都能用 `/usr/bin/bwrap` 讓任意程式拿到 namespace 內的 `CAP_SYS_ADMIN`（#45 的審查抓到）。也不要給 Codex 自帶的 `bwrap` profile（在 `agent` 帳號自己能改寫的路徑下），或把 sysctl 改成 0（整台機器都失去這項保護）。modern-caffeine 在 2026-12-05 設好，以 `agent` 帳號驗證：`codex sandbox -c sandbox_workspace_write.network_access=true -- true` 以 exit 0 結束（設定前是 `bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted`，Codex 自帶的 bwrap 直接跑則是 `bwrap: setting up uid map: Permission denied`）；`codex exec --sandbox workspace-write` 能在工作目錄寫檔；sandbox 裡 `touch /home/agent/...` 回報 `Read-only file system`；`bwrap ... --cap-add CAP_SYS_ADMIN` 啟動的程式在 `bwrap//&unpriv_bwrap` 下，`mount -t tmpfs` 被拒絕。
- 沒設好的主機上 Codex 的 sandbox 起不來，`codex exec` 卻仍以 exit 0 結束，所以 `run-review.sh` 每一輪先用 `codex sandbox ... -- true` 探測 sandbox。起不來就把 Codex 記成無法執行（附上第一行錯誤），換下一個審查者（`claude -p`）。`scripts/test-run-review.sh` 用 stub 驗證這個判斷。絕不改用不帶 sandbox 的參數，也不放寬審查者的限制。
- 審查者不在原本的 checkout 裡執行：`run-review.sh` 每一輪把已提交、有追蹤的檔案複製到暫存資料夾，在那裡執行，結束後刪除，所以 `backup/` 這類被 git 忽略或沒追蹤的檔案不會出現在審查者的工作目錄裡。Codex 和 Claude 也不能讀這個 repo 的每個工作目錄、`~/.ssh` 等金鑰和登入檔，以及 `PR_REVIEW_DENY_READ` 列出的路徑（#62）。`agy` 擋不住，所以暫時不用。
- `claude -p` 在 agent-host 上的限制有效：`--allowedTools` 允許的 `cat` 能跑，`touch`、寫檔工具和 `gh pr merge` 都被擋。

### 從 Mac 連到 agent 帳號

`run-cmux-up`、`run-deck-up` 和 `outbox-pull` 以 `agent@modern-caffeine` 連線。Owner 在 Mac 上設定一次：

- **agent 專用的金鑰**，不用 `sohoffice-claude_ed25519`（那把只給 `claude` 帳號；`run-cmux-up` 會拒絕）。例如：

  ```sh
  ssh-keygen -t ed25519 -f ~/.ssh/agent-modern-caffeine_ed25519
  ```

- **`~/.ssh/config`：** 以 `Match` 只設定以 `agent` 連線時的金鑰，不改以其他帳號連這台主機時的設定：

  ```text
  Match originalhost modern-caffeine user agent
    IdentityFile ~/.ssh/agent-modern-caffeine_ed25519
    IdentitiesOnly yes
    ForwardAgent no
    ServerAliveInterval 15
  ```

  `ServerAliveInterval` 讓斷掉的連線在一分鐘內被發現，分頁才會顯示斷線。
- **設定 `sohoffice-claude_ed25519` 的區塊要限定為 `user claude`**，例如 `Match originalhost modern-caffeine user claude`。`IdentityFile` 會累加：沒有限定帳號的 `Host modern-caffeine` 區塊裡的金鑰，以 `agent` 連線時也會用到。
- **遠端的 `~/.ssh/authorized_keys`：** 這把公鑰那一行建議加上前綴，只留需要的功能：

  ```text
  restrict,pty ssh-ed25519 AAAA... mac-to-agent@modern-caffeine
  ```

  `restrict` 關掉所有轉送和 pty；`pty` 讓分頁能接上 agent-deck。只有用 SSH tunnel 看那台機器的 md-preview 時（見〈[路徑與外部工具](#路徑與外部工具)〉），才改成 `restrict,pty,port-forwarding,permitopen="127.0.0.1:8721"`，只開放轉到 md-preview；停用 tunnel 後改回來。`authorized_keys` 由 Owner 修改，腳本不會碰。
- **自己確認：**

  ```sh
  ssh -G agent@modern-caffeine | grep -iE '^(user|identityfile|identitiesonly|forwardagent) '
  ```

  要看到 `user agent`、`identitiesonly yes`、`forwardagent no`，以及只有 agent 專用的那把 `identityfile`。

### session 分在兩台機器

專案的 session 可以分在兩台機器上跑，例如 orchestrator 在 agent-host（modern-caffeine）、designer 在 Mac。

- `.claude/sessions.json` 的 session 可以加選填欄位 `"machine": "<機器標籤>"`。標籤寫具體的主機名稱，例如 `modern-caffeine`，不寫 `agent-host` 這種群組：Mac 上的 `run-cmux-up` 也以它當 ssh 的主機（Owner 2026-12-04 決定，#42）。
- 每台機器有自己的標籤：環境變數 `SOHOFFICE_MACHINE`，沒有的話讀 `${XDG_CONFIG_HOME:-~/.config}/sohoffice-claude/machine` 的第一行。modern-caffeine 的 `agent` 帳號寫 `modern-caffeine`；Mac 不用設。
- 有 `machine` 的 session 只在標籤相同的機器上啟動；沒有 `machine` 的 session 只在沒有標籤的機器上啟動。所以沒用到這個欄位的專案，在 Mac 上行為完全不變。
- 在有標籤的機器上，`run-deck-up` 會列出被略過的 session（`designer: runs on <機器>; skipped on this machine`），`-n` 也一樣，不會連到別台機器。Claude Sessions VS Code 擴充套件也不顯示、不啟動別台機器的 session。
- Mac 上的 `run-cmux-up` 則在那台機器上啟動它們，並開分頁接上，見〈[別台機器上的角色](#別台機器上的角色)〉；`run-deck-up` 建立分身，見〈[別台機器角色的分身](#別台機器角色的分身)〉。在有標籤的機器上，沒有 `machine` 的 session 仍只列出、略過。
- `parent` 指向別台機器上的 session 時，`run-deck-up` 新建的 session 不設 parent，既有的 session 若還連著舊的 parent 就解除（`agent-deck session unset-parent`），並說明原因：agent-deck 的 parent 關係只在同一台機器上。

### 跨機器聯絡

2026-12-03 驗證過：Mac 和 agent-host（`agent` 帳號）上的 session 可以用 SendMessage 互相聯絡，兩個方向都通，回覆也收得到。做法是兩邊各開一個拋棄式 session，都開 Remote Control，互傳 ping 和 pong。

- **機制：** 經 Remote Control 轉送，不是本機的 session 通道。別台機器的 session 在 ListAgents 裡標成 `Remote Control`，訊息的寄件者是 `bridge:session_…`。
- **前提：**
  - 兩邊都登入同一個 Claude 帳號。
  - **收發雙方**都開 Remote Control。沒開的 session，ListAgents 不會列出別台機器的 session，也收不到它們的訊息。
- **名稱：** 別台機器的 session 以它的 Remote Control 名稱列出，也就是 `--remote-control` 給的名稱。`run-deck-up` 和 Claude Sessions 擴充套件給的是 `<project> <role>`，例如 `antoninus orchestrator`。對方本機的 session 名稱（例如 `xm-test-b7`）在別台機器上用不到。所以要跨機器聯絡的角色，`sessions.json` 都要設 `"remoteControl": true`。
- **限制：**
  - 送出時只得到「伺服器已收下」，沒有送達或已讀回條。是否交給對方，由收件 session 的權限設定決定，例如自動模式會直接收下。
  - 要確認對方收到，就請它回覆。
- 別台機器 session 傳來的訊息和其他 session 間的訊息一樣，不算 Owner 的核准或決定。
- Mac 上以 `run-cmux-up` 開的分頁只是接上遠端的 session，Remote Control 名稱不變。同一個角色不要同時在兩台機器上跑，否則會有兩個同名的 Remote Control session；`run-cmux-up` 會擋下這種情況。

### 把檔案交給 Owner（outbox）

agent-host 上的 session 不能把檔案放到 Owner 的 Mac 上，例如 playtest build。改成由 Owner 從 Mac 去拉，agent-host 不需要連進 Mac：

- **session（agent-host）：** 把要交的檔案放進 `agent` 帳號的 `~/outbox/<name>/`，例如 `~/outbox/duck-king/`。每次交付都整個換掉該資料夾的內容，再告訴 Owner 執行 `outbox-pull <name>`。
- **Owner（Mac）：** 先執行一次 `just install-outbox-pull`。之後 `outbox-pull duck-king` 會把 `~/outbox/duck-king/` 複製到 `~/Desktop/duck-king-playtest`；第二個參數可以指定別的資料夾。
- `<name>` 只能用英文字母、數字、`_`、`-`，以及不在開頭的 `.`：rsync 會把來源路徑交給主機的 shell，其他字元一律拒絕。`scripts/test-outbox-pull.sh` 驗證這點。
- 拉的是 outbox 的完整複本：outbox 裡已經沒有的檔案，Mac 上的那份也會刪掉。只有空的、新的，或之前由 `outbox-pull` 建立的資料夾（裡面有 `.outbox-pull`）才會寫入，其他資料夾一律拒絕，以免刪到別的東西。所以已經有內容的舊資料夾（例如手動複製過的 `~/Desktop/duck-king-playtest`），第一次要先清空。
- 主機預設是 `agent@modern-caffeine`，可用 `OUTBOX_HOST` 改。金鑰由 ssh 自己的設定決定，和 `run-cmux-up` 共用同一個 `Match` 區塊；見〈[從 Mac 連到 agent 帳號](#從-mac-連到-agent-帳號)〉。

## 新增項目

1. 依類型放進對應的目錄，例如 VS Code 擴充套件放在 `vscode/<名稱>/`；新的類型就新增一個頂層目錄，並補進〈[目錄結構](#目錄結構)〉。
2. 每個項目附一份 README，開頭是目錄，說明用途、安裝與設定。
3. 在〈[內容](#內容)〉的表格加一列。
