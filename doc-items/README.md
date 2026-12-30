# doc-items

- [用途](#用途)
- [安裝](#安裝)
- [用法](#用法)
- [索引](#索引)
- [讀項目和章節](#讀項目和章節)
- [檢查大小](#檢查大小)
- [什麼算項目](#什麼算項目)
- [測試](#測試)

## 用途

列出專案文件裡的工作項目（需求、設計決定、測試案例等有 ID 的內容），並只讀需要的那一個。需求、設計和測試文件可能有幾百 KB 到幾 MB，session 為了一個項目讀整份，會把用不到的內容帶進後面的每一回合；先看索引、再讀項目就不必。它也檢查有沒有項目大到連單獨讀都很貴。

它只讀不寫，只用 Python 標準函式庫，不連網路。

## 安裝

```bash
just install-doc-items
```

把 `doc-items/doc-items` 連結到 `~/.local/bin/`。

## 用法

在專案資料夾或它底下的任何資料夾執行：

```text
doc-items index [<檔案>...]                 每份文件（或指定的文件）的章節
doc-items index <檔案> <章節或 ID 前綴>      那裡的項目：ID、行號、大小、標題
doc-items read <ID>...                     這些項目，各標出檔案和行號
doc-items read <ID>#<小主題>                大項目裡的一個小主題，用編號或名稱
doc-items read <檔案>#<章節>                章節本身的文字，不含其中的項目
doc-items read <檔案>:<行號>                從那一行開始的項目、表格列或章節
doc-items check                            列出超過 8 KB 的項目，有的話失敗
doc-items check --base <ref>               只算這個分支新增的，或變得更大的
```

| 選項 | 說明 |
| :--- | :--- |
| `--full` | 超過 8 KB 也全部印出（`index` 和 `read`） |
| `--docs <資料夾>` | 文件所在的資料夾；預設是目前或上層資料夾裡最近的 `docs/`，讀其中所有的 `*.md` |

`<檔案>` 是從目前資料夾算起的路徑，或 `docs/` 裡路徑的結尾，例如 `design.md`、`core/design.md`。ID 不分大小寫。

例如：

```bash
doc-items index                         # 有哪些文件和章節
doc-items index design.md 訂單        # 這一章有哪些項目
doc-items read ORD-DD-03 ORD-DD-05      # 只讀這兩個
doc-items read design.md#訂單         # 這一章不屬於任何項目的說明
```

結束碼：成功是 0；有找不到的 ID、檔案或章節，或 `check` 找到太大的項目，是 1，原因寫在 stderr，其他找得到的仍會印出；參數錯誤是 2。

## 索引

第一層列出每個章節的行號、大小、扣掉項目後的文字大小（`own text`）、項目數和 ID 前綴：

```text
  line      size  own text  items  section

docs/design.md  96.2 KB, 41 work items
   231   24.3 KB    9.4 KB     16  訂單  [ORD-DD]
```

第二層一行一個項目：

```text
docs/design.md: ID, line, size, title; a work item inside another is indented
ORD-DD-03  300  2.0 KB  訂單編號由後端產生
```

不指定檔案時列各文件最高一層的章節，指定一份文件時列它的每一層。索引超過 8 KB 時改列高一層：全部文件的章節太多時，每份文件只列一行；一份文件的小節太多時，只列較高的幾層；項目太多時，只列有這些項目的小節。再指定檔案或小節往下看，或用 `--full` 全部列出。

## 讀項目和章節

- **超過 8 KB 的項目或章節**先印開頭，再列出它的全部部分，每個有編號、大小和名稱，所以不會漏看有哪些內容。用 `#<編號或名稱>` 讀其中一個；它仍然超過 8 KB 時再列一層，例如 `ID#7#2`。編號 0 是第一個部分之前的全部文字。
- **部分**是下一層的標題；沒有標題時，是以粗體開頭的條列或段落；都沒有時，是每個條列。只有一張大表格的項目分不出部分，這時印出它在檔案的哪幾行；太大的表格列只印開頭。
- **同一個 ID 有好幾處定義**時全部印出，例如設計文件寫了決定，測試文件又寫它怎麼驗證。合計超過 8 KB 時只列位置，用 `<檔案>:<行號>` 選一個。
- **`<檔案>#<章節>`** 可以用連結裡的 anchor、標題，或標題的一部分。章節裡的項目不印，原處註明略過了哪些。

## 檢查大小

一個項目最多 8 KB（8,192 位元組，約 2,700 個中文字），和 `read` 一次印出的上限相同。規則和拆分的寫法在 [`requirement-design`](../skills/requirement-design/SKILL.md) skill 的〈Work item size〉。`check` 有項目超過時結束碼是 1，所以可以放進 CI 或提交前的檢查：

```text
$ doc-items check --base origin/main
docs/design.md:231  9.6 KB  ORD-DD-03  412 bytes larger
docs/design.md:300  8.3 KB  ORD-DD-09  new
doc-items: 2 of 41 work items are over 8 KB, besides 5 that already were; split each, and keep its ID for the main part
```

- **裡面的其他項目不算。** 使用者故事底下的需求各自算大小，不算進使用者故事。
- **表格列**只在 ID 沒有其他定義時才算，大小是那一列。
- **`--base <ref>`** 和這個分支離開 `<ref>` 時的 commit 比，只擋新增的，以及比當時更大的項目；原本就超過、沒有變大的不擋。項目搬到別的文件不算新增；原處還在、又在別處定義同一個 ID 時，多出來的那個算新增。檢查的是工作目錄裡的內容，包含還沒 commit 的修改。
- **在 CI 裡**要取得足夠的歷史，才找得到兩邊共同的 commit，例如 `actions/checkout` 設 `fetch-depth: 0`；找不到時失敗，並說明原因。

## 什麼算項目

ID 是一個或多個以 `-` 連接的字，最後一段以數字開頭，例如 `ORD-DD-03`、`ORD-DD-54abc`、`US-17`。以下三種寫法定義一個項目：

| 寫法 | 範圍 |
| :--- | :--- |
| 標題 `#### <ID> ...`，第二到第六層都可以，ID 前可以有 `<a id>` | 到下一個同級或更高的標題 |
| 不縮排的條列 `- **<ID>** ...` | 到這個條列在 Markdown 裡結束為止：下一個不縮排的條列、標題、不縮排的程式碼區塊，或空行後不縮排的段落 |
| 表格列，第一格只有 ID | 那一列，連同表頭；只在 ID 沒有前兩種定義時才印，也不列在索引裡 |

程式碼區塊裡的內容、文件的第一層標題，以及只提到 ID 的地方，都不算。

## 測試

```bash
python3 doc-items/test-doc-items.py
```

測試把文件寫到暫存資料夾再讀，不碰任何專案。
