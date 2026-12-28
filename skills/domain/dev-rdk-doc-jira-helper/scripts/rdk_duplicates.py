"""Advisory MANUAL search. Jira visibility and indexing can hide duplicates."""

import re
from unicodedata import normalize
from urllib.parse import unquote, urlsplit

from rdk_api import JiraError, PROJECT, issue_key


def _pages(description):
    # Use the guide's page line when present, otherwise allow older free-form reports.
    line = re.search(r"(?m)^\s*(?:【页面】|\[页面\])[^\n]*", description)
    text = line.group() if line else description
    pages = set()
    for url in re.findall(r"https?://[^\s\[\]<>|，。；）]+", text, re.I):
        try:
            parsed = urlsplit(url.rstrip(".,;)"))
        except ValueError:
            continue
        if parsed.hostname:
            fragment = parsed.fragment if parsed.fragment.startswith(("/", "!/")) else ""
            pages.add(parsed._replace(netloc=parsed.netloc.lower(), fragment=fragment,
                                      path=parsed.path.rstrip("/")).geturl())
    return pages


def _title(text):
    text = normalize("NFKC", text).casefold().replace("【", "[").replace("】", "]")
    return re.sub(r"\s*([\[\]])\s*", r"\1", " ".join(text.split()))


def _topic(title):
    return re.sub(r"^(?:\[[^\]]+\])+", "", title)


def _related(left, right):
    # Same text with different prefixes, or a distinctive shared final phrase.
    a, b = (re.sub(r"[\W_]", "", _topic(t)) for t in (left, right))
    if not a or not b:
        return False
    if a[-18:] == b[-18:]:  # Also covers identical shorter topics.
        return True
    return a[-6:] == b[-6:] and re.fullmatch(r"[\u3400-\u9fff]{6}", a[-6:]) is not None


def _query(title, pages):
    # Allow only alphanumeric terms in JQL. Punctuation from input cannot become
    # a quote, Lucene operator or additional clause. Never search the whole project.
    ignore = {"and", "or", "not", "the", "for", "of", "in", "to", "on", "is",
              "html", "htm", "index", "docs", "doc", "rdk", "en", "cn", "zh"}

    def clause(field, text):
        words = [w[:32] for w in re.findall(r"[^\W_]{2,}", text.casefold())
                 if w not in ignore and not w.isdecimal()]
        if not words:
            return ""
        terms = words[-1:] if len(words[-1].encode("utf-8")) >= 15 else words[-2:]
        return " AND ".join(f'{field} ~ "{w}"' for w in terms)

    clauses = [clause("summary", _topic(title))]
    for url in sorted(pages)[:5]:
        parsed = urlsplit(url)
        clauses.append(clause("description", unquote(parsed.path + parsed.fragment)))
    filters = " OR ".join(f"({c})" for c in dict.fromkeys(clauses) if c)
    if not filters:
        raise JiraError("No usable search terms. Check the page URL and summary.")
    return f"project = {PROJECT} AND ({filters}) ORDER BY key ASC"


def find_matches(jira, draft) -> list[dict]:
    """Retrieve limited candidates and compare locally, without writing to Jira."""
    title, description = _title(draft["summary"]), draft["description"]
    pages = _pages(description)
    query = _query(title, pages)
    matches, seen = {}, set()
    start, previous_total = 0, None
    while True:
        response = jira.get("search", jql=query, fields="summary,description",
                            startAt=start, maxResults=50)
        issues, total = response.get("issues"), response.get("total")
        if (not isinstance(issues, list) or not isinstance(total, int)
                or response.get("startAt") != start or start + len(issues) > total
                or (start < total and not issues)):
            raise JiraError("Incomplete duplicate search results. Retry the preview.")
        if total > 500:
            raise JiraError("Over 500 search candidates. Narrow the page URL or summary.")
        if previous_total is not None and total != previous_total:
            raise JiraError("Duplicate search results changed. Retry the preview.")
        previous_total = total
        for issue in issues:
            key = issue_key(issue["key"])
            if key in seen:
                raise JiraError("Duplicate search results changed. Retry the preview.")
            seen.add(key)
            fields = issue["fields"]
            summary, body = fields["summary"], fields.get("description") or ""
            other_title, other_pages = _title(summary), _pages(body)
            if title == other_title or pages & other_pages or _related(title, other_title):
                # Two grouped tickets can have the same first finding and count,
                # while the second finding is new. Keep those for review.
                exact = title == other_title and body.split() == description.split()
                matches[key] = {"key": key, "summary": summary, "exact": exact}
        start += len(issues)
        if start == total:
            return [matches[key] for key in sorted(matches)]
