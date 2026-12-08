# CryptVerify 对 NGCC 候选算法的评估汇总

https://cryptverify-ngcc.github.io/

用 NGCC 第一轮候选算法检验 CryptVerify 的形式化验证能力。页面把 CryptVerify 在验证中得到的发现，与同行公开的发现
（NGCC 公开评论论坛、ngcc.dev 安全报告、ePrint 上的论文与报告等）逐项比对，每项发现归入三类之一：

| 标记 | 归属 | 判定 |
|---|---|---|
| ★ | CryptVerify 首次发现 | CryptVerify 报告了，且没有任何同行来源报告（或同行的报告日期都晚于 CryptVerify） |
| ◆ | CryptVerify 同样发现 | 同行先报告（或日期不明），CryptVerify 的验证也发现了同一项：不是首次，但做得到 |
| ○ | 同行发现 | 只有同行报告；属于验证范围（实现、文档）的，逐项写明 CryptVerify 未报告的原因 |

目前收录哈希算法，其他类别陆续更新。

## 仓库结构

```
index.html, assets/        页面（不随数据更新而改动，不认识任何具体来源）
data/<family>.json         页面读取的数据，由 harness 生成，不要手改
sources/registry.json      算法类别和数据来源的登记表，CryptVerify 排第一
sources/<family>/
  cryptverify.json         CryptVerify 的结果文件      ← CryptVerify 每次更新只换这个文件
  <来源 id>.json           各同行来源的条目            ← collect 抓取，或手工放入
  candidates.json          候选算法名单（collect 从 NGCC 列表页补充）
  findings.json            台账：哪些条目是同一项发现，以及标题、摘要、设计方回应、未报告原因
  raw/                     需要人工转述的原文（ngcc-harness 各算法的 pseudocode.md 节选）
harness/                   生成数据的程序（Python 3 标准库，无其他依赖）
```

## 日常更新

```
python3 -m harness update        # 重新抓取有链接的来源，重新生成 data/
python3 -m harness status        # 各来源多少条、哪些是新增待归并的
python3 -m harness serve         # 本机预览 http://127.0.0.1:8000/
```

`update` 之后新增的条目不会丢：在归并之前，它们各自单独成一项并在页面上标“新增，待归并”
（论坛留言则先列在该算法末尾）。归并见下文“判断哪些是同一项发现”。提交并推送后 GitHub Pages 即更新。

### 更新 CryptVerify 的结果

替换 `sources/<family>/cryptverify.json`，然后 `python3 -m harness update`。文件格式：

```json
{"source": "cryptverify", "family": "hash", "updated_at": "2026-12-02T01:47:14Z",
 "candidates": [
  {"name": "AXIS", "status": "done", "finished_at": "2026-11-30T18:47:22Z", "records": 37,
   "findings": [
    {"id": "cv-b9ed28af61", "title": "…", "type": "implementation_defect",
     "variants": ["AXIS-512"], "situation": ["要点一", "要点二"], "text": "发现报告全文（Markdown）"}]}]}
```

- 列在 `candidates` 里的算法即“已验证”；`status` 为 `done` 表示发现已整理完成。
- `type`：`implementation_defect`（实现缺陷）、`mismatch`（文档与实现不一致）、`inconsistency`（文档内部不一致）、
  `underspecified`（文档未定义）。
- `id` 要稳定：id 不变的发现保持原来的归并结果；新 id 是新增条目，需要比对后才算作“首次发现”或“同样发现”。
- 也可以直接导入 CryptVerify 网站旧的页面导出：`python3 -m harness import-cryptverify 旧导出的/data/hash.json`。

注意：CryptVerify 网站原来的 `known_issues.py export <本仓库>` 会用旧页面覆盖这里的 `index.html` 和 `data/`，不要再对本仓库使用。

### 添加新的数据来源

只需要一个链接或一个文件：

```
# 一个表格的链接（CSV，或 JSON 数组）
python3 -m harness add-source labx --label "X 实验室报告" --short "X 实验室" --url https://example.org/findings.csv
# 或仓库里的一个文件
python3 -m harness add-source labx --label "X 实验室报告" --path sources/hash/inbox/labx.csv
python3 -m harness update
```

表格每行一条，列名按常见写法自动识别（`candidate`/`algorithm`、`title`、`text`/`description`、`url`/`link`、`date`、
`scope`/`type`、`id`）；列名不同就在 `sources/registry.json` 该来源下用 `"columns": {"candidate": "列名", …}` 指明。
更多选项（筛选行、附加信息、每条的链接模板）见 `harness/adapters/table.py`，`registry.json` 里的 `paper` 是完整例子。

不是表格的来源，直接写条目文件 `sources/<family>/<id>.json` 并在 `registry.json` 登记 `"adapter": "file"`：

```json
{"items": [{"id": "x-1", "candidate": "AXIS", "title": "…", "text": "原文", "summary": "中文转述",
            "url": "https://…", "date": "2026-12-03", "scope": "implementation"}]}
```

新来源自动出现在页面的数据来源、统计和筛选里，页面不用改。

来源的 adapter：`file`（文件本身就是数据）、`table`（表格链接或文件）、`niccs-forum`（NGCC 论坛，同时提供候选算法名单）、
`ngcc-dev`（ngcc.dev 报告页与 ngcc-harness 清单）。

## 判断哪些是同一项发现

两个来源说的是不是同一个问题，需要读过原文才能判断，这一步由人或模型完成，结果记在台账 `findings.json` 里：

```
python3 -m harness worksheet            # 打印待判断的内容：新增条目、已有发现、还没写原因的同行发现
python3 -m harness record answers.json  # 记录判断
python3 -m harness match --with "claude -p"   # 或者：把每个算法的 worksheet 交给一个命令判断并记录
```

`answers.json` 的写法（详见 `harness/review.py`）：

```json
{"AXIS": [
  {"item": "labx:x-1", "same": "hash-02-1", "note": "为什么是同一项"},
  {"item": "cryptverify:cv-123", "new": {}},
  {"item": "forum:ABC…", "other": "致谢"},
  {"finding": "hash-02-7", "set": {"missed": {"kind": "unverified", "reason": "…"}}}
]}
```

- `same`：并入已有发现；`new`：单独成一项（`{}` 表示标题、摘要取条目自己的）；`other`：不报告任何问题的留言。
  `other` 也用于经核对不构成缺陷的条目（包括 CryptVerify 的条目），写明原因，页面列在该算法末尾，不计入统计。
- 归并前先核对：CryptVerify 的条目要对照设计文档、参考实现和 ICCS 的 API 说明（各提交包里的 README.txt）确认成立；
  “首次发现”要读过同行的原文（MechCrypto 的 result.pdf 里还有主要结论之外的次要结论）确认没有人报告过；
  同一来源把同一处缺口分列成几条的并为一项。
- CryptVerify 的新条目并入同行已有的发现即 ◆ 同样发现，`new` 则是 ★ 首次发现。
- `set.missed`：同行发现而 CryptVerify 未报告的原因，`kind` 的取值见 `harness/core.py` 的 `MISSED`。
  其中 `escaped` 表示漏判（问题在证明覆盖范围内而验证没有发现），页面的“漏判”数字就是它的条数。

`python3 -m harness check` 在有待归并条目、缺原因或台账引用失效时返回非零，可用于提交前检查。

来源的条目内容有变化（如 ngcc.dev 给某条补了后续说明）时 `status` 会提示；读过并确认台账仍然成立后运行
`python3 -m harness ack`。
