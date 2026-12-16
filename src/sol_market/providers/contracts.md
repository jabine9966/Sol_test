# 数据接入契约

GitHub Actions 运行环境不能直接调用当前 ChatGPT 会话中的 Binance、TraderSpy 或 Sperax MCP 工具。生产运行必须配置可从服务器访问的 HTTPS 数据网关；本项目不把 MCP 对话结果伪装成服务器数据。

## 市场数据网关

配置 GitHub Actions secrets：
- `MARKET_DATA_GATEWAY_URL`：HTTPS 网关根地址
- `MARKET_DATA_GATEWAY_TOKEN`：Bearer token

提供：
`GET /v1/sol/perpetual/snapshot?symbol=SOLUSDT&timeframes=5m,15m,30m,1h,2h,4h`

顶层 JSON：
- `as_of`：带时区的 ISO-8601 UTC 采集时间
- `candles`：按 timeframe 分组的 OHLCV 数组，timeframe为5m/15m/30m/1h/2h/4h。每根K线含open_time、close_time、open、high、low、close，及可选volume、quote_volume、trade_count；只提供已收盘K线。
- `open_interest`：数组；每条含source、exchange、symbol、interval、captured_at、oi_contracts、oi_usd、oi_change、oi_change_pct、metadata。interval支持5m/15m/30m/1h/2h/4h/8h。
- `taker_flow`：数组；每条含source、exchange、symbol、interval、captured_at、taker_buy_volume、taker_sell_volume、volume_delta、cvd_value、可选cvd_baseline、metadata。
- `market_structure`：数组；每条含source、exchange、symbol、structure_type、trader_group、interval、captured_at、long_ratio、short_ratio、long_short_ratio、metadata。
- `funding`：数组；每条含source、exchange、symbol、captured_at、funding_rate、可选next_funding_time、可选interval、metadata。
- `liquidations`：数组；每条含source、exchange、symbol、interval、captured_at、long_liquidation_usd、short_liquidation_usd、可选total_liquidation_usd、metadata。
- `source_status`：对象；每个数据源至少给出status（ok/healthy/success等）及可选updated_at、error。error/failed/stale/blocked/unavailable会使采集失败。

示意结构（数值仅为格式示例，不代表真实行情）：

```json
{
  "as_of": "2026-01-01T00:00:00Z",
  "candles": {
    "15m": [{
      "open_time": "2026-01-01T00:00:00Z",
      "close_time": "2026-01-01T00:15:00Z",
      "open": 100,
      "high": 101,
      "low": 99,
      "close": 100.5,
      "volume": 1234
    }]
  },
  "open_interest": [{
    "source": "binance",
    "exchange": "binance",
    "interval": "15m",
    "captured_at": "2026-01-01T00:15:00Z",
    "oi_usd": 1000000
  }],
  "taker_flow": [],
  "market_structure": [],
  "funding": [],
  "liquidations": [],
  "source_status": {"binance": {"status": "ok"}}
}
```

## 巨鲸数据网关

配置 `WHALE_DATA_GATEWAY_URL` 和 `WHALE_DATA_GATEWAY_TOKEN`。提供：
`GET /v1/sol/perpetual/whales?min_notional_usd=500000&exchanges=binance,hyperliquid,bybit,okx&windows=15m,2h,4h,8h`

顶层JSON包含带时区的 `as_of` 和 `positions` 数组。每条仓位包含：
- source、exchange、account_key（稳定且可重复识别的账户标识）
- symbol、position_side（LONG或SHORT）
- notional_usd（严格大于500000才入库）
- captured_at（带时区）
- 可选account_label、position_size、mark_price、leverage、unrealized_pnl、metadata

同一账户的多空仓位分别记录。交易所限定为Binance、Hyperliquid、Bybit、OKX。稳定账户标识应避免存储不必要的个人信息。

## 数据库写入和幂等

服务端使用 `SUPABASE_URL` 与 `SUPABASE_SERVICE_ROLE_KEY` 两个 GitHub Actions secrets。Service Role Key仅能作为Actions secret使用，禁止写入前端、README、日志或代码。

项目使用现有唯一约束执行PostgREST upsert：
- K线：source/exchange/symbol/timeframe/open_time
- OI、taker flow、爆仓：source/exchange/symbol/interval/captured_at
- 市场结构：source/exchange/symbol/structure_type/trader_group/interval/captured_at
- 资金费率：source/exchange/symbol/captured_at
- 巨鲸账户：source/exchange/account_key
- 巨鲸仓位：whale_account_id/symbol/position_side/captured_at

网关和采集器必须遵守数据商API权限、速率限制和服务条款。项目客户端对上游请求默认至少间隔1秒，遇到429/5xx按Retry-After和有上限的退避策略重试；Supabase写入分批执行。采集状态写入data_ingestion_runs，失败状态必须记录错误摘要，不得将部分失败标记为成功。
