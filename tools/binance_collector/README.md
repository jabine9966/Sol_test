# Binance SOLUSDT collector

A standalone Linux collector for Binance USD-M Futures. QwenPaw only needs to clone this repository, configure Git credentials, run `./install.sh`, then use `./run_once.sh` for diagnostics and `./setup_scheduler.sh` after validation.

## Scope
- Collects SOLUSDT USD-M public market data.
- Writes latest validated snapshots to `data/binance/latest/`.
- Keeps a rolling 8-day local JSONL history under `var/history/` (not committed).
- Does not generate trading signals, edit strategies, or change GitHub Actions.
- Uploads only latest snapshots, never the local history.

## Requirements
- Linux, Python 3.10+
- Git clone with permission to push to `main`
- Network access to `https://fapi.binance.com`

## Install and test
```bash
cd tools/binance_collector
./install.sh
cp .env.example .env
./run_once.sh
```
The collector uses public endpoints; no Binance API key is required. Configure `REPO_DIR` in `.env` to the absolute path of the cloned Sol_test repository. Never commit `.env`.

## Schedule
`./setup_scheduler.sh` installs a user crontab entry every 5 minutes. It does not change the separate light-server GitHub Actions trigger. The collector runs on minute 00,05,...55 (Asia/Shanghai system timezone recommended). Ensure the host timezone is Asia/Shanghai or set `TZ=Asia/Shanghai` in cron.

## Data retention
- GitHub: latest snapshot files only.
- Local `var/history`: rolling 8 days; old JSONL rows are pruned after each successful run.
- No unlimited history commits.
- This collector does not upload history to Supabase. A later analysis pipeline can ingest the local history or snapshots into the designated historical store.

## Important
Binance data endpoints have different native periods and retention windows. The collector preserves returned timestamps and period labels; it never fabricates 5-minute values. An endpoint returning no data or a non-200 response is marked failed. Manifest is `completed` only if all required collectors succeed.
