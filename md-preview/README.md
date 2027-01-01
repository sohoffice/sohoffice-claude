# md-preview

- [用途](#用途)
- [安裝](#安裝)
- [網址](#網址)
  - [從手機和其他裝置看](#從手機和其他裝置看)
  - [從 Mac 看別台機器](#從-mac-看別台機器)
- [顯示什麼](#顯示什麼)
- [安全](#安全)
- [修改](#修改)

## 用途

本機的唯讀檔案瀏覽器，所有專案的 Claude session 共用。左邊是檔案樹，右邊顯示檔案：Markdown 跟 GitHub 一樣排版，包括 Mermaid 圖，右側有可點的大綱。session 要給 Owner 看檔案時，給它在 md-preview 上的網址，不只是路徑；全域 `CLAUDE.md`（repo 的 [`global/AGENTS.md`](../global/AGENTS.md)，部署到 `~/.claude/CLAUDE.md`）的〈Showing Markdown to the user〉一節這樣規定。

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

### 從手機和其他裝置看

機器照根目錄 README 的〈[從手機開啟服務](../README.md#從手機開啟服務)〉設好之後，Owner 的手機、平板和 Mac 都用同一個網址：`https://<機器的 Tailscale 名稱>:8451/<根目錄>/...`。`md-preview url` 會直接印出這種網址，名稱來自 `~/.config/sohoffice-claude/tailnet-host`。改了這個檔案要重新執行 `just install-md-preview`。

### 從 Mac 看別台機器

那台機器設好上一節的入口時，直接開它的 8451，不用這一節的 tunnel。

伺服器只聽 `127.0.0.1`，所以 Owner 用 SSH port forward 看 agent-host 上的檔案，不開對外的埠。Mac 自己的 md-preview 已經用了 8721，所以每台機器轉到自己的本機埠，例如 modern-caffeine 用 18721：

```sh
just install-md-preview-tunnel agent@modern-caffeine 18721
```

- 安裝常駐服務 `local.md-preview-tunnel.<host>`，執行 `ssh -N -L 127.0.0.1:<本機埠>:127.0.0.1:8721 <帳號>@<host>`：登入時啟動，結束了會自動重啟。macOS 上是 launchd agent（`~/Library/LaunchAgents/local.md-preview-tunnel.<host>.plist`），一樣由 `scripts/service.sh` 產生。只支援 macOS：Linux 上的 systemd 在離線時連續失敗幾次後就不再重啟，所以腳本在 Linux 上直接報錯。
- 要再加一台機器，用另一個本機埠再執行一次；同一台機器再執行一次，就換成新的設定。本機埠已經設給另一台機器的 tunnel（即使它現在離線或停用），或有別的程式在聽時，腳本報錯結束，不裝服務。
- 轉發只綁在 Mac 的 `127.0.0.1`，md-preview 不會開放給網路上的其他機器。
- `ServerAliveInterval=15`、`ServerAliveCountMax=3`：休眠或換網路後斷掉的連線，45 秒內會結束，服務再開新的連線。
- 沒有網路或沒連 VPN 時，ssh 連不上就結束，服務約每 10 秒重試一次（launchd 的重啟間隔），本機埠這段時間沒人在聽，網址會打不開。網路恢復後，下一次重試就會連上，不用手動做什麼。每次失敗會在 log 記一行，log 不會自動輪替，一整天離線約多 8,600 行。
- `ExitOnForwardFailure=yes`：本機埠被別的程式佔用時，ssh 直接報錯結束，不會看起來連上了卻沒在轉。這時服務會一再重試，log 裡一直出現 `Address already in use`，直到埠空出來。
- 登入不能需要輸入：服務沒有終端機可以問密碼，重新開機後也一樣。沒有密碼的金鑰直接可用。有密碼的金鑰，只放進 ssh-agent 不夠，重新開機後 agent 是空的：先執行 `ssh-add --apple-use-keychain <金鑰>` 把密碼存進 Keychain，再在 `~/.ssh/config` 那台機器的 `Match` 區塊加 `UseKeychain yes`、`AddKeysToAgent yes`。ssh 設定照根目錄 README 的〈[從 Mac 連到 agent 帳號](../README.md#從-mac-連到-agent-帳號)〉，那台的 `authorized_keys` 要允許轉到 `127.0.0.1:8721`。
- 紀錄在 `~/.claude/md-preview/tunnel-<host>.log`。macOS 上看狀態：`launchctl print gui/$(id -u)/local.md-preview-tunnel.<host>`。停用的方法見〈[常駐服務](../README.md#常駐服務)〉。

裝好後開 `http://127.0.0.1:18721/`。在那台機器上設 `MD_PREVIEW_URL=http://127.0.0.1:18721`（例如放進該帳號 `~/.claude/settings.json` 的 `env`），`md-preview url` 印出的就是 Mac 上能直接開的網址。`MD_PREVIEW_URL` 優先於 `tailnet-host`，改用 Tailscale 入口時要刪掉它。

## 顯示什麼

- **Markdown**：GitHub 樣式（白底）、YAML front matter 表格、程式碼上色、Mermaid 圖，右側大綱點一下就跳到那一節，網址也跟著變。資料夾裡有 README 時，跟 GitHub 一樣顯示在檔案列表下面。
- **HTML**：`.html`、`.htm` 直接顯示成頁面，旁邊的 CSS、script 和圖片照相對路徑載入。標題列的「原始碼」按鈕改看上色的原始碼，再按一次回到頁面；超過 5 MB 的沒有這個按鈕。頁面在沙箱裡執行（見〈[安全](#安全)〉），所以有這些限制：
  - 不能用 ES module（`<script type="module">`）、`fetch` 讀旁邊的檔案和 `localStorage`，Chrome 和 Firefox 也不載入旁邊的字型檔，所以需要 dev server 的 app 會是空白頁。
  - 表單不能送出，在 Chrome 和 Firefox 連 `submit` 事件都不會觸發；`alert`、`confirm`、`prompt` 不會出現。
  - 以 `/` 開頭的路徑找不到檔案，因為網址的最上層是 md-preview，不是網站的根目錄。
  - 在頁面裡按連結換頁時，網址列不會跟著變，重新載入會回到原本的檔案。
- **其他檔案**：圖片與 SVG 直接顯示，文字檔當程式碼上色顯示；二進位檔與超過 5 MB 的文字檔只給原始檔連結。
- **側邊欄**：☰ 按鈕收合或展開。桌面寬度會記住狀態，換頁、重新載入後不變；手機寬度平常收著，打開後換頁就自動收起。
- **看不到的**：根目錄以外的檔案、點開頭的檔案（如 `.env`）、`.git` 裡的東西，以及指到根目錄以外的連結。點開頭的資料夾（如 `.claude`、`.github`）會顯示。

## 安全

- 只聽 `127.0.0.1`，只接受 Host 為 `127.0.0.1`、`localhost` 或 `tailnet-host` 裡的名稱（任何埠，讓 port forward 能用）的請求，擋掉 DNS rebinding。`MD_PREVIEW_URL` 只影響 `url` 印出的網址，不影響伺服器接受哪些 Host。
- 沒有登入：經 Tailscale 能連到 8451 的裝置，都看得到三個根目錄裡的檔案。
- Markdown 經 DOMPurify 消毒後才顯示；原始檔回應帶 `Content-Security-Policy: sandbox` 與 `X-Content-Type-Options: nosniff`，SVG 單獨開也不能執行 script。
- HTML 會執行自己的 script，所以放在 `Content-Security-Policy: sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox` 的沙箱裡，讀不到 md-preview 的頁面、`/_api` 和其他檔案的內容。iframe 也設了同樣的 `sandbox`，所以頁面換到外部網站後限制仍在；md-preview 自己的頁面帶 `Cross-Origin-Opener-Policy: same-origin`，所以頁面開出的新視窗也和它無關。兩者都不能把整個分頁換掉。**不能加 `allow-same-origin`**：加了之後，任何一個 HTML 都能讀遍三個根目錄並傳出去。沙箱擋不住的：
  - 頁面仍能向外部網路發請求，把自己的內容送出去。
  - 頁面能用 `<script src>` 執行三個根目錄裡它猜得到路徑的 `.js`，看到那個檔案定義的全域變數。
  - 頁面看得到自己的網址，包括下一項的 token，能把它傳出去。
- HTML、CSS 和 script 只在 `/_page/<token>/` 底下以真正的類型送出，token 每次啟動伺服器時隨機產生；在 `/_raw/` 底下一律是純文字。別的網站讀不到 token，就不能從 Owner 的瀏覽器載入本機的 script 或 CSS 來探測內容。顯示過的頁面把 token 傳出去時，這層保護就失效，直到伺服器重新啟動。
- md-preview 自己的頁面從 jsdelivr 與 cdnjs 載入固定版本的 marked、DOMPurify、highlight.js、Mermaid 與 github-markdown-css，不會把檔案內容送出本機。

## 修改

在這個資料夾修改並走 PR，合併後在主 clone 執行 `just install-md-preview`。要在別的 port 試跑：`MD_PREVIEW_PORT=8722 ./md-preview serve`。Host 檢查、網址和 HTML 沙箱的測試在 `python3 slides/test-slides.py`。
