"""Minimal server-side Supabase REST writer; never use from browser code."""
from __future__ import annotations
from .http import JsonHttpClient

class SupabaseRest:
    def __init__(self, project_url: str, service_role_key: str):
        if not project_url or not service_role_key:
            raise ValueError("Supabase URL and service role key are required")
        self.base = project_url.rstrip("/") + "/rest/v1"
        self.key = service_role_key
        self.http = JsonHttpClient(token=service_role_key, min_interval_seconds=0.15)

    def insert(self, table: str, rows: list[dict], *, upsert: bool = False):
        if not rows:
            return []
        if not table.replace("_", "").isalnum():
            raise ValueError("invalid table name")
        headers = {"apikey": self.key, "Prefer": "return=representation"}
        if upsert:
            headers["Prefer"] += ",resolution=merge-duplicates"
        return self.http.post(f"{self.base}/{table}", rows, headers)
