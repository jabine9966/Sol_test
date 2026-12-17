"""Minimal server-side Supabase REST writer; never use from browser code."""
from __future__ import annotations
from urllib.parse import urlencode
from .http import JsonHttpClient


class SupabaseRest:
    def __init__(self, project_url: str, service_role_key: str):
        if not project_url or not service_role_key:
            raise ValueError("Supabase URL and service role key are required")
        self.base = project_url.rstrip("/") + "/rest/v1"
        self.key = service_role_key
        self.http = JsonHttpClient(token=service_role_key, min_interval_seconds=0.15, retries=3)

    @staticmethod
    def _validate_table(table: str):
        if not table.replace("_", "").isalnum():
            raise ValueError("invalid table name")

    def insert(self, table: str, rows: list[dict], *, on_conflict: str | None = None):
        if not rows:
            return []
        self._validate_table(table)
        url = f"{self.base}/{table}"
        if on_conflict:
            url += "?" + urlencode({"on_conflict": on_conflict})
        headers = {
            "apikey": self.key,
            "Prefer": "resolution=merge-duplicates,return=representation",
        }
        result = self.http.post(url, rows, headers)
        return result if isinstance(result, list) else ([] if result is None else [result])

    def select(self, table: str, params: dict | None = None):
        self._validate_table(table)
        headers = {"apikey": self.key}
        result = self.http.get(f"{self.base}/{table}", params or {"select": "*"}, headers)
        return result if isinstance(result, list) else ([] if result is None else [result])

    def update(self, table: str, filters: dict, values: dict):
        self._validate_table(table)
        query = urlencode(filters)
        headers = {"apikey": self.key, "Prefer": "return=representation"}
        return self.http.patch(f"{self.base}/{table}?{query}", values, headers)
