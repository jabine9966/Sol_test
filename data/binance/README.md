# Binance data exchange contract

This directory is the GitHub handoff location for the Binance SOLUSDT USD-M perpetual data collector.

## Responsibilities

- The QwenPaw collector writes only validated, current snapshots here.
- The GitHub Actions analysis pipeline reads these snapshots.
- Do not put API keys, access tokens, account credentials, or private configuration in this directory.
- Do not modify Python source, strategy rules, signal lifecycle, probability statistics, workflows, or README report generation from the collector.

## File layout

The collector must atomically replace the files under `latest/` on each successful collection cycle:

- `latest/manifest.json`
- `latest/klines.json`
- `latest/open_interest.json`
- `latest/taker_flow.json`
- `latest/top_trader_accounts.json`
- `latest/top_trader_positions.json`
- `latest/orderbook.json`
- `latest/mark_premium_funding.json`

Use UTF-8 JSON. All timestamps must be UTC ISO-8601 with a trailing `Z`, and preserve the original exchange timestamp in milliseconds where available. Prices and quantities must be numeric values, not formatted strings. Include source endpoint, symbol, collection time, event/data time, and status for every dataset.

## Collection and analytical intervals

- Minimum candle / historical-statistics interval: 5m.
- Kline intervals: 5m, 15m, 30m, 1h, 2h, 4h.
- Historical OI and taker-flow statistics: collect 5m observations where the Binance endpoint supports them; retain the native period and source timestamps.
- Top-trader account and position long/short ratios: collect the native 5m period where supported. Do not label these as individually identified whale positions.
- Order book: collect a depth snapshot at least once per 5-minute cycle; include update/event timestamp and requested depth. A snapshot is not a historical order-book reconstruction.
- Mark/index/premium and funding: retain native exchange timestamps and funding interval; do not fabricate 5-minute funding observations.
- Derived 15m, 2h, 4h, and 8h changes / CVD are calculated by the analysis pipeline from timestamped observations, not invented by the collector.

## Freshness and completeness

The manifest must contain `status`, `symbol`, `collected_at`, `data_through`, `timeframes`, `files`, and per-dataset status / event timestamps. Mark failed, stale, missing, or partial datasets explicitly. Never publish a success manifest for partial data. Write to temporary filenames first, validate all files, then atomically replace the previous latest snapshot and manifest last.

## Retention and repository size

- GitHub stores only the latest validated snapshot set in `latest/`; overwrite these files on each successful upload.
- Do not commit 5-minute historical append-only files or daily raw archives to GitHub.
- Keep a rolling maximum of 8 days of raw observations on the collection server and/or in the configured historical database (Supabase). Delete observations older than 8 days from that rolling raw-data store.
- Keep only the history required by the existing signal-validation and probability-statistics rules in their designated persistent storage. Do not apply the 8-day raw-data retention limit to signal records, trade outcomes, or probability statistics.
- If the collector cannot persist the 8-day history outside GitHub, stop and report the limitation rather than silently creating an unbounded Git repository.

## Commit policy

- Upload only after all required datasets pass validation.
- Prefer one commit per successful 15-minute report cycle, not one commit per 5-minute poll. If the latest snapshot is unchanged, do not commit.
- Commit only this data handoff directory; never force-push and never create branches. Target `main`.
