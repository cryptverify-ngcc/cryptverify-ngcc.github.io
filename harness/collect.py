"""`collect`: fetch every source that has a link again and rewrite its items file. A source that cannot be read keeps
its previous file. What is new since the last review is not judged here: `build` shows it as pending, `worksheet`
prints it to be judged and `record` keeps the judgement.
"""
from __future__ import annotations

import json

from . import core
from .adapters import adapter

# What an item says; a change of it since the last collect is reported (and kept as `changed` until `ack`).
SAID = ("title", "text", "summary", "facts", "status", "date")


def said(item: dict) -> str:
    return json.dumps([item.get(name) for name in SAID], ensure_ascii=False, sort_keys=True)


def collect(family: str, names: list[str] | None = None, log=print) -> list[str]:
    """Returns the sources that failed."""
    reg = core.registry()
    candidates = core.Candidates(family)
    failed = []
    known = {source["id"] for source in core.sources_of(reg, family)}
    for name in names or []:
        if name not in known:
            raise core.HarnessError(f"没有这个来源：{name}（有：{'、'.join(sorted(known))}）")
    for source in core.sources_of(reg, family):
        if names and source["id"] not in names:
            continue
        run = adapter(source.get("adapter") or "file")
        file = core.source_file(source, family)
        if run is None:  # a file somebody (or CryptVerify) writes: nothing to fetch
            if not names:
                continue
            log(f"{source['id']}：{core.relative(file)} 由人或 CryptVerify 直接更新，不需要抓取")
            continue
        log(f"{source['id']}：抓取中…")
        try:
            value = run(source, family, candidates, log)
        except (core.HarnessError, OSError, ValueError, KeyError) as error:
            log(f"  失败，沿用上次的数据：{error}")
            failed.append(source["id"])
            continue
        for item in value["items"]:  # under the candidate's name, however the source names it
            item["candidate"] = candidates.resolve(item.get("candidate") or "") or item.get("candidate") or ""
        previous = core.read_json(file, default={})
        old = {(item.get("candidate"), item["id"]): item for item in previous.get("items") or []}
        new = {(item.get("candidate"), item["id"]): item for item in value["items"]}
        added = [name for name in new if name not in old]
        removed = [name for name in old if name not in new]
        changed = [name for name in new if name in old and said(new[name]) != said(old[name])]
        if old and not new:
            log("  抓到 0 条而上次有数据，多半是页面格式变了；沿用上次的数据")
            failed.append(source["id"])
            continue
        kept = sorted(set(previous.get("changed") or []) | {name[1] for name in changed})
        core.write_json(file, {"source": source["id"], "family": family, "updated_at": core.stamp(),
                               **{name: item for name, item in value.items() if name != "items"},
                               **({"changed": kept} if kept else {}), "items": value["items"]})
        log(f"  {len(new)} 条：新增 {len(added)}，内容有变 {len(changed)}，消失 {len(removed)}"
            + (f"；新增：{'、'.join(name[1] for name in added[:8])}{'…' if len(added) > 8 else ''}" if added else "")
            + (f"；消失：{'、'.join(name[1] for name in removed[:8])}{'…' if len(removed) > 8 else ''}" if removed else ""))
    candidates.save()
    return failed


def acknowledge(family: str, names: list[str] | None = None, log=print) -> None:
    """Forget which items changed (they were read again and the ledger still holds)."""
    reg = core.registry()
    for source in core.sources_of(reg, family):
        file = core.source_file(source, family)
        if (names and source["id"] not in names) or not file.is_file():
            continue
        value = core.read_json(file)
        if value.pop("changed", None):
            core.write_json(file, value)
            log(f"{source['id']}：已确认")
        if source.get("adapter") == "ngcc-dev":  # the notes written up from each pseudocode.md are up to date
            for other in core.sources_of(reg, family):
                if other.get("part_of") == source["id"] and core.source_file(other, family).is_file():
                    notes = core.read_json(core.source_file(other, family))
                    notes["digests"] = value.get("notes") or {}
                    core.write_json(core.source_file(other, family), notes)


def stale_notes(reg: dict, family: str) -> dict[str, list[str]]:
    """Per source that is written up by hand from pages another source fetches (ngcc-notes from each pseudocode.md):
    the pages that changed since they were written up."""
    found = {}
    for source in core.sources_of(reg, family):
        whole = next((other for other in core.sources_of(reg, family) if other["id"] == source.get("part_of")), None)
        if not whole:
            continue
        fetched = core.read_json(core.source_file(whole, family), default={}).get("notes") or {}
        written = core.read_json(core.source_file(source, family), default={}).get("digests")
        if fetched and written is not None:
            pages = sorted(name for name, digest in fetched.items() if written.get(name) != digest)
            if pages:
                found[source["id"]] = pages
    return found
