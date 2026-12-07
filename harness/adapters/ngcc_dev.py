"""ngcc.dev's tracker. Its inventory is the ngcc-harness repository: security/vulnerabilities.csv lists every published
finding by its stable id with its status, how it is verified and its title; data/<prefix>.csv names the candidates.
The prose is on ngcc.dev's report pages, one per candidate (hash-NN): each finding's scope, text and the rest.

Each candidate's folder also has pseudocode.md, whose "Implementation vs specification" section records what their
review found between the document and the code. That section is prose; it is saved under raw/ and written up by hand
into the items file of the source that is `part_of` this one (ngcc-notes). `status` says which sections changed since.

Registry: {"adapter": "ngcc-dev", "prefix": {"hash": "hash"}}
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import html
import io
import re

from .. import core
from . import fetch
from .htmltext import text_of

NGCC = "https://ngcc.dev/reports/"
HARNESS = "https://github.com/ngcc-dev/ngcc-harness"
HARNESS_RAW = "https://raw.githubusercontent.com/ngcc-dev/ngcc-harness/main/"
INVENTORY = "security/vulnerabilities.csv"
NOTES = "pseudocode.md"
NOTES_SECTION = "## Implementation vs specification"
STATUS = {"Confirmed": "已确认", "Probable": "很可能", "Lead": "线索", "Proof gap": "证明缺口", "Withdrawn": "已撤回"}
VERIFICATION = {"runtime": "可运行的复现程序", "static": "静态检查", "runtime+static": "复现程序与静态检查",
                "review": "人工审阅（没有自动化验证）"}
EMAIL_ADDRESS = re.compile(r"\s*\S+@\S+\.\w+")


def pairs(*rows) -> list[list[str]]:
    return [[label, value] for label, value in rows if value]


def item(found: dict, candidate: str) -> dict:
    """An entry of the tracker as an item. The severity the tracker gives is left out: the page gives none."""
    return {"id": found["id"], "candidate": candidate, "kind": "finding", "title": found["title"], "date": found.get("date") or "",
            "url": found["url"], "scope": found.get("scope") or "", "status": found.get("status") or "",
            "affected": found.get("affected") or "", "text": found.get("text") or "",
            "facts": pairs(["范围", found.get("scope")], ["状态", STATUS.get(found.get("status"), found.get("status"))],
                           ["验证方式", VERIFICATION.get(found.get("verification"), found.get("verification"))],
                           ["影响", found.get("affected")], ["发现难度", found.get("discovery")],
                           ["利用条件", found.get("exploitation")], ["报告者", found.get("credit")]),
            "links": pairs(["复现代码（ngcc-harness）", found.get("harness")]),
            "remark": "这条只在 ngcc.dev 报告页上，ngcc-harness 的清单里没有。" if found.get("inventory") is False
            else "ngcc-harness 的清单里有这条，ngcc.dev 报告页上还没有正文。" if not found.get("text") else "",
            "cites": found.get("forum") or []}


def _meta(fragment: str) -> dict:
    rows = {}
    for name, value in re.findall(r"<tr><th>([^<]+)</th><td>(.*?)</td></tr>", fragment, re.S):
        rows[name.strip().lower()] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(value))).strip()
    return rows


def report_page(page: str, name: str) -> dict:
    """A report page -> its candidate's name and its findings (text without the reproduction steps)."""
    meta = _meta(page.split('<h2 class="issue-heading"', 1)[0])
    headings = list(re.finditer(r'<h2 class="issue-heading[^"]*" id="([^"]+)">(.*?)</h2>', page, re.S))
    findings = []
    for number, heading in enumerate(headings):
        end = headings[number + 1].start() if number + 1 < len(headings) else page.find("</main>", heading.end())
        section = page[heading.end():end if end > 0 else len(page)]
        title = re.sub(r"<[^>]+>", "", html.unescape(heading.group(2))).strip()
        identifier, _, title = title.partition(": ")
        table = re.search(r'<table class="meta issue-meta">(.*?)</table>', section, re.S)
        fields = _meta(table.group(1)) if table else {}
        body = re.split(r'<h3 id="reproducing', section[table.end():] if table else section, maxsplit=1)[0]
        text, links = text_of(body)
        findings.append({
            "id": identifier.strip(), "title": title.strip(), "url": f"{NGCC}{name}.html#{heading.group(1)}",
            "scope": fields.get("scope", ""), "status": fields.get("status", ""), "affected": fields.get("affected", ""),
            "discovery": fields.get("discovery", ""), "exploitation": fields.get("exploitation", ""),
            "credit": EMAIL_ADDRESS.sub("", fields.get("credit", "")).replace(" ,", ",").strip(" ,"),
            "date": fields.get("date", ""), "text": text,
            "forum": sorted(set(re.findall(r"list\.niccs\.org\.cn/archives/list/[^/]+/message/([A-Z0-9]{20,})", " ".join(links))))})
    return {"candidate": meta.get("candidate") or "", "findings": findings}


def inventory(text: str, prefix: str) -> dict[str, list[dict]]:
    """vulnerabilities.csv ("ID;Status;Verification;Title") -> the findings of a family by candidate page."""
    found: dict[str, list[dict]] = {}
    for row in csv.DictReader(io.StringIO(text.lstrip("﻿")), delimiter=";"):
        identifier = (row.get("ID") or "").strip()
        match = re.fullmatch(rf"({re.escape(prefix)}-\d+)-\d+", identifier)
        if match:
            found.setdefault(match.group(1), []).append(
                {"id": identifier, "status": (row.get("Status") or "").strip(),
                 "verification": (row.get("Verification") or "").strip(), "title": (row.get("Title") or "").strip()})
    return found


def harness_names(text: str, prefix: str) -> dict[str, str]:
    """data/<prefix>.csv ("No;Algorithm;Submitters") -> each page's candidate name."""
    return {f"{prefix}-{int(row['No']):02d}": (row.get("Algorithm") or "").strip()
            for row in csv.DictReader(io.StringIO(text.lstrip("﻿")), delimiter=";") if (row.get("No") or "").strip().isdigit()}


def with_inventory(written: list[dict], name: str, listed: list[dict]) -> list[dict]:
    """A candidate's findings as the inventory lists them (its ids, order, status, title and how each is verified);
    scope, text and the rest come from the report page where it has the finding. A finding only the report page has
    comes after them."""
    page = {found["id"]: found for found in written}
    folder = f"{HARNESS}/tree/main/{name}"
    findings = []
    for entry in listed:
        base = page.pop(entry["id"], None) or {"id": entry["id"], "url": folder, "text": "", "forum": []}
        findings.append({**base, "title": entry["title"] or base.get("title", ""), "status": entry["status"] or base.get("status", ""),
                         "verification": entry["verification"], "harness": folder, "inventory": True})
    return findings + [{**found, "inventory": False} for found in page.values()]


def notes_section(text: str) -> str:
    start = text.find(NOTES_SECTION)
    return text[start:].strip() if start >= 0 else ""


def collect(source: dict, family: str, candidates: core.Candidates, log=print) -> dict:
    prefix = (source.get("prefix") or {}).get(family)
    if not prefix:
        raise core.HarnessError(f"{source['id']}：registry.json 里没有 {family} 的页面前缀（prefix.{family}）")
    listed = inventory(fetch(HARNESS_RAW + INVENTORY), prefix)
    named = harness_names(fetch(f"{HARNESS_RAW}data/{prefix}.csv"), prefix)
    written = sorted(set(re.findall(rf'href="\.\./reports/({re.escape(prefix)}-\d+)\.html"', fetch(NGCC + "index.html"))))
    pages = sorted(set(written) | set(listed) | set(named))

    def page(name: str) -> dict:
        report = report_page(fetch(f"{NGCC}{name}.html"), name) if name in written else {"candidate": "", "findings": []}
        try:
            notes = notes_section(fetch(f"{HARNESS_RAW}{name}/{NOTES}", attempts=1))
        except core.HarnessError:  # a candidate without the file
            notes = ""
        return report | {"page": name, "notes": notes}
    with ThreadPoolExecutor(max_workers=4) as pool:
        fetched = list(pool.map(page, pages))
    items, digests, unmatched = [], {}, []
    raw = core.SOURCES / family / "raw" / "pseudocode"
    for entry in fetched:
        name = entry["page"]
        candidate = candidates.resolve(name) or candidates.resolve(named.get(name, "")) or candidates.resolve(entry["candidate"])
        if not candidate:
            unmatched.append(f"{name}（{named.get(name) or entry['candidate']}）")
            continue
        row = candidates.by_name[candidate]
        row.setdefault("ids", {})[source["id"]] = name
        links = row.setdefault("links", {})
        links[source["id"]] = {"label": f"ngcc.dev {name}", "url": f"{NGCC}{name}.html" if name in written else f"{HARNESS}/tree/main/{name}"}
        items += [item(found, candidate) for found in with_inventory(entry["findings"], name, listed.get(name) or [])]
        if entry["notes"]:
            links.setdefault("ngcc-notes", {"label": NOTES, "url": f"{HARNESS}/blob/main/{name}/{NOTES}"})
            digests[name] = hashlib.sha256(entry["notes"].encode()).hexdigest()
            raw.mkdir(parents=True, exist_ok=True)
            (raw / f"{name}.md").write_text(f"<!-- {candidate} · {HARNESS}/blob/main/{name}/{NOTES} -->\n{entry['notes']}\n", encoding="utf-8")
    candidates.index()
    if unmatched:
        log(f"  对不上候选算法的页面：{'、'.join(unmatched)}（在 candidates.json 里给它加 aliases 或 ids.{source['id']}）")
    return {"items": items, "notes": digests}
