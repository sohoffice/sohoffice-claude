# gh-tickets

- [用途](#用途)
- [安裝](#安裝)
- [用法](#用法)
- [輸出](#輸出)
- [篩選規則](#篩選規則)
- [測試](#測試)

## 用途

列出 GitHub project board 上符合條件的 issue：依 issue type、label、board 的 Status 欄位和 issue 狀態篩選。讓 session 不必有人轉告，也能找到排隊中的工作，例如某個專案還在 Backlog、帶 `staging-failure` label 的 ticket。

harness skill 的〈Queued work〉一節說明 harness session 怎麼用它定時找出專案排給它的工作。

它用 `gh api graphql` 讀 board，所以需要已登入、看得到該 board 的 `gh`；只用 Python 標準函式庫。

## 安裝

```bash
just install-gh-tickets
```

把 `gh-tickets/gh-tickets` 連結到 `~/.local/bin/gh-tickets`。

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

## 測試

```bash
python3 gh-tickets/test-gh-tickets.py
```

測試用一個假的 `gh` 回傳固定的分頁資料，不連 GitHub。
