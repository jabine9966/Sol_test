#!/usr/bin/env python3
"""Smoke-test Binance remote MCP and OKX local stdio MCP using public market data only."""
from __future__ import annotations
import json, os, selectors, shlex, subprocess, sys, time, urllib.error, urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

BINANCE_URL = os.getenv("BINANCE_MCP_URL", "https://agent.binance.com/mcp/agentic")
OKX_COMMAND = os.getenv("OKX_MCP_COMMAND", "npx --yes @okx_ai/okx-trade-mcp@latest --modules market")
PROTOCOL_VERSION = "2025-03-26"
TIMEOUT = int(os.getenv("MCP_TIMEOUT_SECONDS", "35"))
REPORT_DIR = Path("reports")
REPORT_DIR.mkdir(exist_ok=True)

@dataclass
class Check:
    name: str
    ok: bool
    latency_ms: float | None = None
    detail: str = ""

def compact(value, limit=420):
    text = json.dumps(value, ensure_ascii=False, default=str) if not isinstance(value, str) else value
    return text.replace("\n", " ")[:limit]

def choose_tool(tools, keywords):
    for tool in tools:
        name = str(tool.get("name", "")).lower()
        if all(word in name for word in keywords):
            return tool
    return None

def tool_args(tool, symbol, interval="15m"):
    schema = tool.get("inputSchema") or {}
    props = schema.get("properties") or {}
    required = schema.get("required") or []
    args = {}
    for key in props:
        low = key.lower()
        if any(x in low for x in ("instid", "instrument_id", "instrumentid", "symbol", "inst_id")):
            args[key] = symbol
        elif low in ("insttype", "instrument_type"):
            args[key] = "SWAP"
        elif low in ("bar", "interval", "timeframe", "period"):
            args[key] = interval
        elif low in ("limit", "count", "size"):
            args[key] = 3
    for key in required:
        if key not in args:
            low = key.lower()
            if any(x in low for x in ("instid", "instrument", "symbol")):
                args[key] = symbol
            elif low in ("insttype", "instrument_type"):
                args[key] = "SWAP"
            elif low in ("bar", "interval", "timeframe", "period"):
                args[key] = interval
            elif low in ("limit", "count", "size"):
                args[key] = 3
    return args

def has_data(result):
    if not isinstance(result, dict) or result.get("isError"):
        return False
    structured = result.get("structuredContent")
    if structured not in (None, {}, [], ""):
        return True
    content = result.get("content")
    if isinstance(content, list):
        return any((item.get("text") or item.get("data")) for item in content if isinstance(item, dict))
    return content not in (None, {}, [], "")

def result_text(result):
    if not isinstance(result, dict):
        return compact(result)
    if result.get("isError"):
        return "isError=true " + compact(result.get("content", result))
    return compact(result.get("structuredContent", result.get("content", result)))

def parse_response(body):
    body = body.strip()
    try:
        value = json.loads(body)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass
    data_lines = [line[5:].strip() for line in body.splitlines() if line.startswith("data:")]
    for line in reversed(data_lines):
        if line and line != "[DONE]":
            value = json.loads(line)
            if isinstance(value, dict):
                return value
    raise RuntimeError("response was not JSON-RPC JSON/SSE: " + body[:250])

class RemoteMCP:
    def __init__(self, endpoint):
        self.endpoint, self.session_id, self.next_id = endpoint, None, 1
    def request(self, method, params=None):
        rid = self.next_id
        self.next_id += 1
        payload = {"jsonrpc":"2.0", "id":rid, "method":method}
        if params is not None: payload["params"] = params
        headers = {"Content-Type":"application/json", "Accept":"application/json, text/event-stream",
                   "MCP-Protocol-Version":PROTOCOL_VERSION, "User-Agent":"Sol_test-mcp-healthcheck/1.0"}
        if self.session_id: headers["Mcp-Session-Id"] = self.session_id
        authorization = os.getenv("BINANCE_MCP_AUTHORIZATION", "").strip()
        if authorization:
            headers["Authorization"] = authorization if authorization.lower().startswith("bearer ") else "Bearer " + authorization
        req = urllib.request.Request(self.endpoint, data=json.dumps(payload).encode(), headers=headers, method="POST")
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
                body = response.read().decode("utf-8", errors="replace")
                self.session_id = response.headers.get("Mcp-Session-Id", self.session_id)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')[:350]}") from exc
        message = parse_response(body)
        if message.get("error"): raise RuntimeError(compact(message["error"]))
        if message.get("id") != rid: raise RuntimeError(f"JSON-RPC id mismatch: expected {rid}, got {message.get('id')}")
        return {"result":message.get("result"), "latency_ms":(time.perf_counter()-started)*1000}
    def notify(self, method):
        payload = {"jsonrpc":"2.0", "method":method}
        headers = {"Content-Type":"application/json", "Accept":"application/json, text/event-stream",
                   "MCP-Protocol-Version":PROTOCOL_VERSION}
        if self.session_id: headers["Mcp-Session-Id"] = self.session_id
        authorization = os.getenv("BINANCE_MCP_AUTHORIZATION", "").strip()
        if authorization:
            headers["Authorization"] = authorization if authorization.lower().startswith("bearer ") else "Bearer " + authorization
        req = urllib.request.Request(self.endpoint, data=json.dumps(payload).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT): pass
        except urllib.error.HTTPError as exc:
            if exc.code not in (202, 204): raise RuntimeError(f"notification HTTP {exc.code}") from exc

class StdioMCP:
    def __init__(self, command):
        self.command, self.proc = command, None
        self.selector, self.next_id = selectors.DefaultSelector(), 1
    def start(self):
        self.proc = subprocess.Popen(shlex.split(self.command), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self.selector.register(self.proc.stdout, selectors.EVENT_READ)
    def request(self, method, params=None):
        if not self.proc or not self.proc.stdin: raise RuntimeError("stdio MCP is not running")
        rid = self.next_id
        self.next_id += 1
        payload = {"jsonrpc":"2.0", "id":rid, "method":method}
        if params is not None: payload["params"] = params
        started = time.perf_counter()
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            events = self.selector.select(timeout=max(0.05, deadline-time.monotonic()))
            if not events: continue
            line = self.proc.stdout.readline()
            if not line: raise RuntimeError(f"stdio MCP exited (code={self.proc.poll()})")
            try: message = json.loads(line)
            except json.JSONDecodeError: continue
            if message.get("id") != rid: continue
            if message.get("error"): raise RuntimeError(compact(message["error"]))
            return {"result":message.get("result"), "latency_ms":(time.perf_counter()-started)*1000}
        raise TimeoutError(f"timed out waiting for {method}")
    def notify(self, method):
        if self.proc and self.proc.stdin:
            self.proc.stdin.write(json.dumps({"jsonrpc":"2.0", "method":method}) + "\n")
            self.proc.stdin.flush()
    def close(self):
        self.selector.close()
        if self.proc:
            self.proc.terminate()
            try: self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired: self.proc.kill()

def exercise(label, client, symbol, checks):
    started = time.perf_counter()
    init = client.request("initialize", {"protocolVersion":PROTOCOL_VERSION, "capabilities":{},
        "clientInfo":{"name":"sol-test-healthcheck", "version":"1.0.0"}})
    checks.append(Check(f"{label}: initialize", True, init["latency_ms"], "MCP handshake succeeded"))
    client.notify("notifications/initialized")
    listing = client.request("tools/list", {})
    tools = (listing.get("result") or {}).get("tools") or []
    checks.append(Check(f"{label}: tools/list", bool(tools), listing["latency_ms"], f"{len(tools)} tools discovered"))
    if not tools: raise RuntimeError(f"{label}: server exposed no tools")
    specs = [
        ("ticker", ("ticker",), symbol, "15m"),
        ("15m candles", ("candle",), symbol, "15m"),
        ("open interest", ("open","interest"), symbol, "15m"),
        ("funding rate", ("funding","rate"), symbol, "15m"),
    ]
    calls = {}
    for title, keywords, instrument, interval in specs:
        tool = choose_tool(tools, keywords)
        if not tool:
            checks.append(Check(f"{label}: {title}", False, None, "matching market-data tool not exposed"))
            continue
        name, args = tool["name"], tool_args(tool, instrument, interval)
        try:
            response = client.request("tools/call", {"name":name, "arguments":args})
            result = response.get("result")
            ok = has_data(result)
            detail = f"tool={name}; args={compact(args,120)}; data={result_text(result)}"
            checks.append(Check(f"{label}: {title}", ok, response["latency_ms"], detail))
            calls[title] = {"tool":name, "arguments":args, "result":result}
        except Exception as exc:
            checks.append(Check(f"{label}: {title}", False, None, f"tool={name}; {type(exc).__name__}: {exc}"))
    return {"tools":[t.get("name") for t in tools], "elapsed_ms":round((time.perf_counter()-started)*1000,1), "calls":calls}

def main():
    checks, details = [], {"generated_at_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "binance_endpoint":BINANCE_URL, "okx_command":OKX_COMMAND,
        "scope":"public market data only; no credentials; no trading"}
    try: details["binance"] = exercise("Binance", RemoteMCP(BINANCE_URL), "SOLUSDT", checks)
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        if "HTTP 401" in message or "HTTP 403" in message:
            checks.append(Check("Binance: MCP authentication", False, None,
                f"Remote endpoint responded but rejected the unauthenticated MCP request ({message}). "
                "A valid Binance MCP authorization token is required for this runner test."))
        else:
            checks.append(Check("Binance: startup/handshake", False, None, message))
    okx = StdioMCP(OKX_COMMAND)
    try:
        okx.start()
        details["okx"] = exercise("OKX", okx, "SOL-USDT-SWAP", checks)
    except Exception as exc:
        checks.append(Check("OKX: startup/handshake", False, None, f"{type(exc).__name__}: {exc}"))
    finally: okx.close()
    overall = len(checks) == 12 and all(c.ok for c in checks)
    details["overall_ok"] = overall
    details["checks"] = [c.__dict__ for c in checks]
    (REPORT_DIR/"exchange-mcp-healthcheck.json").write_text(json.dumps(details,ensure_ascii=False,indent=2),encoding="utf-8")
    lines = ["# Exchange MCP availability report","",f"- Run time (UTC): {details['generated_at_utc']}",
        f"- Overall: **{'PASS' if overall else 'FAIL'}**",
        "- Scope: public market data only; no API keys; no orders or account actions.","",
        "| Check | Result | Latency | Detail |","|---|---:|---:|---|"]
    for c in checks:
        latency = f"{c.latency_ms:.1f} ms" if c.latency_ms is not None else "—"
        detail = c.detail.replace("|","\\|").replace("\n"," ")[:300]
        lines.append(f"| {c.name} | {'PASS' if c.ok else 'FAIL'} | {latency} | {detail} |")
    lines += ["","Full machine-readable details: exchange-mcp-healthcheck.json",""]
    report = "\n".join(lines)
    (REPORT_DIR/"exchange-mcp-healthcheck.md").write_text(report,encoding="utf-8")
    print(report)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as f: f.write(report)
    return 0 if overall else 1

if __name__ == "__main__":
    sys.exit(main())
