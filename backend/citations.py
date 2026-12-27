"""Evidence from the tools, and the citation check. Plain code, no LLM."""

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


# --- Evidence ---------------------------------------------------------------


@dataclass
class Evidence:
    """One source returned by a tool: a document chunk, a web result or the time tool."""

    id: str  # "D1" (document), "W1" (web) or "T1" (time)
    text: str
    file: str = ""
    page: int = 0
    title: str = ""
    url: str = ""

    def citation(self) -> str:
        """How the answer should cite this source."""
        if self.file:
            return f"[{self.file}, p. {self.page}]"
        if self.url:
            return f"[{self.title or self.url}]({clean_url(self.url)})"
        return ""


def _tool_result(response: Any) -> dict:
    """Unpack a tool response. MCP tools return their dict as JSON text."""
    if isinstance(response, dict) and isinstance(response.get("content"), list):
        try:
            response = json.loads(response["content"][0]["text"])
        except (IndexError, KeyError, TypeError, ValueError):
            return {}
    return response if isinstance(response, dict) else {}


def build_evidence(tool_results: list[tuple[str, Any]]) -> list[Evidence]:
    """Turn this turn's (tool name, response) pairs into numbered evidence."""
    evidence: list[Evidence] = []
    seen = set()  # two searches often return the same chunk

    def add(prefix: str, **fields) -> None:
        key = tuple(sorted(fields.items()))
        if key not in seen:
            seen.add(key)
            number = sum(e.id.startswith(prefix) for e in evidence) + 1
            evidence.append(Evidence(id=f"{prefix}{number}", **fields))

    for name, response in tool_results:
        result = _tool_result(response)
        if result.get("status") != "success":
            continue
        if name == "search_documents":
            for r in result["results"]:
                add("D", text=r["text"], file=r["source"], page=r["page"])
        elif name == "web_search":
            for r in result["results"]:
                add("W", text=r["content"], title=r["title"], url=r["url"])
        elif name == "get_current_time":
            add("T", text=f"Current time in {result['city']}: {result['time']}")
    return evidence


# --- Finding citations ------------------------------------------------------

# One level of brackets inside a title is allowed: "[1706.03762] Attention Is ...".
_TITLE = r"\[(?:[^\[\]]|\[[^\[\]]*\])+\]"
# One level of parentheses inside a url is allowed: ".../Transformer_(deep_learning)".
_URL = r"\(\s*<?(?P<url>(?:[^\s()<>]|\([^\s()]*\))+)>?(?:\s+\"[^\"]*\")?\s*\)"

CITATION = re.compile(
    rf"(?P<code>```.*?```|`[^`\n]*`)"  # code is matched first, so it can be skipped
    rf"|!?(?P<title>{_TITLE}){_URL}"
    rf"|(?P<bracket>{_TITLE})"
    rf"|(?P<bare>https?://[^\s<>\[\]()]+(?:\([^\s()]*\)[^\s<>\[\]()]*)*)",
    re.DOTALL,
)

# Links that the model put into the parentheses of another link: "[A](url1, [B](url2))".
_PLAIN_URL = r"https?://(?:[^\s()<>\[\]]|\([^\s()]*\))+?"
_NESTED_LINKS = re.compile(
    rf"(?P<code>```.*?```|`[^`\n]*`)"
    rf"|(?P<first>{_TITLE}\( *{_PLAIN_URL})"
    rf"(?P<rest>(?: *[,;] *(?:{_TITLE}\( *{_PLAIN_URL} *\)|{_PLAIN_URL}))+)"
    rf"(?: *\)|(?<=\)))",  # the last parenthesis may be missing
    re.DOTALL,
)


def split_nested_links(draft: str) -> str:
    """Turn "[A](url1, [B](url2))" into "[A](url1), [B](url2)", so each link can be checked."""
    def split(m: re.Match) -> str:
        if m["code"]:
            return m[0]
        rest = re.sub(rf"(?<=[,; ])({_PLAIN_URL})(?= *(?:[,;]|$))", r"[\1](\1)", m["rest"])
        return f"{m['first']}){rest}"

    return _NESTED_LINKS.sub(split, draft)


TRACKING_PARAMS = {"gclid", "fbclid", "msclkid", "igshid", "mc_cid", "mc_eid", "ref_src"}


def clean_url(url: str) -> str:
    """Remove tracking parameters, as the agent's instruction asks for, and any "user@"."""
    parts = urlsplit(url)
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    host = parts.netloc.rpartition("@")[2]
    return urlunsplit(parts._replace(netloc=host, query=urlencode(query)))


def _url_key(url: str) -> tuple:
    """Compare urls without scheme, "www.", fragment and trailing slash."""
    parts = urlsplit(clean_url(url))
    query = sorted(parse_qsl(parts.query, keep_blank_values=True))
    return parts.netloc.lower().removeprefix("www."), parts.path.rstrip("/"), tuple(query)


def words(text: str) -> list[str]:
    """Lowercase words only: ignores spaces, punctuation and markdown."""
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())


@dataclass
class Citation:
    """A citation found in the draft, at draft[start:end]."""

    start: int
    end: int
    text: str
    status: Literal["valid", "repaired", "invalid"]
    replacement: str  # the correct citation, or empty if there is none


def _check_document(text: str, evidence: list[Evidence]) -> bool:
    """True if every file and page in "[a.pdf, p. 3; b.pdf, pp. 4-5]" is in the evidence."""
    known = {(e.file.casefold(), e.page) for e in evidence if e.file}
    file = ""
    for part in text.strip("[]").split(";"):
        match = re.match(r"\s*(.+?\.pdf)\b(.*)", part, re.IGNORECASE | re.DOTALL)
        if match:
            file, part = match[1].strip("*_` ").casefold(), match[2]
        pages = [int(n) for n in re.findall(r"\d+", part)]
        if not pages or any((file, page) not in known for page in pages):
            return False
    return True


def _find_by_title(title: str, evidence: list[Evidence]) -> Evidence | None:
    """The web result with this title or site name, like "example.com".

    None if there is none, or if several different pages match.
    """
    wanted = words(title)
    site = title.strip().lower().removeprefix("www.")
    matches = {}
    for e in evidence:
        found = words(e.title)
        # One may be part of the other: "[1706.03762] Attention Is All You Need",
        # "BERT (language model) - Wikipedia". 3 words or more, to avoid accidents.
        short, long = sorted((wanted, found), key=len)
        size = len(short)
        inside = size >= 3 and any(
            long[i : i + size] == short for i in range(len(long) - size + 1)
        )
        if e.url and wanted and (wanted == found or inside or site == _url_key(e.url)[0]):
            matches[_url_key(e.url)] = e
    return next(iter(matches.values())) if len(matches) == 1 else None


def _check_url_list(text: str, evidence: list[Evidence]) -> tuple[str, str]:
    """Check brackets with urls inside, like [url1, url2] or [title, [name](url)].

    Returns the status, and proper links to the sources that do exist.
    """
    urls = [m["url"] or m["bare"].rstrip(".,;:") for m in CITATION.finditer(text[1:-1])
            if m["url"] or m["bare"]]
    by_url = {_url_key(e.url): e for e in evidence if e.url}
    known = {key: by_url[key] for key in map(_url_key, urls) if key in by_url}
    links = " ".join(e.citation() for e in known.values())
    return ("repaired" if all(_url_key(u) in by_url for u in urls) else "invalid"), links


def _looks_like_title(text: str) -> bool:
    """False for brackets that are not citations, such as [1], [0, 1] or [MASK]."""
    return len(re.findall(r"[^\W\d_]", text)) >= 3 and not re.fullmatch(r"[A-Z]+", text)


def check_citations(draft: str, evidence: list[Evidence]) -> list[Citation]:
    """Check every citation in the draft against this turn's evidence."""
    by_url = {_url_key(e.url): e for e in evidence if e.url}
    citations = []
    for m in CITATION.finditer(draft):
        text = m[0]
        if m["code"]:
            continue
        if m["url"] or m["bare"]:
            url = m["url"] or text.rstrip(".,;:!?*_\"'")
            if m["bare"]:
                text = url
            if _url_key(url) in by_url:
                found, status = text, "valid"
            else:  # wrong url, but maybe the title is right
                source = _find_by_title(m["title"][1:-1], evidence) if m["title"] else None
                found = source.citation() if source else ""
                status = "repaired" if source else "invalid"
        elif re.search(r"\.pdf\b", text, re.IGNORECASE):
            valid = _check_document(text, evidence)
            found, status = (text, "valid") if valid else ("", "invalid")
        elif re.search(r"https?://", text):
            status, found = _check_url_list(text, evidence)
        else:  # a title without a url
            title = m["bracket"][1:-1]
            whole = _find_by_title(title, evidence)
            if whole is None and not _looks_like_title(title):
                continue
            # Not one title? Then maybe a list: [example.com, other.org]
            sources = [whole] if whole else [_find_by_title(t, evidence) for t in title.split(",")]
            found = " ".join(dict.fromkeys(s.citation() for s in sources if s))
            status = "repaired" if all(sources) else "invalid"
        citations.append(Citation(m.start(), m.start() + len(text), text, status, found))
    return citations
