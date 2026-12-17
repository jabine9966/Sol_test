# Binance SOLUSDT collector

Standalone Linux collector for Binance USD-M Futures. QwenPaw only needs to clone the repository, configure Git access, install, run a manual test, and then enable the schedule.

## Scope
- Collects SOLUSDT USD-M public market data, including Binance global-account and Top Trader long/short ratios.
- Writes latest snapshots to `data/binance/latest/`.
- Keeps a rolling maximum of 8 days of local JSONL history under `var/history/` (not committed).
- Does not generate trading signals, edit strategies, or change GitHub Actions.
- Collects and publishes the latest snapshot set to `main` every 5 minutes, completing before the light-server GitHub Actions trigger (Beijing time 04/19/34/49). One commit per successful cycle.

## Requirements
- Linux, Python 3.10+
- Git clone with permission to push to `main`
- Network access to `https://fapi.binance.com`

## Install and test
```bash
cd tools/binance_collector
cp .env.example .env
# Edit REPO_DIR in .env to the absolute path of the Sol_test clone.
bash install.sh
bash run_once.sh
```
The collector uses public endpoints; no Binance API key is required. Never commit `.env`.

After a successful manual collection, test GitHub upload:
```bash
bash run_and_upload.sh
```
Git push authentication must already be configured securely (prefer SSH deploy key or OS credential helper). Never place tokens in a URL, command history, or repository file.

## Schedule
After manual collection and upload both succeed:
```bash
bash setup_scheduler.sh
```
This installs one cron task every 5 minutes. Collection and GitHub publication both happen every 5 minutes, completing well before the light-server trigger at Beijing-time 04/19/34/49. It does not change the separate light-server trigger. Set the Linux host timezone to Asia/Shanghai if the schedule is expected to align with Beijing time.

## Data retention
- GitHub: latest snapshot set only; files are replaced on each successful collection.
- Local `var/history`: rolling 8 days; older rows are pruned after successful collection.
- No historical JSONL archive is committed.
- GitHub Actions reads the latest snapshot set, filters unfinished candles, upserts the supplied candle history and calculated derivative windows to Supabase, and generates the README report. It does not read QwenPaw's private local JSONL history.

## Endpoint caveats
Binance endpoints have different native periods and history limits. Returned timestamps and native periods are preserved; 5-minute values are not fabricated. Global long/short account ratio is the all-account aggregate; Top Trader endpoints are separate aggregate account/position ratios, not individual whale trades. Order book is a point-in-time depth snapshot, not a reconstructed historical order book.

The manifest is `completed` only when all eight dataset groups succeed. Partial collection exits non-zero, so the upload script is not run and the last published GitHub snapshot remains intact.