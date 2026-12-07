"""The harness behind the page.  python3 -m harness COMMAND [--family hash]

    update [--with CMD]      collect, (match,) build: the one command of a routine update
    collect [SOURCE ...]     fetch the sources that have a link again
    status                   what each source has, what is new and not placed yet
    worksheet [NAME ...]     print what there is to judge (new items; peer findings without a reason)
    record FILE              keep the judgement of FILE (JSON, see harness/review.py)
    match --with CMD         give each worksheet to CMD (an agent, e.g. "claude -p") and record its answer
    ack [SOURCE ...]         the items that changed were read again: forget the mark
    build                    write data/<family>.json from the sources and the ledger
    check                    as build without writing; fails if anything is pending or dangling
    add-source ID --label L (--url LINK | --path FILE) [--adapter table]
                             put a new source in the registry
    import-cryptverify FILE  take CryptVerify's results from a page export of its website (the old data/<family>.json)
    serve [--port 8000]      the page on this machine

Day to day: CryptVerify replaces sources/<family>/cryptverify.json, then `update`.
A new source: `add-source` (or a file sources/<family>/<id>.json and an entry in sources/registry.json), then `update`.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
from pathlib import Path
import sys

from . import build, collect, core, review


def status(family: str) -> None:
    reg, candidates, items, book = review.state(family)
    pending = core.pending_items(items, book)
    print(f"{core.family_label(reg, family)}：{len(candidates.rows)} 个候选算法，CryptVerify 已验证 "
          f"{sum(1 for state in items.verified.values() if state.get('status') == 'done')} 个")
    for source in items.sources:
        own = [item for item in items.order if item["source"] == source["id"]]
        new = sum(1 for found in pending.values() for item in found if item["source"] == source["id"])
        meta = items.meta[source["id"]]
        print(f"  {source['id']:<12} {len(own):>4} 条  {len({item['candidate'] for item in own}):>2} 个算法  "
              f"更新于 {meta.get('updated_at') or '—'}  [{source.get('adapter') or 'file'}]"
              + (f"  待归并 {new}" if new else "") + (f"  内容有变 {len(meta['changed'])}（读过后 ack）" if meta.get("changed") else ""))
    for name, pages in collect.stale_notes(reg, family).items():
        print(f"  {name}：这些页面的原文有更新，需要重新整理（原文在 sources/{family}/raw/）：{'、'.join(pages)}")
    for name in items.unknown:
        print(f"  对不上候选算法：{name}")
    build.build(family, write=False)


def add_source(options) -> None:
    file = core.SOURCES / "registry.json"
    reg = core.read_json(file)
    if any(source["id"] == options.names[0] for source in reg["sources"]):
        raise core.HarnessError(f"已经有这个来源：{options.names[0]}")
    entry = {"id": options.names[0], "label": options.label or options.names[0]}
    if options.short:
        entry["short"] = options.short
    entry["description"] = options.description or ""
    if options.url or options.path:
        entry["adapter"] = options.adapter or "table"
        entry["url" if options.url else "path"] = options.url or options.path
        if options.url:
            entry["links"] = [{"label": "原始数据", "url": options.url}]
    else:
        entry["adapter"] = "file"
    reg["sources"].append(entry)
    core.write_json(file, reg)
    where = f"sources/{options.family}/{entry['id']}.json"
    print(f"已加入 sources/registry.json：{entry['id']}（{entry['adapter']}）。"
          + ("接着运行 update。" if entry["adapter"] != "file" else f"把它的条目写在 {where}（{{\"items\": [{{\"id\", \"candidate\", \"title\", \"text\", \"url\", \"date\", \"scope\"}}]}}），再运行 update。"))


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m harness", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["update", "collect", "status", "worksheet", "record", "match", "ack", "build",
                                            "check", "add-source", "import-cryptverify", "serve"])
    parser.add_argument("names", nargs="*")
    parser.add_argument("--family", default="hash")
    parser.add_argument("--with", dest="agent", help="match/update: the command that judges a worksheet")
    parser.add_argument("--label"), parser.add_argument("--short"), parser.add_argument("--description")
    parser.add_argument("--url"), parser.add_argument("--path"), parser.add_argument("--adapter")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    try:
        if options.command == "add-source":
            if len(options.names) != 1:
                parser.error("add-source 要一个来源 id")
            add_source(options)
        elif options.command == "serve":
            handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(core.ROOT))
            print(f"http://127.0.0.1:{options.port}/")
            http.server.ThreadingHTTPServer(("127.0.0.1", options.port), handler).serve_forever()
        elif options.command == "status":
            status(options.family)
        elif options.command == "worksheet":
            sheets = review.worksheet(options.family, options.names)
            print("\n\n".join(sheets.values()) or "没有待归并的条目。")
        elif options.command == "record":
            if len(options.names) != 1:
                parser.error("record 要一个 JSON 文件")
            review.record(options.family, core.read_json(Path(options.names[0])))
            build.build_all()
        elif options.command == "import-cryptverify":
            if len(options.names) != 1:
                parser.error("import-cryptverify 要一个文件")
            from . import migrate_legacy
            old = core.read_json(Path(options.names[0]))
            if old.get("schema") == 2 or "candidates" not in old:
                raise core.HarnessError("这不是 CryptVerify 网站导出的页面数据（旧格式的 data/<family>.json）")
            migrate_legacy.cryptverify_only(old, options.family)
            build.build_all()
        elif options.command == "ack":
            collect.acknowledge(options.family, options.names)
        elif options.command == "check":
            value = build.build(options.family, write=False)
            stats = value["stats"]
            return 1 if value["warnings"] or stats["pending"] or stats["missed_pending"] else 0
        else:
            failed = []
            if options.command in ("update", "collect"):
                failed = collect.collect(options.family, options.names)
            if options.command == "match" and not options.agent:
                parser.error("match 要 --with CMD")
            if options.agent and options.command in ("update", "match"):
                review.match(options.family, options.agent, options.names if options.command == "match" else None)
            if options.command in ("update", "match", "build"):
                build.build_all()
            if failed:
                print(f"没有抓到的来源（沿用上次的数据）：{'、'.join(failed)}")
                return 2
    except core.HarnessError as error:
        print(f"错误：{error}", file=sys.stderr)
        return 1
    except (BrokenPipeError, KeyboardInterrupt):
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
