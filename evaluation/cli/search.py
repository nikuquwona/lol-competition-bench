"""Provider-independent, task-scoped evidence retrieval."""
import json
import re
import http.client
import hashlib
from datetime import datetime, timezone

PROVIDERS = {"deepseek": "publication-date-v1", "fixture": "fixture-v1"}
CREDENTIALS = {"deepseek": "DEEPSEEK_API_KEY"}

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

    def search(self, query, as_of):
        before = cutoff_date(as_of)
        # Disallow client-controlled date operators; use a conservative UTC day boundary.
        if not isinstance(query, str) or not query.strip() or re.search(r"\b(?:before|after)\s*:", query, re.I):
            raise ValueError("Provide search text without date operators")
        query = query.strip() + " before:" + before
        if len(query) > 128:
            raise ValueError("Search query too long")
        request = {"query": query, "count": 5, "need_content": True}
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


class FixtureSearch:
    accepts = staticmethod(published_before_day)
    warning = "Fixture search; not a real provider."

    def search(self, query, as_of):
        return {"query": query, "before": cutoff_date(as_of)}, {"results": []}


ADAPTERS = {"deepseek": DeepSeekSearch, "fixture": lambda _: FixtureSearch()}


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
