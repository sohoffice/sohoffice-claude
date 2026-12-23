# md-preview

- [用途](#用途)
- [安裝](#安裝)
- [網址](#網址)
  - [從 Mac 看別台機器](#從-mac-看別台機器)
- [顯示什麼](#顯示什麼)
- [安全](#安全)
- [修改](#修改)

## 用途

本機的唯讀檔案瀏覽器，所有專案的 Claude session 共用。左邊是檔案樹，右邊顯示檔案：Markdown 跟 GitHub 一樣排版，包括 Mermaid 圖，右側有可點的大綱。session 要給 Owner 看檔案時，給它在 md-preview 上的網址，不只是路徑；全域 `CLAUDE.md`（repo 的 [`global/user-CLAUDE.md`](../global/user-CLAUDE.md)，部署到 `~/.claude/CLAUDE.md`）的〈Showing Markdown to the user〉一節這樣規定。

## 安裝

```sh
just install-md-preview
```

- 把 `md-preview` 複製到 `~/.claude/md-preview/md-preview`。不用連結，因為主 clone 常停在別的 branch，連結會斷。
- 安裝常駐服務 `local.md-preview`，讓伺服器一直執行：登入時啟動，結束了會自動重啟。macOS 上是 launchd agent（`~/Library/LaunchAgents/local.md-preview.plist`），Linux 上是 systemd 使用者 unit（`~/.config/systemd/user/local.md-preview.service`；要在登出後繼續跑，帳號要開 linger）。兩者都由 `scripts/service.sh` 產生，見根目錄 README 的〈[常駐服務](../README.md#常駐服務)〉。
- 執行的是 `/usr/bin/python3`，只用標準函式庫。紀錄在 `~/.claude/md-preview/server.log`。
- 重複執行沒有問題。

## 網址

網址對應檔案路徑：`http://127.0.0.1:8721/<根目錄>/<根目錄以下的路徑>`，資料夾結尾加 `/`。

| 根目錄 | 路徑 |
|---|---|
| `workspaces` | `~/workspaces` |
| `checkouts` | `~/checkouts` |
| `scratchpad` | macOS 是 `/private/tmp/claude-<uid>`，Linux 是 `/tmp/claude-<uid>`（Claude 的 scratchpad） |

`md-preview url <路徑>` 印出檔案或資料夾的網址；不能顯示的會說明原因並以錯誤結束。指向某一節時加上 `#<標題 slug>`，規則跟 GitHub 相同，所以網址固定。

### 從 Mac 看別台機器

伺服器只聽 `127.0.0.1`，所以 Owner 用 SSH port forward 看 agent-host 上的檔案，不開對外的埠。Mac 自己的 md-preview 已經用了 8721，所以轉到別的本機埠：

```sh
ssh -N -L 18721:127.0.0.1:8721 agent@<agent-host>
```

再開 `http://127.0.0.1:18721/`。在那台機器上設 `MD_PREVIEW_URL=http://127.0.0.1:18721`（例如放進該帳號 `~/.claude/settings.json` 的 `env`），`md-preview url` 印出的就是 Mac 上能直接開的網址。

## 顯示什麼

- **Markdown**：GitHub 樣式（白底）、YAML front matter 表格、程式碼上色、Mermaid 圖，右側大綱點一下就跳到那一節，網址也跟著變。資料夾裡有 README 時，跟 GitHub 一樣顯示在檔案列表下面。
- **其他檔案**：圖片與 SVG 直接顯示，文字檔當程式碼上色顯示；二進位檔與超過 5 MB 的文字檔只給原始檔連結。
- **看不到的**：根目錄以外的檔案、點開頭的檔案（如 `.env`）、`.git` 裡的東西，以及指到根目錄以外的連結。點開頭的資料夾（如 `.claude`、`.github`）會顯示。

## 安全

- 只聽 `127.0.0.1`，只接受 Host 為 `127.0.0.1` 或 `localhost`（任何埠，讓 port forward 能用）的請求，擋掉 DNS rebinding。
- Markdown 經 DOMPurify 消毒後才顯示；原始檔回應帶 `Content-Security-Policy: sandbox` 與 `X-Content-Type-Options: nosniff`，SVG 單獨開也不能執行 script。
- 頁面從 jsdelivr 與 cdnjs 載入固定版本的 marked、DOMPurify、highlight.js、Mermaid 與 github-markdown-css；檔案內容不會送出本機。

## 修改

在這個資料夾修改並走 PR，合併後在主 clone 執行 `just install-md-preview`。要在別的 port 試跑：`MD_PREVIEW_PORT=8722 ./md-preview serve`。
