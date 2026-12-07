"""How a source's items are fetched. An adapter is a function (source, family, candidates, log) -> {"items": [...],
other facts kept with the file}; it may add candidates or their links to `candidates`.

    file          nothing to fetch: the items file itself is the source (CryptVerify's results file, hand-written notes)
    table         a CSV or JSON table, by link or by path, with the columns named in the registry (a paper's results)
    niccs-forum   the NGCC public-comment forum: the candidate list page and each candidate's thread
    ngcc-dev      ngcc.dev's tracker: ngcc-harness's inventory, the report pages and each pseudocode.md
"""
from __future__ import annotations

import time
from urllib.error import URLError
from urllib.parse import urlsplit
import urllib.request

from ..core import HarnessError

USER_AGENT = "Mozilla/5.0 (compatible; findings collector)"


def fetch(url: str, timeout: int = 60, attempts: int = 3) -> str:
    """The page's text. Some sites refuse a configured proxy and some are only reachable through it, so both routes
    are tried: niccs.org.cn directly first, the others through the proxy first."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    proxied = urllib.request.build_opener()
    openers = [direct, proxied] if (urlsplit(url).hostname or "").endswith("niccs.org.cn") else [proxied, direct]
    error: Exception | None = None
    for attempt in range(attempts):
        for opener in openers:
            try:
                with opener.open(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout) as reply:
                    return reply.read().decode("utf-8", "replace")
            except (URLError, OSError, ValueError) as failure:
                error = failure
        time.sleep(1 + attempt)
    raise HarnessError(f"无法读取 {url}：{error}")


def adapter(name: str):
    from . import ngcc_dev, niccs_forum, table
    found = {"table": table.collect, "niccs-forum": niccs_forum.collect, "ngcc-dev": ngcc_dev.collect}.get(name)
    if not found and name != "file":
        raise HarnessError(f"没有这个 adapter：{name}（可用：file、table、niccs-forum、ngcc-dev）")
    return found
