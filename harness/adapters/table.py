"""A table of findings, by link (`url`) or by path in this repository (`path`): CSV (comma, semicolon or tab), a JSON
list of rows, or JSON {"items": [...]}. One row is one item. This is how a new source is usually added: put its link
or its file in the registry and say which column is which.

Registry (only `url` or `path` is required; a column that is not named is looked for under its usual names):

    "columns":  {"candidate": "…", "id": "…", "title": "…", "text": "…", "summary": "…", "date": "…", "url": "…",
                 "author": "…", "scope": "…", "affected": "…"}
    "where":    {"column": "regex"}          keep only the rows that match ({prefix} is the family's `prefix`)
    "facts":    [["label", "column"], …]     shown with the item
    "labels":   {"column": {"value": "shown as"}}
    "url_template", "item_links": [["label", "https://…/{column}/…"]], "candidate_link": {"label", "url"}
    "enrich":   {"url": "https://…/{column}/README.md", "section": "Heading", "fact": "label", "after": "label"}
                one more page per row, of which a Markdown section becomes a fact
    "remark":   a sentence shown under every item
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
import re
from urllib.parse import quote

from .. import core
from . import fetch

USUAL = {
    "candidate": ["candidate", "candidate_name", "algorithm", "algo", "name", "算法", "候选算法"],
    "id": ["id", "identifier", "编号"],
    "title": ["title", "标题", "summary", "result"],
    "text": ["text", "description", "details", "body", "正文", "描述"],
    "summary": ["summary", "abstract", "result", "摘要", "结论"],
    "date": ["date", "reported", "published", "日期"],
    "url": ["url", "link", "href", "链接"],
    "author": ["author", "reporter", "credit", "报告者"],
    "scope": ["scope", "layer", "type", "category", "类型", "范围"],
    "affected": ["affected", "variants", "影响"],
}
SCOPE_WORDS = {"design": "design", "设计": "design", "implementation": "implementation", "实现": "implementation",
               "side-channel": "side-channel", "side channel": "side-channel", "侧信道": "side-channel",
               "documentation": "documentation", "document": "documentation", "文档": "documentation"}


def rows_of(text: str) -> list[dict]:
    text = text.lstrip("﻿")
    if text.lstrip()[:1] in "[{":
        value = json.loads(text)
        value = value.get("items") or value.get("findings") or value.get("rows") or [] if isinstance(value, dict) else value
        return [row for row in value if isinstance(row, dict)]
    head = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=head.count)
    return [{(name or "").strip(): (value or "").strip() for name, value in row.items() if name is not None}
            for row in csv.DictReader(io.StringIO(text), delimiter=delimiter)]


def fill(template: str, row: dict, extra: dict) -> str:
    return re.sub(r"\{(\w+)\}", lambda match: quote(str(row.get(match.group(1), extra.get(match.group(1), "")))), template)


def section(text: str, heading: str) -> str:
    match = re.search(rf"^#+ {re.escape(heading)}\s*\n(.*?)(?=^#+ |\Z)", text, re.S | re.M)
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else ""


def collect(source: dict, family: str, candidates: core.Candidates, log=print) -> dict:
    address, path = core.setting(source, family, "url"), core.setting(source, family, "path")
    if not address and not path:
        raise core.HarnessError(f"{source['id']}：registry.json 里要给它 url（链接）或 path（仓库里的文件）")
    extra = {"family": family, "prefix": (source.get("prefix") or {}).get(family, family)}
    text = fetch(address) if address else (core.ROOT / fill(path, {}, extra).replace("%2F", "/")).read_text(encoding="utf-8")
    rows = rows_of(text)
    for column, pattern in (source.get("where") or {}).items():
        wanted = re.compile(pattern.replace("{prefix}", re.escape(extra["prefix"])))
        rows = [row for row in rows if wanted.search(str(row.get(column, "")))]
    named = source.get("columns") or {}
    present = set().union(*[set(row) for row in rows]) if rows else set()

    def column(field: str) -> str | None:
        return named.get(field) or next((name for name in USUAL[field] if name in present), None)
    labels = source.get("labels") or {}

    def shown(name: str, row: dict) -> str:
        value = str(row.get(name, "") or "").strip()
        return (labels.get(name) or {}).get(value, value)

    def enriched(row: dict) -> str:
        wanted = source.get("enrich")
        if not wanted:
            return ""
        try:
            return section(fetch(fill(wanted["url"], row, extra), attempts=1), wanted["section"])
        except core.HarnessError:
            return ""
    with ThreadPoolExecutor(max_workers=4) as pool:
        more = list(pool.map(enriched, rows))
    items = []
    for row, added in zip(rows, more):
        value = {field: str(row.get(column(field), "") or "").strip() for field in USUAL if column(field)}
        if not value.get("candidate"):
            continue
        value["scope"] = SCOPE_WORDS.get(value.get("scope", "").lower(), source.get("default_scope") or "design")
        if not value.get("id"):  # a row without an id of its own is named by what it says
            said = "\n".join(value.get(field, "") for field in ("candidate", "title", "text"))
            value["id"] = source["id"] + "-" + hashlib.sha1(said.encode()).hexdigest()[:10]
        if source.get("url_template"):
            value["url"] = fill(source["url_template"], row, extra)
        facts = [[label, shown(name, row)] for label, name in source.get("facts") or [] if shown(name, row)]
        if added:
            after = next((index + 1 for index, fact in enumerate(facts) if fact[0] == source["enrich"].get("after")), len(facts))
            facts.insert(after, [source["enrich"]["fact"], added])
        value["facts"] = facts
        value["links"] = [[label, fill(template, row, extra)] for label, template in source.get("item_links") or []]
        if source.get("remark"):
            value["remark"] = source["remark"]
        name = candidates.resolve(value["candidate"])
        link = source.get("candidate_link")
        if name and link:
            candidates.by_name[name].setdefault("links", {})[source["id"]] = {
                "label": link["label"], "url": fill(link["url"], row, extra)}
        items.append({name_: item for name_, item in value.items() if item not in ("", [])})
    return {"items": items}
