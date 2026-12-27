# cmux 側邊欄（agents-tree）

- [用途](#用途)
- [安裝](#安裝)
- [顯示什麼](#顯示什麼)
- [本機 session 的背景工作](#本機-session-的背景工作)
- [別台機器上的 session](#別台機器上的-session)
- [等 Owner 處理的請求](#等-owner-處理的請求)
- [限制](#限制)

## 用途

cmux 的自訂側邊欄：依群組列出工作區，每個工作區底下列出它的 agent session，每個 session 一個狀態圓點和一行狀態，一眼看出哪個 session 在跑、哪個閒著、哪個在等你。

## 安裝

```sh
just install-cmux-sidebar
```

- 把 `agents-tree.js` 複製到 `~/.config/cmux/sidebars/agents-tree.js`，再用 `cmux sidebar validate` 檢查。不用連結，因為主 clone 常停在別的 branch。
- 在 cmux 側邊欄按鈕上按右鍵，選 **agents-tree**。cmux 會在檔案改變時自動重新載入。
- 重複執行沒有問題。

## 顯示什麼

以 cmux 內建的 workspaces 範本為基礎，保留它的群組、拖曳排序、右鍵選單和重新命名，另外在每個工作區底下列出 session。範本工作區標題上紅色的 unread 數字，和右鍵選單的 Mark as Read／Mark as Unread 拿掉了，見〈[等 Owner 處理的請求](#等-owner-處理的請求)〉：

- **哪些分頁算 session：** 有 cmux agent 紀錄（Claude Code、Codex 等，cmux 的 hook 回報的）的終端機分頁，以及 `run-cmux-up` 替別台機器上的角色、和在本機 agent-deck 裡跑的角色開的分頁（標題 `<project> <role> @<machine>`、`<project> <role> @agent-deck`）。同一個分頁有好幾筆紀錄時只取最新的一筆；已結束的不列。
- **群組：** 群組標題就是它的錨點工作區（建立群組時選的第一個），所以那個工作區的 session 列在群組標題底下；群組收合時不列。
- **名稱：** 分頁的標題，也就是 session 的名稱，例如 `sohoffice-lab harness`；標題後面的狀態（`· shell`、`· idle` 等）和請求數（`· owner 2`）不列在名稱裡。
- **請求數：** 名稱右邊的琥珀色數字 badge，永遠完整顯示，名稱太長時由名稱截斷讓出空間；見〈[等 Owner 處理的請求](#等-owner-處理的請求)〉。
- **狀態：**

  | 狀態 | 顏色 | 來源 |
  |---|---|---|
  | Running | 藍 | 本機 `working` 而分頁標題不帶背景工作；別台機器 `running` |
  | Idle | 綠 | `idle`，本機的分頁標題不帶背景工作 |
  | Waiting for subagent、Waiting for shell、Monitoring | 藍 | 本機 `idle` 或 `working` 而分頁標題帶 `· subagent`、`· shell`、`· monitoring`，見下一節；別台機器 `subagent`、`shell`、`monitoring` |
  | Needs input | 橘 | 本機 `needs_input`；別台機器 `waiting` |
  | Error | 紅 | 別台機器 `error` |
  | Stopped、Not running、Offline、Unknown、Remote | 灰 | 別台機器，見下一節 |

- **點 session：** 切到它的分頁（`surface.focus`，帶上工作區），跨工作區也可以。點工作區標題則照範本的行為選取工作區。

## 本機 session 的背景工作

cmux 對本機 session 只回報 `working`、`idle`、`needs_input`：回合結束後，就算它在背景開的 subagent、shell 或 Monitor 還在跑，也只回報 `idle`；背景 subagent 一呼叫工具，cmux 又把它當成上層 session 在工作，改報 `working`（#122）。`background-status` hook（`just install-background-status`）在每個回合結束時讀 session 的 transcript，把還在跑的背景工作接在分頁標題後面（`sohoffice-claude harness · shell`）；下一個回合開始時拿掉；側邊欄在 cmux 回報 `idle` 或 `working` 時從標題讀出它，顯示時拿掉這一段。三種狀態的意思和別台機器的相同（見下一節）；哪些工作算、什麼時候清掉，見 [`background-status/README.md`](../background-status/README.md)。

- cmux 回報 `needs_input` 時照 cmux 的顯示，不看標題上的背景工作。
- 沒裝這個 hook 時，本機 session 照舊只有 Running、Idle、Needs input。

## 別台機器上的 session

cmux 的 hook 看不到別台機器上的 session。`run-cmux-up` 替它開的分頁裡，`scripts/remote_sessions.py` 會把 agent-deck 的狀態接在分頁標題後面（`… @modern-caffeine · idle`），側邊欄再從標題讀出來，顯示時拿掉這一段。做法見根目錄 README 的〈[別台機器上的角色](../README.md#別台機器上的角色)〉。在本機 agent-deck 裡跑的 session（`… @agent-deck`），cmux 的 hook 一樣看不到，所以做法和狀態都相同，只是不經過 SSH（#154）。

- `stopped`、`error`：agent-deck 回報的狀態。
- `waiting`：agent-deck 回報 `waiting`，而且 substate 是要有人處理的：`interactive-menu`（開著問題或權限提示）、`usage-limit`、`model-limit`、`account-blocked`（用量上限、model 不能用、帳號被擋）。agent-deck 其他的 `waiting`（做完一輪、停在空提示列）顯示成 Idle。
- `subagent`、`shell`、`monitoring`：回合已經結束，但它在背景開的工作還在跑（#83）。跟本機分頁一樣從 transcript 判斷，只算那個 claude 程序（agent-deck 的 tmux session 裡的程序）啟動後開的工作（#92）；規則見 [background-status README](../background-status/README.md#哪些工作算)：
  - `subagent`（Waiting for subagent）：背景的 subagent 或 workflow。
  - `shell`（Waiting for shell）：背景的 shell，直到它結束，例如在等審查或 CI 跑完。長駐的 shell，例如 dev server 或 `gh-tickets-watch`，只算啟動後 3 分鐘，之後顯示 Idle：開著它的 session 回合已經結束，只是在等外面的事，可以接新工作。怎麼認出長駐的 shell，見 [background-status README](../background-status/README.md#哪些工作算)。
  - `monitoring`（Monitoring）：開著的 Monitor。
  一次只顯示一種，順序是 subagent、shell、monitoring。正在跑的回合顯示 Running，開著問題或權限提示顯示 Needs input，都優先於這三種。transcript 或 claude 程序找不到時，才用 agent-deck 的 `background_work.kind`（`agent`、`workflow` 是 subagent，`bash` 是 shell，`monitor`、`watcher` 是 monitoring）：agent-deck 會漏報，例如背景 subagent 還在跑時回報 `background_work: null`，session 就顯示成 Idle。
- `not running`：agent-deck 沒列出這個 session。
- `offline`：連不上那台機器，例如沒連 VPN。
- `unknown`：agent-deck 之後新增、這裡還不認得的狀態。
- 標題後面沒有狀態（顯示 Remote）：分頁是這個功能加入前開的，或還沒讀到第一次。

回合結束時（`idle`、`waiting`、`subagent`、`shell`、`monitoring`），它把 `background-status/remote_status.py` 透過同一條 SSH 連線送到那台機器，判斷上面說的背景工作，並數最後一則回覆的請求。讀的是 role-context hook 在那台記下的當下對話（記錄的名稱是 agent-deck 的標題，或 `<群組> <標題>`），沒有紀錄或那份 transcript 已不在時，才用 agent-deck 列出的 `transcript_path`：agent-deck 的紀錄不會跟著 `/clear` 換成新對話（#77、#93）。算出數字後在狀態後面加上 ` · owner <n>`。Owner 回覆後，transcript 一有新訊息就算 0，最多晚 10 秒。transcript 的修改時間、大小和 claude 程序的啟動時間都沒變時，那台只回報這幾項，不再讀 transcript，沿用上次的結果；長駐的背景 shell 滿 3 分鐘或 Monitor 到期的時間一到，就再讀一次。

## 等 Owner 處理的請求

session 交還給 Owner 時，名稱右邊的琥珀色 badge 顯示回覆裡「需要你做的事」底下編號請求的數量，`a.`、`b.` 選項不算（#90）。本機 session 由 `background-status` hook 在標題加上 ` · owner <n>`，下一個回合開始時拿掉；別台機器上的 session 見上一節。怎麼數，見 [`background-status/README.md`](../background-status/README.md#等-owner-處理的請求)。

看過但不打算回覆的請求，在 session 那一列按右鍵，選 Clear Request Badge，就把 badge 清掉（#124）；沒有 badge 時選單沒有這一項，其餘項目和那一列所屬的工作區或群組標題的右鍵選單相同。它只拿掉標題裡的 ` · owner <n>`，不會傳任何東西給 session；session 下一則留下請求的回覆會再顯示 badge。別台機器上的 session 由 `remote_sessions.py` 記住清掉的是哪一則回覆，所以之後每 10 秒的更新不會把它加回來。

範本在工作區標題上畫的紅色數字是 cmux 的 unread 通知數：點進分頁它就消失，不代表已經回覆，而且是整個工作區的合計，所以拿掉了，右鍵選單的 Mark as Read／Mark as Unread 也一併拿掉。cmux 的通知本身（左上角的鈴鐺、桌面通知）不受影響。釘選的圖示改成釘選就顯示。

## 限制

- 別台機器上的狀態最多晚 10 秒；`offline` 時最多晚 60 秒。
- 清掉的 badge 在這些情況會再出現：本機 session 重新啟動、`/resume` 或 compact 之後，仍有沒回覆的請求。別台機器上的，和在本機 agent-deck 裡跑的 session，清掉的是哪一則回覆有記下來，分頁重開後也不會再出現。
- 狀態和請求數也會出現在上方分頁列的標題裡，因為自訂側邊欄能讀的每個分頁資料只有標題。本機 session 也一樣。
- `cmux ssh` 開的遠端工作區應該能直接帶狀態，但 cmux 0.65.2 在 Linux x86_64 上下載 `cmux-tui` 時拿到 404，所以沒有採用（#52）。
