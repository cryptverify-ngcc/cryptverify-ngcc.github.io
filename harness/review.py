"""Placing what is new. Whether two sources report the same finding is a judgement: somebody (a person, or an agent
session) reads both. `worksheet` prints what there is to judge, `record` keeps the answers in the ledger, and
`match --with CMD` gives each candidate's worksheet to a command (an agent that answers with the JSON) and records it.

An answer file is JSON: {candidate: [answer, ...]}, each answer one of

    {"item": "source:id", "same": "<finding id>", "note": "why it is the same finding"}
    {"item": "source:id", "new": {"title": "…", "summary": "…", "scope": "…", "affected": "…"}}     a finding of its own
    {"items": ["source:id", …], "new": {…}}                    several new items that are one finding
    {"item": "source:id", "other": "what the message is"}      reports nothing (thanks, an announcement)
    {"finding": "<finding id>", "set": {"missed": {"kind": "…", "reason": "…"}, "response": "…", "response_note": "…",
                                         "title": "…", "summary": "…", "scope": "…", "affected": "…"}}

`new` may be {}: title, summary and scope are then the item's own.
"""
from __future__ import annotations

import json
import re
import subprocess

from . import core
from .build import from_item

FIELDS = ("title", "summary", "scope", "affected", "response", "response_note", "missed")
CLIP = 1500


def clip(text: str, limit: int = CLIP) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + f" …（以下 {len(text) - limit} 字省略，）"


def state(family: str):
    reg = core.registry()
    candidates = core.Candidates(family)
    items = core.Items(reg, family, candidates)
    book = core.ledger(family)
    return reg, candidates, items, book


def unexplained(items: core.Items, entry: dict, name: str, cv: str) -> list[dict]:
    """The findings of CryptVerify's scope that only peers report and that have no reason yet."""
    found = []
    for finding in entry.get("findings") or []:
        sources = {items.get(ref, name)["source"] for ref in finding.get("items") or [] if items.get(ref, name)}
        if sources and cv not in sources and finding.get("scope") in core.IN_SCOPE and not finding.get("missed"):
            found.append(finding)
    return found


def worksheet(family: str, names: list[str] | None = None) -> dict[str, str]:
    """Per candidate that has something to judge, the text to judge it from."""
    reg, candidates, items, book = state(family)
    cv = next(source["id"] for source in reg["sources"] if source.get("role") == core.CRYPTVERIFY)
    labels = {source["id"]: source.get("short") or source.get("label") or source["id"] for source in items.sources}
    pending = core.pending_items(items, book)
    wanted = {candidates.resolve(name) or name for name in names or []}
    sheets = {}
    for name in candidates.names():
        entry = book["candidates"].get(name) or {}
        new, missing = pending.get(name) or [], unexplained(items, entry, name, cv)
        if (wanted and name not in wanted) or not (new or missing):
            continue
        lines = [f"===== {name}", "", f"已有的发现（{len(entry.get('findings') or [])}）："]
        for finding in entry.get("findings") or []:
            sources = sorted({labels[ref.split(":", 1)[0]] for ref in finding.get("items") or [] if ref.split(":", 1)[0] in labels})
            lines.append(f"  {finding['id']} [{core.SCOPES.get(finding.get('scope'), finding.get('scope'))}] {finding.get('title')}"
                         f"（{'、'.join(sources)}）：{clip(re.sub(r'\s+', ' ', finding.get('summary') or ''), 400)}")
        if new:
            lines += ["", f"待归并的条目（{len(new)}）："]
            for item in new:
                head = " ".join(str(part) for part in (item.get("date"), item.get("author"), item.get("type_label"), item.get("title")) if part)
                body = "\n".join(part for part in (item.get("summary"), item.get("text"),
                                                   "；".join(f"{label}：{value}" for label, value in item.get("facts") or [])) if part)
                lines += ["", f"--- {item['ref']}　{labels[item['source']]}　{head}　{item.get('url') or ''}", clip(body)]
        if missing:
            lines += ["", f"同行发现而 CryptVerify 未报告、还没有写原因的（{len(missing)}）："]
            lines += [f"  {finding['id']} [{core.SCOPES.get(finding['scope'])}] {finding.get('title')}" for finding in missing]
        sheets[name] = "\n".join(lines)
    return sheets


INSTRUCTIONS = """你在整理一个候选密码算法的“发现”台账。下面是该算法已有的发现，以及各来源新出现、尚未归并的条目。
逐条判断每个待归并条目：
- 与某个已有发现是同一个问题 → {"item": "来源:编号", "same": "已有发现的 id", "note": "一句话说明为什么是同一项"}
- 是一个新的发现 → {"item": "来源:编号", "new": {"title": "不超过 30 字的中文标题", "summary": "2-5 句中文摘要：问题是什么、影响哪些变体或代码、证据强度", "scope": "design|implementation|side-channel|documentation", "affected": "受影响的变体或实现"}}
  几个待归并条目说的是同一个新发现时用 {"items": ["来源:编号", …], "new": {…}}
- 不报告任何问题（致谢、版本公告、一般性提问） → {"item": "来源:编号", "other": "一句话说明它是什么"}
设计方的回复归入它所回应的发现（same），并可用 {"finding": "id", "set": {"response": "confirmed|fix_proposed|disputed|replied", "response_note": "一句话"}} 更新设计方回应。
对“还没有写原因”的发现，如果能从材料判断，用 {"finding": "id", "set": {"missed": {"kind": "KINDS", "reason": "一两句话"}}}；判断不了就不写。
只依据给出的材料，不添加来源没有的结论；算法名、函数名、2^64 这类写法保持原样；编号必须原样照抄。
只回答一个 JSON 对象：{"候选算法名": [ …以上各条… ]}，不要任何其他文字。
"""


def record(family: str, answers: dict, log=print) -> None:
    """Keep the answers in the ledger. Anything unknown (a candidate, an item, a finding, a scope) is refused and
    nothing is written, so an answer made from older files is not kept."""
    reg, candidates, items, book = state(family)
    sources = {source["id"]: source for source in items.sources}
    for raw, listed in answers.items():
        name = candidates.resolve(raw)
        if not name:
            raise core.HarnessError(f"没有这个候选算法：{raw}")
        entry = book["candidates"].setdefault(name, {"findings": []})
        findings = entry.setdefault("findings", [])
        by_id = {finding["id"]: finding for finding in findings}
        placed = 0
        for answer in listed:
            if "finding" in answer:
                finding = by_id.get(answer["finding"])
                changes = answer.get("set") or {}
                if not finding or set(changes) - set(FIELDS):
                    raise core.HarnessError(f"{name}：没有这个发现或有不认识的字段：{answer}")
                check(changes)
                finding.update(changes)
                continue
            refs = answer.get("items") or [answer.get("item")]
            found = [items.get(ref, name) for ref in refs]
            if not all(found):
                raise core.HarnessError(f"{name}：来源里没有这一条：{refs}")
            for group in findings + (entry.get("other") or []):  # judged again: it leaves where it was
                group["items"] = [ref for ref in group.get("items") or [] if ref not in refs]
                for ref in refs:
                    (group.get("match_notes") or {}).pop(ref, None)
            if "same" in answer:
                finding = by_id.get(answer["same"])
                if not finding:
                    raise core.HarnessError(f"{name}：没有这个发现：{answer['same']}（要新建用 new）")
                finding["items"] += refs
                if answer.get("note"):
                    finding.setdefault("match_notes", {}).update({ref: str(answer["note"])[:500] for ref in refs})
            elif "new" in answer:
                made = from_item(found[0], sources[found[0]["source"]]) | {"items": list(refs)}
                made.pop("pending")
                check(answer["new"] or {})
                made.update({field: value for field, value in (answer["new"] or {}).items() if field in FIELDS})
                while made["id"] in by_id:
                    made["id"] += "-2"
                findings.append(made)
                by_id[made["id"]] = made
            elif "other" in answer:
                entry.setdefault("other", []).append({"note": str(answer["other"]), "items": list(refs)})
            else:
                raise core.HarnessError(f"{name}：这一条要有 same、new 或 other：{answer}")
            placed += len(refs)
        entry["findings"] = [finding for finding in findings if finding.get("items")]
        if entry.get("other") is not None:
            entry["other"] = [group for group in entry["other"] if group.get("items")]
        log(f"  {name}：归并 {placed} 条")
    book["reviewed_at"] = core.stamp()
    core.write_json(core.ledger_file(family), book)


def check(fields: dict) -> None:
    if "scope" in fields and fields["scope"] not in core.SCOPES:
        raise core.HarnessError(f"scope 只能是 {'、'.join(core.SCOPES)}：{fields['scope']}")
    if "response" in fields and fields["response"] not in core.RESPONSES:
        raise core.HarnessError(f"response 只能是 {'、'.join(core.RESPONSES)}：{fields['response']}")
    if "missed" in fields and (fields["missed"] or {}).get("kind") not in core.MISSED:
        raise core.HarnessError(f"missed.kind 只能是 {'、'.join(core.MISSED)}：{fields['missed']}")


def reply_json(text: str) -> dict:
    """The JSON object of an agent's reply, with or without a code fence or words around it."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("回答里没有 JSON")
    return json.loads(text[start:end + 1])


def match(family: str, command: str, names: list[str] | None = None, log=print) -> None:
    """Each candidate's worksheet to `command` on its standard input; its reply is recorded. A candidate whose reply
    cannot be used stays pending."""
    instructions = INSTRUCTIONS.replace("KINDS", "|".join(kind for kind in core.MISSED if kind != "pending"))
    for name, sheet in worksheet(family, names).items():
        log(f"{name}：交给 {command.split()[0]} 判断…")
        try:
            done = subprocess.run(command, shell=True, input=instructions + "\n" + sheet, capture_output=True, text=True, timeout=1800)
            if done.returncode:
                raise ValueError((done.stderr or done.stdout).strip()[-300:])
            record(family, reply_json(done.stdout), log)
        except (ValueError, core.HarnessError, subprocess.TimeoutExpired) as error:
            log(f"  没有记录，仍待归并：{error}")
