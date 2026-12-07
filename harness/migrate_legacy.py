"""One-time: the page's data as CryptVerify's website used to export it (data/<family>.json of schema 1, the answer of
its /api/known-issues) -> the harness's files under sources/<family>/. Kept so that an old export can still be taken
in; day to day the sources are updated by `collect` and by replacing CryptVerify's results file.

    python3 -m harness.migrate_legacy OLD.json [--family hash]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import core
from .adapters.ngcc_dev import STATUS, item as ngcc_item

LAYER = {"Design": "设计", "Implementation": "实现", "Side-channel": "侧信道"}
PAPER_SCOPES = {"Design": "design", "Implementation": "implementation", "Side-channel": "side-channel"}


def facts(*pairs) -> list[list[str]]:
    return [[label, value] for label, value in pairs if value]


def paper_item(item: dict, candidate: str) -> dict:
    return {"id": item["id"], "candidate": candidate, "title": item.get("title") or item["result"], "url": item["pdf"],
            "scope": PAPER_SCOPES.get(item.get("layer"), "design"), "summary": item["result"],
            "facts": facts(["结论", item["result"]], ["适用范围与条件", item.get("scope")],
                           ["证据状态", STATUS.get(item.get("status"), item.get("status"))],
                           ["层面", LAYER.get(item.get("layer"), item.get("layer"))]),
            "links": facts(["result.pdf", item["pdf"]], ["结果目录", item["url"]]),
            "remark": "论文对每个候选算法只给出一条主要结论，以上为结果仓库的原文。"}


def message_item(item: dict, candidate: str) -> dict:
    value = {"id": item["id"], "candidate": item.get("thread") or candidate, "author": item.get("author") or "",
             "date": item.get("date") or "", "url": item["url"], "level": item.get("level") or 1,
             "parent": item.get("parent"), "text": item.get("text") or "",
             "attachments": [{"name": file["name"], "url": file["url"]} for file in item.get("attachments") or []]}
    if item.get("repeats", 1) > 1:
        value["repeats"] = item["repeats"]
    return value


def migrate(old: dict, family: str, log=print) -> None:
    folder = core.SOURCES / family
    kept: dict[str, dict[tuple, dict]] = {name: {} for name in ("forum", "ngcc", "ngcc-notes", "paper")}
    candidates, verified, book = [], [], {"family": family, "candidates": {}}

    def keep(source: str, item: dict) -> str:
        kept[source].setdefault((item["candidate"], item["id"]), item)
        return core.ref(source, item["id"])

    for row in old["candidates"]:
        name = row["name"]
        links = {"forum": {"label": "论坛讨论串", "url": row.get("forum_url")},
                 "ngcc": {"label": f"ngcc.dev {row.get('ngcc_page') or ''}".strip(), "url": row.get("ngcc_url")},
                 "ngcc-notes": {"label": "pseudocode.md", "url": row.get("notes_url")},
                 "paper": {"label": "论文结果", "url": (row.get("paper") or {}).get("url")}}
        candidates.append({"name": name, "title": row["niccs_title"], "published": row.get("published") or "",
                           "ids": {"ngcc": row["ngcc_page"]} if row.get("ngcc_page") else {},
                           "links": {source: link for source, link in links.items() if link["url"]}})
        ours, findings = {}, []
        for issue in row["issues"]:
            refs, notes = [], {}
            refs += [keep("forum", message_item(item, name)) for item in issue["messages"]]
            refs += [keep("ngcc", ngcc_item(item, name)) for item in issue["findings"]]
            for item in issue["notes"]:
                note = {"id": item["id"], "candidate": name, "kind": "note", "title": item["title"], "summary": item["summary"],
                        "scope": item.get("scope") or "documentation", "url": item.get("url") or row.get("notes_url") or "",
                        "remark": "摘自该算法 pseudocode.md 的“Implementation vs specification”一节，中文为整理后的转述。"}
                if issue.get("note_id") == item["id"] and issue.get("affected"):
                    note["affected"] = issue["affected"]
                refs.append(keep("ngcc-notes", note))
            refs += [keep("paper", paper_item(item, name)) for item in issue["papers"]]
            for item in issue["ours"]:
                ours.setdefault(item["id"], {name_: item[name_] for name_ in (
                    "id", "title", "type", "type_label", "variants", "found", "handling", "situation", "text") if name_ in item})
                refs.append(core.ref("cryptverify", item["id"]))
                if item.get("match_note"):
                    notes[refs[-1]] = item["match_note"]
            finding = {"id": issue["ref"], "title": issue["title"], "summary": issue.get("summary") or "", "scope": issue["scope"],
                       "affected": issue.get("affected") or "", "items": refs}
            if issue["response"] not in ("none", "unreported"):
                finding |= {"response": issue["response"], "response_note": issue.get("response_note") or ""}
            if notes:
                finding["match_notes"] = notes
            if issue.get("missed"):
                finding["missed"] = {"kind": issue["missed"]["kind"], "reason": issue["missed"].get("reason") or ""}
            findings.append(finding)
        other = [{"note": group.get("note") or "", "items": [keep("forum", message_item(item, name)) for item in group["messages"]]}
                 for group in row.get("other") or []]
        book["candidates"][name] = {"findings": findings} | ({"other": other} if other else {})
        state = row.get("ours")
        if state:
            verified.append({"name": name, "status": state.get("status"), "finished_at": state.get("finished_at"),
                             "records": state.get("records"), "findings": list(ours.values())})
    core.write_json(folder / "candidates.json", candidates)
    core.write_json(folder / "findings.json", book)
    core.write_json(folder / "cryptverify.json", {"source": "cryptverify", "family": family,
                                                   "updated_at": old.get("exported_at"), "candidates": verified})
    for source, found in kept.items():
        stamp = old.get("merged_at") if source == "ngcc-notes" else old.get("fetched_at")
        core.write_json(folder / f"{source}.json", {"source": source, "family": family, "updated_at": stamp,
                                                     "items": list(found.values())})
        log(f"  {source}：{len(found)} 条")
    log(f"  cryptverify：{len(verified)} 个算法，{sum(len(row['findings']) for row in verified)} 项发现")


def cryptverify_only(old: dict, family: str, log=print) -> None:
    """Only CryptVerify's results of an old export -> sources/<family>/cryptverify.json; the other sources and the
    ledger stay as they are, so what CryptVerify found anew shows as pending until it is compared (`worksheet`)."""
    verified = []
    for row in old["candidates"]:
        state = row.get("ours")
        if not state:
            continue
        ours = {}
        for issue in row["issues"]:
            for item in issue["ours"]:
                ours.setdefault(item["id"], {name: item[name] for name in (
                    "id", "title", "type", "type_label", "variants", "found", "handling", "situation", "text") if name in item})
        verified.append({"name": row["name"], "status": state.get("status"), "finished_at": state.get("finished_at"),
                         "records": state.get("records"), "findings": list(ours.values())})
    core.write_json(core.SOURCES / family / "cryptverify.json", {
        "source": "cryptverify", "family": family, "updated_at": old.get("exported_at") or core.stamp(), "candidates": verified})
    log(f"cryptverify：{len(verified)} 个算法，{sum(len(row['findings']) for row in verified)} 项发现")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file")
    parser.add_argument("--family", default="hash")
    options = parser.parse_args()
    old = core.read_json(Path(options.file))
    if old.get("schema") == 2:
        raise SystemExit("这是新格式的页面数据（schema 2），不是旧导出")
    migrate(old, options.family)


if __name__ == "__main__":
    main()
