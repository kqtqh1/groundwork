"""Source metadata, duplicate detection, evidence strength and contradiction details.

Everything here is deterministic and explainable. Nothing is scored as a percentage: labels come
with the reason they were given, and anything that cannot be read from the source is "unknown".
Source text is untrusted data; it is only searched with regular expressions, never executed.
"""
import re
from urllib.parse import unquote, urlparse

MONTHS = ("january february march april may june july august september october november december "
          "enero pebrero marso abril mayo hunyo hulyo agosto setyembre oktubre nobyembre disyembre").split()
MONTH = "|".join(m.capitalize() for m in MONTHS)
DATE = re.compile(rf"\b(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}} (?:{MONTH}) \d{{4}}|(?:{MONTH}) \d{{1,2}}, \d{{4}}|(?:{MONTH}) \d{{4}})\b")
PUBLISHED = re.compile(rf"\b(?:published|updated|effective|posted|dated|last (?:updated|revised))\b[^.\n]{{0,25}}?({DATE.pattern})",
                       re.IGNORECASE)
AUTHOR = re.compile(r"^\s*(?:[Bb]y|[Aa]uthor:)\s+([A-Z][\w.'-]+(?: [A-Z][\w.'-]+){0,3})\s*$", re.MULTILINE)
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
UNKNOWN = "unknown"


def source_metadata(source, texts):
    """What can be read from a source's address and its first passages; the rest is "unknown"."""
    # uploaded passages start with their location line ("Page 1", "Sheet1 · row 2"), which is not a title
    if source.startswith("/api/"):
        texts = [t.partition("\n")[2] if "\n" in t and len(t.partition("\n")[0]) <= 80 else t for t in texts]
    head = "\n".join(texts[:3])
    if source.startswith("/api/"):
        name = unquote(source.rstrip("/").rsplit("/", 1)[-1])
        kind, site = "uploaded file", UNKNOWN
    else:
        url = urlparse(source)
        name, kind, site = url.path.rstrip("/").rsplit("/", 1)[-1] or url.netloc, "web page", url.netloc.removeprefix("www.")
    published = PUBLISHED.search(head)
    author = AUTHOR.search(head)
    title = next((line.strip("# ").strip() for line in head.splitlines() if line.strip()), "")
    return dict(source=source, kind=kind, site=site, name=name or UNKNOWN, title=title[:120] or UNKNOWN,
                published=published.group(1) if published else UNKNOWN, author=author.group(1) if author else UNKNOWN)


def _shingles(text, n=5):
    words = re.findall(r"\w+", text.casefold())
    return {tuple(words[i:i + n]) for i in range(max(1, len(words) - n + 1))}


def duplicates(texts_by_source, threshold=0.8):
    """Pairs of sources whose text is the same or nearly the same (5-word shingle overlap).

    Returns {source: earlier source it duplicates}. The earlier source in input order is kept as the original."""
    shingles = {s: _shingles(" ".join(t)) for s, t in texts_by_source.items() if t}
    out = {}
    order = list(shingles)
    for i, later in enumerate(order):
        for earlier in order[:i]:
            if earlier in out:
                continue
            a, b = shingles[earlier], shingles[later]
            # containment, so a republished copy with an extra notice still counts
            if len(a & b) >= threshold * min(len(a), len(b)):
                out[later] = earlier
                break
    return out


def strength(finding, duplicate_of):
    """A label and its reason for one finding. Duplicated sources count once."""
    verified = [s for s in finding["statements"] if s["verified"]]
    sources = {s["source"] for s in verified}
    independent = {duplicate_of.get(s, s) for s in sources}
    merged = len(sources) - len(independent)
    note = f" {merged} of them repeats another source, so it is counted once." if merged else ""
    if not verified:
        return "unverified", "No quote for this point was found in its source." + note, len(independent)
    if finding["status"] == "conflict" and len(independent) >= 2:
        return "contested", f"Sources disagree on this point; {len(independent)} independent sources are quoted." + note, len(independent)
    if finding.get("support") == "partially supported":
        return "limited", "Quotes were found, but part of the claim is not in them." + note, len(independent)
    if len(independent) >= 2:
        return "strong", f"{len(independent)} independent sources say this, with verified quotes." + note, len(independent)
    return "limited", "Only one independent source says this." + note, len(independent)


def differences(finding):
    """For a conflict, the numbers and dates each source's quotes state, so the disagreement is visible."""
    out = []
    for s in finding["statements"]:
        if s["verified"]:
            out.append(dict(source=s["source"], quote=s["quote"], dates=DATE.findall(s["quote"]),
                            numbers=NUMBER.findall(DATE.sub(" ", s["quote"]))))
    return out


def annotate(result, texts_by_source):
    """Add source metadata, duplicate links, evidence strength and conflict details to a comparison result.

    `texts_by_source` maps each source to its passages (any subset; the first ones should be the start of
    the document, where titles and dates usually are)."""
    sources = result["sources"]
    dup = duplicates({s: texts_by_source.get(s, []) for s in sources})
    numbered = {sources.index(s) + 1: sources.index(o) + 1 for s, o in dup.items()}
    result["source_info"] = [dict(source_metadata(s, texts_by_source.get(s, [])),
                                  duplicate_of=sources.index(dup[s]) + 1 if s in dup else None) for s in sources]
    for f in result["findings"]:
        f["strength"], f["strength_reason"], f["independent_sources"] = strength(f, numbered)
        # a page and its copy agreeing is one source saying something, not common ground
        if f["status"] == "agreed" and f["independent_sources"] < 2 and len({s["source"] for s in f["statements"]}) > 1:
            f["status"], f["merged_duplicates"] = "single", True
        if f["status"] == "conflict":
            f["differences"] = differences(f)
    return result
