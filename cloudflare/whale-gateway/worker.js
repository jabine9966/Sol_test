export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const json = (body, status = 200) => new Response(JSON.stringify(body), {
      status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" }
    });
    if (url.pathname === "/health") return json({ ok: true, service: "sol-test-whale-gateway", version: "1.1.0" });
    const auth = request.headers.get("authorization") || "";
    if (!env.GATEWAY_ACCESS_TOKEN || auth !== "Bearer " + env.GATEWAY_ACCESS_TOKEN) return json({ error: "unauthorized" }, 401);
    if (!env.TRADERSPY_API_TOKEN) return json({ error: "upstream_not_configured" }, 503);
    const allowed = new Set(["binance", "hyperliquid", "bybit", "okx"]);
    const exchanges = (url.searchParams.get("exchanges") || "binance,hyperliquid,bybit,okx").split(",").map(x => x.trim().toLowerCase()).filter(Boolean);
    if (exchanges.some(x => !allowed.has(x))) return json({ error: "invalid_exchange" }, 400);
    const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
    async function getPage(status, offset) {
      const endpoint = new URL("https://api.traderspy.app/v1/smart-money/positions");
      endpoint.searchParams.set("status", status);
      endpoint.searchParams.set("source", "all");
      endpoint.searchParams.set("symbol", "SOL");
      endpoint.searchParams.set("limit", "50");
      endpoint.searchParams.set("offset", String(offset));
      let last;
      for (let attempt = 0; attempt < 2; attempt++) {
        const response = await fetch(endpoint.toString(), {
          headers: { "authorization": "Bearer " + env.TRADERSPY_API_TOKEN, "accept": "application/json" }
        });
        if (response.ok) return { body: await response.json(), rate: {
          limit: response.headers.get("x-ratelimit-limit"),
          remaining: response.headers.get("x-ratelimit-remaining"),
          reset: response.headers.get("x-ratelimit-reset")
        }};
        const body = await response.text();
        last = { status: response.status, body: body.slice(0, 1000), retryAfter: response.headers.get("retry-after") };
        // Daily quota exhaustion is not retried. Retry only transient server failures.
        if (![500, 502, 503, 504].includes(response.status) || attempt === 1) break;
        await pause(1000 * (attempt + 1));
      }
      throw new Error("TraderSpy upstream " + last.status + ": " + last.body);
    }
    try {
      if (url.pathname === "/v1/sol/perpetual/whales") {
        const minNotional = Number(url.searchParams.get("min_notional_usd") || "500000");
        if (!Number.isFinite(minNotional) || minNotional < 0 || minNotional > 1000000000) return json({ error: "invalid_min_notional_usd" }, 400);
        const first = await getPage("open", 0);
        let rows = Array.isArray(first.body.data) ? first.body.data : [];
        const pagination = first.body.pagination || {};
        let rate = first.rate, pages = 1;
        if (pagination.hasMore) {
          await pause(1200);
          const second = await getPage("open", 50);
          rows = rows.concat(Array.isArray(second.body.data) ? second.body.data : []);
          rate = second.rate; pages++;
        }
        const asOf = new Date().toISOString();
        const positions = rows.filter(p => {
          const exchange = String(p.source || "").toLowerCase();
          const side = String(p.side || "").toUpperCase();
          const symbol = String(p.symbol || "").toUpperCase();
          const notional = Math.abs(Number(p.size || 0) * Number(p.markPrice || 0));
          return exchanges.includes(exchange) && (symbol === "SOL" || symbol === "SOLUSDT") &&
            (side === "LONG" || side === "SHORT") && Number.isFinite(notional) && notional > minNotional && p.isOpen !== false;
        }).map(p => ({
          exchange: String(p.source).toLowerCase(),
          account_key: String(p.source).toLowerCase() + ":" + String(p.topTraderId || ""),
          account_id: String(p.topTraderId || ""),
          account_name: p.traderName || null,
          account_url: p.traderUrl || null,
          symbol: "SOLUSDT",
          position_side: String(p.side).toUpperCase(),
          side: String(p.side).toUpperCase(),
          size: Number(p.size || 0),
          notional_usd: Math.abs(Number(p.size || 0) * Number(p.markPrice || 0)),
          entry_price: p.entryPrice == null ? null : Number(p.entryPrice),
          mark_price: p.markPrice == null ? null : Number(p.markPrice),
          leverage: p.leverage == null ? null : Number(p.leverage),
          unrealized_pnl: p.unrealizedPnl == null ? null : Number(p.unrealizedPnl),
          opened_at: p.openTime == null ? null : new Date(Number(p.openTime)).toISOString(),
          last_event: p.lastEvent || null,
          is_open: p.isOpen !== false,
          captured_at: asOf
        }));
        return json({ as_of: asOf, source: "traderspy", symbol: "SOLUSDT", min_notional_usd_exclusive: minNotional,
          exchanges, requested_windows: ["15m","2h","4h","8h"], pagination: { pages_requested: pages, upstream_total: pagination.total ?? null },
          api_rate_limit: rate, positions });
      }
      if (url.pathname === "/v1/sol/perpetual/closed-whales") {
        const sinceRaw = url.searchParams.get("since");
        const since = sinceRaw ? Date.parse(sinceRaw) : Date.now() - 8 * 3600000;
        if (!Number.isFinite(since)) return json({ error: "invalid_since" }, 400);
        const minNotional = Number(url.searchParams.get("min_notional_usd") || "500000");
        const startOffset = Number(url.searchParams.get("offset") || "0");
        if (!Number.isInteger(startOffset) || startOffset < 0 || startOffset > 1000000) return json({ error: "invalid_offset" }, 400);
        const first = await getPage("closed", startOffset);
        let rows = Array.isArray(first.body.data) ? first.body.data : [];
        let pagination = first.body.pagination || {};
        let rate = first.rate, pages = 1, nextOffset = startOffset + 50;
        // Two pages/hour maximum: 48 calls/day, preserving a 60-call daily reserve
        // alongside the existing two-page/15m open-position scan.
        if (pagination.hasMore) {
          await pause(1200);
          const second = await getPage("closed", startOffset + 50);
          rows = rows.concat(Array.isArray(second.body.data) ? second.body.data : []);
          pagination = second.body.pagination || pagination;
          rate = second.rate; pages++; nextOffset = startOffset + 100;
        }
        const asOf = new Date().toISOString();
        const eligible = rows.filter(p => {
          const exchange = String(p.source || "").toLowerCase();
          const symbol = String(p.symbol || "").toUpperCase();
          const side = String(p.side || "").toUpperCase();
          const closeTime = Number(p.closeTime || p.sortDate || 0);
          const refPrice = Number(p.closePrice || p.entryPrice || p.markPrice || 0);
          const notional = Math.abs(Number(p.size || 0) * refPrice);
          return exchanges.includes(exchange) && (symbol === "SOL" || symbol === "SOLUSDT") &&
            (side === "LONG" || side === "SHORT") && Number.isFinite(closeTime) && closeTime > since &&
            Number.isFinite(notional) && notional > minNotional && p.isOpen === false;
        }).map(p => ({
          exchange: String(p.source).toLowerCase(), account_id: String(p.topTraderId || ""),
          account_key: String(p.source).toLowerCase() + ":" + String(p.topTraderId || ""),
          account_name: p.traderName || null, trader_url: p.traderUrl || null, symbol: "SOLUSDT",
          position_side: String(p.side).toUpperCase(), position_size: Number(p.size),
          entry_price: p.entryPrice == null ? null : Number(p.entryPrice),
          close_price: p.closePrice == null ? null : Number(p.closePrice),
          leverage: p.leverage == null ? null : Number(p.leverage),
          realized_pnl: p.pnl == null ? null : Number(p.pnl), roi: p.roi == null ? null : Number(p.roi),
          notional_usd: Math.abs(Number(p.size || 0) * Number(p.closePrice || p.entryPrice || p.markPrice || 0)),
          opened_at: p.openTime == null ? null : new Date(Number(p.openTime)).toISOString(),
          closed_at: new Date(Number(p.closeTime || p.sortDate)).toISOString(),
          raw_position: p
        }));
        const oldest = rows.length ? Math.min(...rows.map(p => Number(p.closeTime || p.sortDate || 0)).filter(Number.isFinite)) : null;
        const oldestRelevant = oldest !== null && oldest > since;
        return json({ as_of: asOf, source: "traderspy", symbol: "SOLUSDT", since: new Date(since).toISOString(),
          min_notional_usd_exclusive: minNotional, exchanges, positions: eligible,
          pagination: { pages_requested: pages, upstream_total: pagination.total ?? null, has_more: Boolean(pagination.hasMore),
            oldest_returned_close_time: oldest ? new Date(oldest).toISOString() : null,
            possible_gap: Boolean(pagination.hasMore && oldestRelevant), next_offset: nextOffset },
          api_rate_limit: rate, record_type: "closed_position_record_not_individual_fills" });
      }
      return json({ error: "not_found" }, 404);
    } catch (error) {
      const message = String(error.message || error);
      const quota = /upstream 429|daily_limit_reached/i.test(message);
      return json({ error: quota ? "traderspy_quota_exhausted" : "upstream_failure", message,
        source_status: quota ? "quota_exhausted" : "failed" }, quota ? 429 : 502);
    }
  }
};