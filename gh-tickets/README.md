# gh-tickets

- [用途](#用途)
- [安裝](#安裝)
- [用法](#用法)
- [輸出](#輸出)
- [篩選規則](#篩選規則)
- [背景等待：gh-tickets-watch](#背景等待gh-tickets-watch)
- [測試](#測試)

## 用途

列出 GitHub project board 上符合條件的 issue：依 issue type、label、board 的 Status 欄位和 issue 狀態篩選。讓 session 不必有人轉告，也能找到排隊中的工作，例如某個專案還在 Backlog、帶 `staging-failure` label 的 ticket。

harness skill 的〈Queued work〉一節說明 harness session 怎麼用 `gh-tickets-watch` 在背景等專案排給它的工作。

它用 `gh api graphql` 讀 board，所以需要已登入、看得到該 board 的 `gh`；只用 Python 標準函式庫。

## 安裝

```bash
just install-gh-tickets
```

把 `gh-tickets/gh-tickets` 和 `gh-tickets/gh-tickets-watch` 連結到 `~/.local/bin/`。

## 用法

```text
gh-tickets --project <owner>/<number> [--type T] [--label L]... [--status S]
           [--state open|closed|all] [--format json|table]
```

| 參數 | 必填 | 說明 |
| :--- | :--- | :--- |
| `--project` | 是 | board 的擁有者（組織或使用者）和編號，例如 `sohoffice-next/3` |
| `--type` | 否 | GitHub 的 issue type，例如 `Bug` |
| `--label` | 否 | issue 必須有的 label；可以重複，每個都要有 |
| `--status` | 否 | board 的 Status 欄位，例如 `Ready` |
| `--state` | 否 | `open`（預設）、`closed` 或 `all` |
| `--format` | 否 | `json`（預設）或 `table` |

例如：

```bash
gh-tickets --project sohoffice-next/3 --type Bug --label staging-failure --status Backlog
```

## 輸出

JSON 陣列，依 repository 和編號排序，每個 issue 一個物件：

```json
[
  {
    "number": 279,
    "title": "[test] staging-failure relay",
    "url": "https://github.com/sohoffice-next/antoninus-project/issues/279",
    "repository": "sohoffice-next/antoninus-project",
    "state": "closed",
    "type": null,
    "status": "Done",
    "labels": ["staging-failure"]
  }
]
```

沒有設定 type 或不在任何 Status 的 issue，該欄是 `null`。`--format table` 印出給人看的表格。

結束碼：成功是 0；參數錯誤，或讀不到 board（不存在或沒有權限）是 2，原因寫在 stderr。

## 篩選規則

- 讀 board 上的每一個項目，只留下 issue；pull request 和草稿項目略過。
- 比對都不分大小寫。
- `--type` 只看 GitHub 的 issue type，不看 label：帶 `bug` label 但 type 是 Task 的 issue 不算 Bug。
- `--project` 的擁有者先當成組織查，查不到再當成使用者。

## 背景等待：gh-tickets-watch

session 在背景執行它（Claude Code 的 `run_in_background`）。它等待時不花 session 的用量，只在結束時叫醒 session，所以沒有排隊工作時，session 不會每次都被叫醒。

```text
gh-tickets-watch [--every SECONDS] [--name NAME] -- <gh-tickets 參數> [-- <gh-tickets 參數>]...
gh-tickets-watch --status [--name NAME]
```

- 每個 `--` 後面是一組檢查，寫法和 `gh-tickets` 的參數一樣，例如一張 Queued work 表。它會在 `gh-tickets` 的參數後面自己加上 `--format json`。
- 啟動時先檢查一次，之後每 `--every` 秒（預設 7200，即 2 小時）再檢查。
- 任何一組列出 issue 時，印出這些 issue（去除重複）並結束，結束碼 0。
- 任何一組出錯時（網路、權杖、讀不到 board），印出錯誤並結束，結束碼 2，不會默默一直重試。
- 同一個 `--name`（預設是目前資料夾的名稱加上完整路徑的雜湊，兩個同名但不同位置的資料夾不會共用）只跑一個：新的會停掉舊的，舊的印出「replaced by a newer watcher」並以 3 結束。程序 ID 記在 `~/.cache/gh-tickets-watch/<NAME>.pid`。
- `--status` 印出該名稱的監看是否在跑，在跑是 0，沒有是 1。

例如：

```bash
gh-tickets-watch -- --project sohoffice-next/3 --label harness --status Backlog \
                 -- --project sohoffice-next/3 --type Bug --label staging-failure --status Backlog
```

## 測試

```bash
python3 gh-tickets/test-gh-tickets.py
python3 gh-tickets/test-gh-tickets-watch.py
```

測試用假的 `gh` 和假的 `gh-tickets` 回傳固定資料，不連 GitHub。
