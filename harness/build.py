"""`build`: the ledger and the sources' items -> data/<family>.json, what the page reads.

Every finding gets its class, which is what the page is about:

    first   CryptVerify 首次发现: CryptVerify reports it and no peer does, or every peer's report is dated later
    also    CryptVerify 同样发现: CryptVerify reports it, and a peer reported it first (or at an unknown date)
    peer    同行发现: only peers report it; when it is of the kind CryptVerify's verification looks for
            (implementation, documentation), the ledger says why CryptVerify did not report it

An item the ledger does not place yet is not lost: it is a finding of its own, marked pending (or, for a source of
discussion such as the forum, listed with the candidate's other messages), until `record` places it.
"""
from __future__ import annotations

from . import core
from .core import CRYPTVERIFY

ITEM_FIELDS = ("id", "source", "kind", "title", "date", "url", "author", "summary", "text", "facts", "links", "level",
               "parent", "repeats", "attachments", "type_label", "remark")


def classify(cv: list[dict], peers: list[dict]) -> str:
    if not cv:
        return "peer"
    if not peers:
        return "first"
    ours = min((item.get("date") or "" for item in cv), default="")
    theirs = [item.get("date") or "" for item in peers]
    return "first" if ours and all(theirs) and ours < min(theirs) else "also"


def public(item: dict, candidate: str, note: str = "") -> dict:
    value = {name: item[name] for name in ITEM_FIELDS if item.get(name) not in (None, "", [], {})}
    if item["candidate"] != candidate:
        value["elsewhere"] = item["candidate"]  # a forum message posted in another candidate's thread
    if note:
        value["match_note"] = note
    return value


def from_item(item: dict, source: dict) -> dict:
    """An item nobody placed yet, as a finding of its own."""
    title = item.get("title") or next((line.strip() for line in (item.get("text") or "").splitlines() if line.strip()), item["id"])
    return {"id": str(item["id"]), "title": title[:120], "summary": item.get("summary") or "",
            "scope": item.get("scope") or source.get("default_scope") or "design", "affected": item.get("affected") or "",
            "response": "none", "response_note": "", "items": [item["ref"]], "pending": True}


def build(family: str, *, write: bool = True, log=print) -> dict:
    reg = core.registry()
    candidates = core.Candidates(family)
    items = core.Items(reg, family, candidates)
    book = core.ledger(family)
    sources = {source["id"]: source for source in items.sources}
    cv_source = next(source["id"] for source in reg["sources"] if source.get("role") == CRYPTVERIFY)
    groups = list(dict.fromkeys(core.group(source) for source in items.sources))
    pending = core.pending_items(items, book)
    warnings = [f"来源里的候选算法对不上 candidates.json，这条没有列入：{name}" for name in items.unknown]
    rows = []
    for row in candidates.rows:
        name = row["name"]
        entry = book["candidates"].get(name) or {}
        listed = [dict(finding) for finding in entry.get("findings") or []]
        other = [dict(group) for group in entry.get("other") or []]
        loose = []
        for item in pending.get(name) or []:
            if sources[item["source"]].get("pending_as") == "other":
                loose.append(item["ref"])
            else:
                listed.append(from_item(item, sources[item["source"]]))
        if loose:
            other.append({"note": "新留言，尚未整理", "items": loose, "pending": True})
        findings = []
        for finding in listed:
            found = [(items.get(ref, name), ref) for ref in finding.get("items") or []]
            warnings += [f"{name} / {finding['id']}：台账引用的 {ref} 已不在来源里" for item, ref in found if not item]
            found = [item for item, _ in found if item]
            if not found:
                continue
            cv = [item for item in found if item["source"] == cv_source]
            peers = [item for item in found if item["source"] != cv_source]
            kind = classify(cv, peers)
            notes = finding.get("match_notes") or {}
            value = {
                "id": finding["id"], "class": kind, "title": finding.get("title") or "", "summary": finding.get("summary") or "",
                "scope": finding.get("scope") or "design", "affected": finding.get("affected") or "",
                "found_by": [group for group in groups if any(core.group(sources[item["source"]]) == group for item in found)],
                "first_date": min((item["date"] for item in peers if item.get("date")), default=""),
                "cv_date": min((item["date"] for item in cv if item.get("date")), default=""),
                "response": finding.get("response") or "none" if peers else "unreported",
                "response_note": finding.get("response_note") or "" if peers else "",
                "items": [public(item, name, notes.get(item["ref"], "")) for item in found]}
            if finding.get("pending"):
                value["pending"] = True
            if kind == "peer" and value["scope"] in core.IN_SCOPE:
                reason = finding.get("missed") or {"kind": "pending", "reason": ""}
                value["missed"] = {"kind": reason["kind"], "reason": reason.get("reason") or ""}
            findings.append(value)
        order = {"first": 0, "also": 1, "peer": 2}
        findings.sort(key=lambda value: (order[value["class"]], value["first_date"] or value["cv_date"] or "9999"))
        groups_other = []
        for group in other:
            found = [item for item in (items.get(ref, name) for ref in group.get("items") or []) if item]
            if found:
                groups_other.append({"note": group.get("note") or "", "items": [public(item, name) for item in found]}
                                    | ({"pending": True} if group.get("pending") else {}))
        links = [dict(link) for source in items.sources for link in [(row.get("links") or {}).get(source["id"])] if link]
        rows.append({"name": name, "title": row.get("title") or name, "published": row.get("published") or "",
                     "links": links, "cryptverify": items.verified.get(name), "findings": findings, "other": groups_other})
    every = [finding for row in rows for finding in row["findings"]]
    described = []
    for source in items.sources:
        meta = items.meta[source["id"]]
        own = [item for item in items.order if item["source"] == source["id"]]
        described.append({
            "id": source["id"], "label": source.get("label") or source["id"], "short": source.get("short") or source.get("label") or source["id"],
            "role": source.get("role") or "peer", "part_of": source.get("part_of"), "description": source.get("description") or "",
            "links": core.setting(source, family, "links", []), "updated_at": meta.get("updated_at") or meta.get("fetched_at"),
            "items": len(own), "candidates": len({item["candidate"] for item in own})})
    value = {
        "schema": 2, "family": family, "label": core.family_label(reg, family),
        "families": [{"id": item["id"], "label": item["label"], "available": bool(core.Candidates(item["id"]).rows)}
                     for item in core.families(reg)],
        "built_at": core.stamp(), "sources": described, "scopes": core.SCOPES, "in_scope": list(core.IN_SCOPE),
        "responses": core.RESPONSES, "missed": {kind: {"label": label, "hint": hint, "group": group} for kind, (label, hint, group) in core.MISSED.items()},
        "missed_groups": {name: {"label": label, "hint": hint} for name, (label, hint) in core.MISSED_GROUPS.items()},
        "candidates": rows}
    count = lambda kind: sum(finding["class"] == kind for finding in every)  # noqa: E731
    stats = {"candidates": len(rows), "verified": sum(1 for row in rows if (row["cryptverify"] or {}).get("status") == "done"),
             "findings": len(every), "first": count("first"), "also": count("also"), "peer": count("peer"),
             "pending": sum(1 for finding in every if finding.get("pending")),
             "missed_pending": sum(1 for finding in every if (finding.get("missed") or {}).get("kind") == "pending"),
             "escaped": sum(1 for finding in every if (finding.get("missed") or {}).get("kind") == "escaped")}
    value["stats"] = stats
    if write:
        core.write_json(core.DATA / f"{family}.json", value, compact=True)
    log(f"{family}：{stats['candidates']} 个算法（CryptVerify 已验证 {stats['verified']} 个），{stats['findings']} 项发现："
        f"CryptVerify 首次发现 {stats['first']}，CryptVerify 同样发现 {stats['also']}，仅同行发现 {stats['peer']}；证明覆盖范围内的漏判 {stats['escaped']}")
    if stats["pending"] or stats["missed_pending"]:
        log(f"  待整理：{stats['pending']} 项发现尚未归并（worksheet / record），{stats['missed_pending']} 项尚未写 CryptVerify 未报告的原因")
    for warning in warnings:
        log(f"  注意：{warning}")
    value["warnings"] = warnings
    return value


def build_all(log=print) -> None:
    """Every family of the registry: one with candidates is built, the others get an empty page of their own."""
    reg = core.registry()
    for item in core.families(reg):
        if core.Candidates(item["id"]).rows:
            build(item["id"], log=log)
        else:
            core.write_json(core.DATA / f"{item['id']}.json", {
                "schema": 2, "family": item["id"], "label": item["label"], "built_at": core.stamp(),
                "families": [{"id": other["id"], "label": other["label"], "available": bool(core.Candidates(other["id"]).rows)}
                             for other in core.families(reg)],
                "sources": [], "scopes": core.SCOPES, "in_scope": list(core.IN_SCOPE), "responses": core.RESPONSES,
                "missed": {}, "missed_groups": {}, "candidates": []}, compact=True)
            log(f"{item['id']}：尚未整理，写了空页面")
