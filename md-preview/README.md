# md-preview

- [用途](#用途)
- [安裝](#安裝)
- [網址](#網址)
- [顯示什麼](#顯示什麼)
- [安全](#安全)
- [修改](#修改)

## 用途

本機的唯讀檔案瀏覽器，所有專案的 Claude session 共用。左邊是檔案樹，右邊顯示檔案：Markdown 跟 GitHub 一樣排版，包括 Mermaid 圖，右側有可點的大綱。session 要給 Owner 看檔案時，給它在 md-preview 上的網址，不只是路徑；全域 `~/.claude/CLAUDE.md` 的〈Showing Markdown to the user〉一節這樣規定。

## 安裝

```sh
just install-md-preview
```

- 把 `md-preview` 複製到 `~/.claude/md-preview/md-preview`。不用連結，因為主 clone 常停在別的 branch，連結會斷。
- 用 `local.md-preview.plist` 產生 `~/Library/LaunchAgents/local.md-preview.plist`，重新載入 launchd 的 `local.md-preview`，讓伺服器一直執行：登入時啟動，結束了會自動重啟。
- 執行的是 `/usr/bin/python3`，只用標準函式庫。紀錄在 `~/.claude/md-preview/server.log`。
- 重複執行沒有問題。

## 網址

網址對應檔案路徑：`http://127.0.0.1:8721/<根目錄>/<根目錄以下的路徑>`，資料夾結尾加 `/`。

| 根目錄 | 路徑 |
|---|---|
| `workspaces` | `~/workspaces` |
| `checkouts` | `~/checkouts` |
| `scratchpad` | `/private/tmp/claude-<uid>`（Claude 的 scratchpad） |

`md-preview url <路徑>` 印出檔案或資料夾的網址；不能顯示的會說明原因並以錯誤結束。指向某一節時加上 `#<標題 slug>`，規則跟 GitHub 相同，所以網址固定。

## 顯示什麼

- **Markdown**：GitHub 樣式（白底）、YAML front matter 表格、程式碼上色、Mermaid 圖，右側大綱點一下就跳到那一節，網址也跟著變。資料夾裡有 README 時，跟 GitHub 一樣顯示在檔案列表下面。
- **其他檔案**：圖片與 SVG 直接顯示，文字檔當程式碼上色顯示；二進位檔與超過 5 MB 的文字檔只給原始檔連結。
- **看不到的**：根目錄以外的檔案、點開頭的檔案（如 `.env`）、`.git` 裡的東西，以及指到根目錄以外的連結。點開頭的資料夾（如 `.claude`、`.github`）會顯示。

## 安全

- 只聽 `127.0.0.1`，只接受 Host 為 `127.0.0.1:8721` 或 `localhost:8721` 的請求，擋掉 DNS rebinding。
- Markdown 經 DOMPurify 消毒後才顯示；原始檔回應帶 `Content-Security-Policy: sandbox` 與 `X-Content-Type-Options: nosniff`，SVG 單獨開也不能執行 script。
- 頁面從 jsdelivr 與 cdnjs 載入固定版本的 marked、DOMPurify、highlight.js、Mermaid 與 github-markdown-css；檔案內容不會送出本機。

## 修改

在這個資料夾修改並走 PR，合併後在主 clone 執行 `just install-md-preview`。要在別的 port 試跑：`MD_PREVIEW_PORT=8722 ./md-preview serve`。
