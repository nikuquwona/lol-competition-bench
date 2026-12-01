"""Provider-independent, task-scoped evidence retrieval."""
import json
import re
import http.client
import hashlib
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit, urlunsplit

PROVIDERS = {"deepseek": "publication-date-v1", "deepseek-archive": "archive-assisted-v1", "fixture": "fixture-v1"}
CREDENTIALS = {"deepseek": "DEEPSEEK_API_KEY", "deepseek-archive": "DEEPSEEK_API_KEY"}

MAX_RESPONSE = 1024 * 1024


def cutoff_date(value):
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Search cutoff needs a timezone")
    return stamp.astimezone(timezone.utc).date().isoformat()


def published_before_day(row, as_of):
    date = row.get("date")
    if not isinstance(date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[T ].*)?", date):
        return False
    try:
        return datetime.fromisoformat(date[:10]).date().isoformat() < cutoff_date(as_of)
    except ValueError:
        return False


class DeepSeekSearch:
    accepts = staticmethod(published_before_day)
    warning = "Publication-date filter; not a historical page snapshot."

    def __init__(self, key):
        self.key = key

    def search(self, query, as_of, *, need_content=True):
        before = cutoff_date(as_of)
        # Disallow client-controlled date operators; use a conservative UTC day boundary.
        if not isinstance(query, str) or not query.strip() or re.search(r"\b(?:before|after)\s*:", query, re.I):
            raise ValueError("Provide search text without date operators")
        query = query.strip() + " before:" + before
        if len(query) > 128:
            raise ValueError("Search query too long")
        request = {"query": query, "count": 5, "need_content": need_content}
        conn = http.client.HTTPSConnection("api.deepseek.com", timeout=30)
        try:
            conn.request("POST", "/v1/tools/search", json.dumps(request), {
                "Authorization": "Bearer " + self.key, "Content-Type": "application/json"})
            with conn.getresponse() as response:
                raw = response.read(MAX_RESPONSE + 1)
                if response.status != 200 or len(raw) > MAX_RESPONSE:
                    raise RuntimeError("Search provider unavailable")
            data = json.loads(raw)
        finally:
            conn.close()
        return request, data


def capture_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{14}", value):
        raise ValueError("Invalid capture timestamp")
    return datetime.strptime(value, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)


def archive_before(row, as_of):
    try:
        return capture_time(row["capture_timestamp"]) < datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return False


def archive_request(host, path, *, limit=MAX_RESPONSE):
    """Only fixed archive hosts; do not follow redirects or load live subresources."""
    conn = http.client.HTTPSConnection(host, timeout=5)
    try:
        conn.request("GET", path, headers={"Accept-Encoding": "identity", "User-Agent": "LoLCompetitionBench/1.0"})
        with conn.getresponse() as response:
            if response.status != 200:
                return None, {}
            raw = response.read(limit + 1)
            if len(raw) > limit:
                return None, {}
            return raw, dict((k.lower(), v) for k, v in response.getheaders())
    finally:
        conn.close()


class ArchivedText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.title = []
        self.hidden = 0
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "template", "iframe"}:
            self.hidden += 1
        if tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "template", "iframe"} and self.hidden:
            self.hidden -= 1
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())
            if self.in_title:
                self.title.append(data.strip())


def archived_document(candidate, as_of):
    """Return only captured text whose archive timestamp is strictly before as_of."""
    url = candidate.get("url")
    if not isinstance(url, str) or len(url) > 2048:
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
            return None
        original = urlunsplit(parts._replace(fragment=""))
        cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00")).astimezone(timezone.utc)
        timestamp = (cutoff - timedelta(seconds=1)).strftime("%Y%m%d%H%M%S")
        raw, _ = archive_request("archive.org", "/wayback/available?" + urlencode({"url": original, "timestamp": timestamp}), limit=64 * 1024)
        if raw is None:
            return None
        capture = json.loads(raw).get("archived_snapshots", {}).get("closest", {})
        when = capture.get("timestamp")
        if capture.get("status") != "200" or capture.get("available") is not True or not isinstance(when, str):
            return None
        if capture_time(when) >= cutoff:
            return None
        # Reconstruct an exact raw replay URL on the archive, never trust an upstream redirect.
        archive_path = "/web/" + when + "id_/" + original
        raw, headers = archive_request("web.archive.org", archive_path)
        if raw is None or not headers.get("memento-datetime") or not headers.get("content-type", "").lower().startswith("text/html"):
            return None
        if parsedate_to_datetime(headers["memento-datetime"]) != capture_time(when):
            return None
        parser = ArchivedText()
        parser.feed(raw.decode("utf-8", errors="replace"))
        text = "\n".join(parser.parts).strip()[:50000]
        if not text:
            return None
        return {"title": " ".join(parser.title)[:300] or "Archived page",
                "url": "https://web.archive.org" + archive_path, "snippet": text[:1000],
                "summary": text[:2000], "date": capture_time(when).isoformat(),
                "capture_timestamp": when, "content": text}
    except (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException):
        return None


class ArchiveAssistedSearch(DeepSeekSearch):
    accepts = staticmethod(archive_before)
    warning = ("Only verified earlier archive captures are returned; missing/later captures are omitted. "
               "Search discovery is current and model pretraining may still contaminate a replay.")

    def search(self, query, as_of):
        request, raw = super().search(query, as_of, need_content=False)
        # Ignore every current title, summary, snippet and body. Only use URLs for archive lookup.
        candidates = [r for r in raw.get("results", [])[:5] if isinstance(r, dict) and published_before_day(r, as_of)]
        results = [doc for r in candidates if (doc := archived_document(r, as_of)) is not None]
        request["archive_candidates"] = len(candidates)
        request["archive_verified"] = len(results)
        return request, {"results": results}


class FixtureSearch:
    accepts = staticmethod(published_before_day)
    warning = "Fixture search; not a real provider."

    def search(self, query, as_of):
        return {"query": query, "before": cutoff_date(as_of)}, {"results": []}


ADAPTERS = {"deepseek": DeepSeekSearch, "deepseek-archive": ArchiveAssistedSearch, "fixture": lambda _: FixtureSearch()}


class SearchSession:
    def __init__(self, provider, as_of, key=None, budget=10):
        self.provider = provider
        cutoff_date(as_of)  # Check timezone, but preserve the exact instant for future adapters.
        self.as_of = as_of
        self.backend = ADAPTERS[provider](key)
        self.remaining = budget
        self.documents = {}

    def query(self, body):
        if not isinstance(body, dict) or set(body) != {"query"}:
            raise ValueError("Only query is accepted")
        if self.remaining <= 0:
            raise ValueError("Search budget exhausted")
        self.remaining -= 1
        request, raw = self.backend.search(body["query"], self.as_of)
        # Missing dates are not evidence. Current snippets can still contain later edits.
        results = []
        for row in raw.get("results", []):
            if not isinstance(row, dict):
                continue
            if self.backend.accepts(row, self.as_of):
                doc = {k: row.get(k) for k in ("title", "url", "snippet", "summary", "date")}
                if "capture_timestamp" in row:
                    doc["capture_timestamp"] = row["capture_timestamp"]
                identifier = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
                doc["id"] = identifier
                self.documents[identifier] = {**doc, "content": row.get("content") or ""}
                results.append(doc)
        return request, {"results": results, "provider": self.provider,
                         "as_of": self.as_of, "policy": PROVIDERS[self.provider],
                         "warning": self.backend.warning}

    def fetch(self, body):
        if not isinstance(body, dict) or set(body) != {"id"} or not isinstance(body["id"], str) or body["id"] not in self.documents:
            raise ValueError("Only a returned evidence ID can be fetched")
        return body, {"document": self.documents[body["id"]], "provider": self.provider,
                      "as_of": self.as_of, "policy": PROVIDERS[self.provider],
                      "warning": self.backend.warning}
