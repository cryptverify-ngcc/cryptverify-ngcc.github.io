"""The NGCC public-comment forum (niccs.org.cn). The Round 1 list page of a family names every candidate and links its
forum thread ("view comment", a HyperKitty archive); the `?noscript` view of a thread has every message with its
reply level. The list page is also where the family's candidates come from: one it names and candidates.json does not
have is added.

Registry: {"adapter": "niccs-forum", "per_family": {"hash": {"list": "<the list page>"}}}
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import html
import json
import re
from urllib.parse import urljoin

from .. import core
from . import fetch
from .htmltext import text_of

FORUM_HOST = "https://list.niccs.org.cn"
# The first message of every thread is the program's invitation to comment, not a comment.
OPENING = re.compile(r"welcome to make public comments", re.I)
MONTHS = {name: number for number, name in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
EMAIL = re.compile(r'<div class="email( email-first)?">')


def _date(sender_time: str) -> str:
    """"Sept. 29, 2026, 5:50 a.m." -> "2026-09-29" (the sender's own date)."""
    match = re.search(r"([A-Za-z]+)\.?\s+(\d{1,2}),\s+(\d{4})", sender_time or "")
    if not match or match.group(1)[:3].lower() not in MONTHS:
        return ""
    return f"{match.group(3)}-{MONTHS[match.group(1)[:3].lower()]:02d}-{int(match.group(2)):02d}"


def listed(page: str) -> list[dict]:
    """The Round 1 list page -> each candidate's title, publication date and forum thread."""
    match = re.search(r"var articleList = (\[.*?\]);\s*\n", page, re.S)
    if not match:
        raise core.HarnessError("niccs 候选算法列表页的格式变了：找不到 articleList")
    return [{"title": html.unescape(article.get("title") or "").strip(), "published": article.get("pubDate") or "",
             "thread": (article.get("metadata") or {}).get("viewcommen") or ""} for article in json.loads(match.group(1))]


def _forum_of(url: str) -> str:
    match = re.search(r"/archives/list/([^/]+)/", url)
    return match.group(1) if match else ""


def thread(page: str, url: str) -> list[dict]:
    """A thread's ?noscript page -> its messages, each with id, author, date, reply level, parent, text and
    attachments."""
    starts = [match.start() for match in EMAIL.finditer(page)]
    messages, stack = [], []
    for number, start in enumerate(starts):
        chunk = page[start:starts[number + 1] if number + 1 < len(starts) else len(page)]
        identifier = re.search(r'<div id="([A-Z0-9]{20,})" class="email-header">', chunk)
        if not identifier:
            continue
        wrapper = re.findall(r'<div class="(?:odd|even)\s*(?:reply-level-(\d+))?\s*">', page[max(0, start - 400):start])
        level = 0 if number == 0 else 1 + int(wrapper[-1] or 0) if wrapper else 1
        author = re.search(r'title="See the profile for ([^"]*)"', chunk) or re.search(r'<h2 class="name">(.*?)</h2>', chunk, re.S)
        sender = re.search(r'title="Sender\'s time: ([^"]+)"', chunk)
        body = re.search(r'<div class="email-body[^"]*">(.*?)</div>\s*<div class="email-info">', chunk, re.S)
        text = text_of(body.group(1))[0] if body else ""
        attachments = [{"name": html.unescape(name).strip(), "url": urljoin(FORUM_HOST, href)}
                       for href, _, name in re.findall(
                           r'<a href="(/archives/list/[^"]+/attachment/[^"]+)"\s*title="([^"]*)"\s*>([^<]+)', chunk)]
        while stack and stack[-1][0] >= level:
            stack.pop()
        parent = stack[-1][1] if stack else None
        stack.append((level, identifier.group(1)))
        messages.append({"id": identifier.group(1),
                         "author": re.sub(r"<[^>]+>", "", html.unescape(author.group(1))).strip() if author else "",
                         "date": _date(html.unescape(sender.group(1)) if sender else ""), "level": level, "parent": parent,
                         "url": urljoin(FORUM_HOST, f"/archives/list/{_forum_of(url)}/message/{identifier.group(1)}/"),
                         "text": text, "attachments": attachments})
    return messages


def distinct(messages: list[dict]) -> list[dict]:
    """Without a sender's repeated post (the same author and text again); the first one counts its repeats."""
    kept, seen = [], {}
    for message in messages:
        identity = (message["author"], re.sub(r"\s+", " ", message["text"]).strip())
        if identity in seen:
            seen[identity]["repeats"] = seen[identity].get("repeats", 1) + 1
            continue
        seen[identity] = message
        kept.append(message)
    return kept


def collect(source: dict, family: str, candidates: core.Candidates, log=print) -> dict:
    address = core.setting(source, family, "list")
    if not address:
        raise core.HarnessError(f"{source['id']}：registry.json 里没有 {family} 的候选算法列表页（per_family.{family}.list）")
    found = listed(fetch(address))
    for entry in found:
        name = candidates.resolve(entry["title"])
        if not name:  # a candidate the family did not have: the list page is where candidates come from
            name = core.short_name(entry["title"])
            candidates.rows.append({"name": name, "title": entry["title"], "published": entry["published"], "ids": {}, "links": {}})
            candidates.index()
            log(f"  新候选算法：{name}（{entry['title']}）")
        entry["name"] = name
        if entry["thread"]:
            candidates.by_name[name].setdefault("links", {})[source["id"]] = {"label": "论坛讨论串", "url": entry["thread"]}
    with ThreadPoolExecutor(max_workers=4) as pool:
        threads = list(pool.map(lambda entry: thread(fetch(entry["thread"] + "?noscript"), entry["thread"])
                                if entry["thread"] else [], found))
    items = []
    for entry, messages in zip(found, threads):
        kept = [message for message in messages
                if not (message["level"] == 0 and OPENING.search(message["text"]) and len(message["text"]) < 300)]
        items += [{"id": message["id"], "candidate": entry["name"], **{name: value for name, value in message.items() if name != "id"}}
                  for message in distinct(kept)]
    return {"items": items}
