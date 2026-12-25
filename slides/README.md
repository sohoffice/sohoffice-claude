# slides

- [用途](#用途)
- [安裝](#安裝)
- [網址](#網址)
- [安全](#安全)
- [修改](#修改)

## 用途

常駐的簡報伺服器，所有專案共用。專案把 Slidev 簡報 build 到 `~/slides/<專案>/<簡報>/`，Owner 用瀏覽器就能看，手機也可以。簡報不靠 session 開著：session 結束或電腦重新開機後，網址照樣能開。

build 時 `--base` 要和網址的路徑相同，否則 JS 和 CSS 載入失敗，頁面一片空白：

```sh
slidev build --base /<專案>/<簡報>/ --out ~/slides/<專案>/<簡報>
```

## 安裝

```sh
just install-slides
```

- 把 `slides` 複製到 `~/.claude/slides/slides`，並安裝常駐服務 `local.slides`（macOS 是 launchd agent，Linux 是 systemd 使用者 unit，見根目錄 README 的〈[常駐服務](../README.md#常駐服務)〉）。
- `~/slides` 不存在時會建立。
- 執行的是 `/usr/bin/python3`，只用標準函式庫。紀錄在 `~/.claude/slides/server.log`。
- 重複執行沒有問題。改了 `~/.config/sohoffice-claude/tailnet-host` 之後要再執行一次。
- 裝完會確認 `127.0.0.1:3041` 由它回應；被別的程式佔用時報錯，並列出在聽這個 port 的程式。

## 網址

| 從哪裡看 | 網址 |
|---|---|
| 本機 | `http://127.0.0.1:3041/<專案>/<簡報>/` |
| 手機和其他裝置 | `https://<機器的 Tailscale 名稱>:8450/<專案>/<簡報>/`，設定方法見〈[從手機開啟服務](../README.md#從手機開啟服務)〉 |

`~/.claude/slides/slides url <路徑>` 印出 `~/slides` 底下檔案或資料夾的網址：機器設好 Tailscale 名稱時印第二種，否則印第一種。路徑不存在或不在 `~/slides` 底下時以錯誤結束。

簡報重新 build 之後，重新載入就看得到新版（回應帶 `Cache-Control: no-cache`）。某一頁的網址（例如 `.../<簡報>/2`）也能直接開或重新載入：沒有這個檔案時，伺服器回那份簡報的 `index.html`。

## 安全

- 只聽 `127.0.0.1`，只接受 Host 為 `127.0.0.1`、`localhost` 或這台機器的 Tailscale 名稱的請求，其他回 403，擋掉 DNS rebinding。
- `~/slides` 底下的東西全部看得到，包括檔案列表，所以只放 build 好的簡報。

## 修改

在這個資料夾修改並走 PR，合併後在主 clone 執行 `just install-slides`。要在別的 port 試跑：`SLIDES_PORT=3042 ./slides serve`。

測試：`python3 slides/test-slides.py`，也測 md-preview 的 Host 檢查和網址。用暫時的家目錄和空的 port，不碰安裝好的服務。
