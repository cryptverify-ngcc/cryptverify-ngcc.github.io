"""What every step of the harness shares: where the files are, the registry of sources, the candidates of a family and
the items each source reports.

    sources/registry.json            the site's families and its sources, CryptVerify first (README.md)
    sources/<family>/candidates.json the candidates of the family, in the program's order
    sources/<family>/<source>.json   what a source reports: its items (CryptVerify: its results file)
    sources/<family>/findings.json   the ledger: which items are one finding, and what the page says about it
    data/<family>.json               what the page reads, written by `build`

An item is one thing one source says about one candidate: a forum message, a tracker entry, a paper's result, a finding
of CryptVerify. It is named `source:id`.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
DATA = ROOT / "data"
CRYPTVERIFY = "cryptverify"  # the role of the source the page is about; every other source is a peer

SCOPES = {"implementation": "实现", "documentation": "文档", "design": "设计", "side-channel": "侧信道"}
# What CryptVerify's verification (functional equivalence of the reference code and the document) can find.
IN_SCOPE = ("implementation", "documentation")
RESPONSES = {"confirmed": "设计方确认", "fix_proposed": "设计方给出修正", "disputed": "设计方有异议",
             "replied": "设计方已回复", "none": "设计方未回应", "unreported": "尚未公开"}
# Why CryptVerify's verification did not report a finding of its scope that a peer found: kind -> label, explanation,
# and the group, which is what the reason says about the verification itself (MISSED_GROUPS).
MISSED = {
    "escaped": ("漏判：证明覆盖范围内的问题", "在证明覆盖的范围内（参考实现、证明约束内的输入），实现与算法不一致或有缺陷，而验证没有发现。", "escaped"),
    "constraint": ("证明约束之外的输入", "证明固定了合法的摘要长度和一个消息长度；非法或其他摘要长度、接近 2^64 或 GiB 量级的消息长度不在其中。", "outside"),
    "resource": ("分配失败、内存泄漏或并发", "SAW 的内存模型里分配不会失败；证明不检查内存是否释放，也只看单线程的一次调用。", "outside"),
    "unverified": ("不在验证对象内", "只验证参考 C 实现；优化与 AVX 路径、RTL、附加实现、测试驱动和构建配置不在其中。", "outside"),
    "version": ("CryptVerify 验证的版本里已不存在", "CryptVerify 验证的代码与被报告的版本不同，缺陷在其中已修复。", "outside"),
    "dead": ("未执行的代码", "等价性证明只看实际执行的代码。", "outside"),
    "doc_text": ("文档层面的发现不影响算法定义", "笔误、说明文字、常量来源、安全分析和声明不改变算法的输入输出，等价验证对照不出来。", "text"),
    "absorbed": ("规格已按正确读法写成，未记为发现", "规格通过了 KAT 门并与实现一致，文档里另一处矛盾或未说明的地方没有被记录成发现。", "unrecorded"),
    "recorded": ("运行记录里有，发现报告未列出", "验证过程其实记录了这一项，但该算法的发现报告没有整理完成，所以没有列为 CryptVerify 的发现。", "unrecorded"),
    "pending": ("尚未分析", "新出现的发现，原因还没有写。", "unknown"),
}
# What a reason says about the verification. Only `escaped` is a wrong verdict: the proof passed and the problem was
# inside what it covers. The page counts it as the misses of the verification (漏判).
MISSED_GROUPS = {
    "escaped": ("漏判", "在证明覆盖范围内，验证通过后仍被同行发现的实现问题或实现与算法不一致。"),
    "outside": ("在证明覆盖之外", "证明约束之外的输入、未验证的对象（优化实现、RTL 等）、资源与并发、未执行的代码或其他版本。"),
    "text": ("文档文字问题，不影响算法", "笔误、说明文字、安全分析与声明；不改变算法的输入输出，功能等价验证不涉及。"),
    "unrecorded": ("算法验证无误，文档歧义未单独记录", "CryptVerify 的规格取了与实现一致的正确读法并完成证明，只是没有把文档这处矛盾或缺漏记成一项发现。"),
    "unknown": ("尚未分析", "新出现的发现，原因还没有写。"),
}
# CryptVerify's finding types -> the page's scope.
CV_SCOPES = {"implementation_defect": "implementation", "mismatch": "documentation", "inconsistency": "documentation",
             "underspecified": "documentation"}
CV_TYPES = {"implementation_defect": "实现缺陷", "mismatch": "文档与实现不一致", "inconsistency": "文档内部不一致",
            "underspecified": "文档未定义"}


class HarnessError(Exception):
    """Something a person has to put right; its text says what."""


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(file: Path, default=None):
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if default is None:
            raise HarnessError(f"没有这个文件：{relative(file)}")
        return default
    except ValueError as error:
        raise HarnessError(f"{relative(file)} 不是合法的 JSON：{error}")


def write_json(file: Path, value, *, compact: bool = False) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=None if compact else 1,
                      separators=(",", ":") if compact else None)
    temporary = file.with_name(file.name + ".tmp")
    temporary.write_text(text + "\n", encoding="utf-8")
    temporary.replace(file)


def relative(file: Path) -> str:
    try:
        return str(file.resolve().relative_to(ROOT))
    except ValueError:
        return str(file)


# ------------------------------------------------------------------------------------------------------ the registry

def registry() -> dict:
    value = read_json(SOURCES / "registry.json")
    sources = value.get("sources") or []
    names = [source.get("id") for source in sources]
    if len(set(names)) != len(names) or not all(names):
        raise HarnessError("sources/registry.json：每个来源要有不重复的 id")
    if sum(source.get("role") == CRYPTVERIFY for source in sources) != 1:
        raise HarnessError("sources/registry.json：要有且只有一个 role 为 cryptverify 的来源")
    for source in sources:
        if source.get("part_of") and source["part_of"] not in names:
            raise HarnessError(f"sources/registry.json：{source['id']} 的 part_of 指向不存在的来源 {source['part_of']}")
    sources.sort(key=lambda source: source.get("role") != CRYPTVERIFY)  # CryptVerify first, the rest as written
    return value


def families(reg: dict) -> list[dict]:
    return reg.get("families") or []


def family_label(reg: dict, family: str) -> str:
    for item in families(reg):
        if item["id"] == family:
            return item["label"]
    raise HarnessError(f"sources/registry.json 里没有这个算法类别：{family}")


def sources_of(reg: dict, family: str) -> list[dict]:
    """The sources that cover the family: all of them, unless a source names its families."""
    return [source for source in reg["sources"] if family in (source.get("families") or [family])]


def group(source: dict) -> str:
    """The source an item counts under: its own, or the one it is a part of (ngcc-harness's notes count as ngcc.dev)."""
    return source.get("part_of") or source["id"]


def setting(source: dict, family: str, name: str, default=None):
    """A source's setting for a family: `per_family.<family>.<name>`, else the source's own `<name>`."""
    return ((source.get("per_family") or {}).get(family) or {}).get(name, source.get(name, default))


def source_file(source: dict, family: str) -> Path:
    return ROOT / (source.get("file") or "sources/{family}/{id}.json").format(family=family, id=source["id"])


# ---------------------------------------------------------------------------------------------------- the candidates

FILLER = re.compile(r"\b(the|hash|function|functions|family|cryptographic|algorithm|a|highly|secure|for|software|"
                    r"implementation|advanced|expandable|iterative|stream|based)\b", re.I)


def key(name: str) -> str:
    """A candidate's name reduced to what the sites agree on: "The ZC-DMC Hash Function" -> "zcdmc",
    "QuantaSylva Hash (QSH)" -> "quantasylva"."""
    name = re.split(r"[:(]", name or "", maxsplit=1)[0]
    return re.sub(r"[^a-z0-9]", "", FILLER.sub(" ", name.lower()))


def short_name(*names: str) -> str:
    """The name the page shows: the shortest of a candidate's names, without "The ... Hash Function" around it."""
    cleaned = []
    for name in [name for name in names if name]:
        first = re.split(r"[:(]", name, maxsplit=1)[0].strip()
        name = re.sub(r"^(The|Cryptographic Hash Algorithm)\s+", "", first, flags=re.I)
        name = re.sub(r"\s+(Hash\s+)?(Function|Family|Hash)(\s+Family)?$", "", name, flags=re.I)
        name = re.sub(r"^Hash Function\s+", "", name, flags=re.I).strip()
        cleaned.append(name if len(name) > 1 else first)
    return min(cleaned, key=len)


class Candidates:
    """The candidates of a family (candidates.json): {name, title, published, aliases, ids: {source: its id of the
    candidate}, links: {source: {label, url}}}. A source names a candidate by its name, its title, an alias or an id."""

    def __init__(self, family: str):
        self.family = family
        self.file = SOURCES / family / "candidates.json"
        self.rows: list[dict] = read_json(self.file, default=[])
        self.index()

    def index(self) -> None:
        self.by_name = {row["name"]: row for row in self.rows}
        self.keys: dict[str, str] = {}
        for row in self.rows:
            names = [row["name"], row.get("title") or "", *(row.get("aliases") or [])]
            names += re.findall(r"\(([^)]+)\)", " ".join(names))  # an abbreviation in parentheses
            for name in names:
                if key(name):
                    self.keys.setdefault(key(name), row["name"])
            for value in (row.get("ids") or {}).values():
                self.keys.setdefault(str(value).lower(), row["name"])

    def resolve(self, value: str) -> str | None:
        value = (value or "").strip()
        if value in self.by_name:
            return value
        found = self.keys.get(value.lower()) or self.keys.get(key(value))
        if found or len(key(value)) < 4:
            return found
        # "Juzi" and "JuziHash": one name starts the other
        near = {name for known, name in self.keys.items() if len(known) >= 4
                and (known.startswith(key(value)) or key(value).startswith(known))}
        return near.pop() if len(near) == 1 else None

    def names(self) -> list[str]:
        return [row["name"] for row in self.rows]

    def save(self) -> None:
        write_json(self.file, self.rows)
        self.index()


# --------------------------------------------------------------------------------------------------------- the items

def ref(source: str, identifier: str) -> str:
    return f"{source}:{identifier}"


def bullets(points) -> str:
    return "\n".join(f"- {point}" for point in points or [])


def cv_item(finding: dict, row: dict) -> dict:
    """A finding of CryptVerify's results file as an item: its type gives the scope, its facts the summary."""
    kind = finding.get("type") or ""
    item = dict(finding)
    item.setdefault("type_label", CV_TYPES.get(kind, kind))
    item.setdefault("scope", CV_SCOPES.get(kind, "documentation"))
    item.setdefault("affected", "、".join(finding.get("variants") or []))
    item.setdefault("summary", bullets(finding.get("situation")))
    item.setdefault("date", (finding.get("date") or row.get("finished_at") or "")[:10])
    return item


class Items:
    """What every source of a family reports. `self.all[ref]` is the list of items of that name (a name is the
    source's own id, which two candidates may share); `get` takes the one of the candidate first."""

    def __init__(self, reg: dict, family: str, candidates: Candidates, *, strict: bool = True):
        self.family, self.candidates = family, candidates
        self.sources = sources_of(reg, family)
        self.meta: dict[str, dict] = {}
        self.all: dict[str, list[dict]] = {}
        self.order: list[dict] = []
        self.unknown: list[str] = []   # items whose candidate the family does not have
        self.verified: dict[str, dict] = {}  # CryptVerify's state of each candidate it verified
        for source in self.sources:
            file = source_file(source, family)
            value = read_json(file, default={}) if not strict or file.is_file() else read_json(file)
            self.meta[source["id"]] = {name: item for name, item in value.items() if name not in ("items", "candidates")}
            listed = [(item, None) for item in value.get("items") or []]
            for row in value.get("candidates") or []:  # nested: a candidate with its findings (CryptVerify's file)
                name = candidates.resolve(row.get("name") or "")
                if name and source.get("role") == CRYPTVERIFY:
                    self.verified[name] = {name_: row.get(name_) for name_ in ("status", "finished_at", "records", "error")}
                listed += [(cv_item(finding, row) | {"candidate": row.get("name") or ""}, row)
                           for finding in row.get("findings") or []]
            seen = set()
            for item, _ in listed:
                if not item.get("id"):
                    raise HarnessError(f"{relative(file)}：有一条没有 id")
                name = candidates.resolve(item.get("candidate") or "")
                if not name:
                    self.unknown.append(f"{source['id']}:{item['id']}（{item.get('candidate') or '没有写候选算法'}）")
                    continue
                if (name, item["id"]) in seen:
                    raise HarnessError(f"{relative(file)}：{name} 有两条 id 都是 {item['id']}")
                seen.add((name, item["id"]))
                item = item | {"candidate": name, "source": source["id"], "ref": ref(source["id"], str(item["id"]))}
                self.all.setdefault(item["ref"], []).append(item)
                self.order.append(item)

    def get(self, name: str, candidate: str) -> dict | None:
        found = self.all.get(name) or []
        return next((item for item in found if item["candidate"] == candidate), found[0] if len(found) == 1 else None)

    def of(self, candidate: str) -> list[dict]:
        return [item for item in self.order if item["candidate"] == candidate]


# -------------------------------------------------------------------------------------------------------- the ledger

def ledger_file(family: str) -> Path:
    return SOURCES / family / "findings.json"


def ledger(family: str) -> dict:
    """{family, candidates: {name: {findings: [{id, title, summary, scope, affected, response, response_note, items:
    [ref], match_notes: {ref: note}, missed: {kind, reason}}], other: [{note, items: [ref]}]}}}. An item no finding
    and no `other` names has not been reviewed yet."""
    value = read_json(ledger_file(family), default={})
    value.setdefault("family", family)
    value.setdefault("candidates", {})
    return value


def used(entry: dict) -> set[str]:
    return {name for finding in entry.get("findings") or [] for name in finding.get("items") or []} | {
        name for other in entry.get("other") or [] for name in other.get("items") or []}


def pending_items(items: Items, book: dict) -> dict[str, list[dict]]:
    """Per candidate, the items the ledger does not place: new since the last review."""
    taken: dict[str, set[str]] = {name: used(entry) for name, entry in book["candidates"].items()}
    anywhere = set().union(*taken.values()) if taken else set()
    found: dict[str, list[dict]] = {}
    for item in items.order:
        own = taken.get(item["candidate"], set())
        # An item of a name two candidates share is placed only by its own candidate's ledger.
        placed = item["ref"] in own or (len(items.all[item["ref"]]) == 1 and item["ref"] in anywhere)
        if not placed:
            found.setdefault(item["candidate"], []).append(item)
    return found
