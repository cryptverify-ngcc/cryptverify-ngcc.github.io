"""HTML -> plain text with light Markdown, for a forum message or a report's prose."""
from __future__ import annotations

from html.parser import HTMLParser
import re


class _Text(HTMLParser):
    """Paragraphs, line breaks, headings, list items, `code`, quoted text (> ) and links whose text the archive
    shortened (the address instead)."""
    BLOCK = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "table", "ul", "ol", "pre", "section", "dd", "dt"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.links: list[str] = []
        self.href: list[str | None] = []
        self.anchor: list[int] = []
        self.pre = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style"} or "quoted-switch" in (attrs.get("class") or ""):
            self.skip += 1
            self.out.append("")
            return
        if tag == "blockquote":
            self.out.append("\n\x01")
        elif tag in {"h1", "h2", "h3", "h4"}:
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in {"td", "th"}:
            self.out.append(" | ")
        elif tag == "br":
            self.out.append("\n")
        elif tag == "pre":
            self.pre += 1
            self.out.append("\n\n```\n")
        elif tag == "code" and not self.pre:
            self.out.append("`")
        elif tag == "a":
            self.href.append(attrs.get("href"))
            self.anchor.append(len(self.out))
        if tag in self.BLOCK and tag not in {"h1", "h2", "h3", "h4", "li", "pre"}:
            self.out.append("\n\n" if tag == "p" else "\n")

    def handle_endtag(self, tag):
        if self.skip and tag in {"script", "style", "div"}:
            self.skip -= 1
            return
        if tag == "blockquote":
            self.out.append("\x02\n")
        elif tag == "pre":
            self.pre -= 1
            self.out.append("\n```\n\n")
        elif tag == "code" and not self.pre:
            self.out.append("`")
        elif tag == "a" and self.href:
            href, start = self.href.pop(), self.anchor.pop()
            text = "".join(self.out[start:]).strip()
            if href and not href.startswith(("#", "mailto:")):
                self.links.append(href)
                if text.endswith("...") and href.startswith("http"):
                    self.out[start:] = [href]
        elif tag in self.BLOCK:
            self.out.append("\n\n" if tag == "p" else "\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def text_of(fragment: str) -> tuple[str, list[str]]:
    """The fragment's text and the links in it."""
    parser = _Text()
    parser.feed(fragment)
    parser.close()
    raw = "".join(parser.out)

    def quote(match: re.Match) -> str:  # quoted text (blockquote) becomes "> " lines
        body = match.group(1).strip("\n")
        return "\n" + "\n".join("> " + line if line.strip() else ">" for line in body.split("\n")) + "\n"
    while "\x01" in raw:
        replaced = re.sub(r"\x01([^\x01\x02]*)\x02", quote, raw)
        if replaced == raw:
            raw = raw.replace("\x01", "").replace("\x02", "")
        raw = replaced
    raw = re.sub(r"[ \t ]+\n", "\n", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip(), parser.links
