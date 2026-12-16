# 数据接入契约

GitHub Actions 运行环境不能直接调用当前 ChatGPT 会话中的 Binance、TraderSpy 或 Sperax MCP 工具。生产运行必须配置可从服务器访问的 HTTP 数据网关；本项目不把 MCP 对话结果伪装成服务器数据。

## 市场数据网关

配置 GitHub Actions secrets：
- `MARKET_DATA_GATEWAY_URL`：HTTPS 网关根地址
- `MARKET_DATA_GATEWAY_TOKEN`：Bearer token

网关需提供 `GET /v1/sol/perpetual/snapshot?symbol=SOLUSDT&timeframes=5m,15m,30m,1h,2h,4h`，返回 JSON 对象，至少包含：
- `as_of`: ISO-8601 UTC 时间
- `candles`: 按 timeframe 分组的 OHLCV 数组
- `open_interest`: 5m/15m/30m/1h/2h/4h/8h 的当前值与窗口变化
- `taker_flow`: 主动买量、主动卖量、delta、CVD及统计窗口
- `market_structure`: 账户多空比、头部交易者账户/持仓比
- `funding`: 当前费率及下一结算时间
- `liquidations`: 多空爆仓金额（若数据源支持）
- `source_status`: 每个数据源的更新时间、状态和错误

## 巨鲸数据网关

配置 `WHALE_DATA_GATEWAY_URL` 和 `WHALE_DATA_GATEWAY_TOKEN`。提供 `GET /v1/sol/perpetual/whales?min_notional_usd=500000&exchanges=binance,hyperliquid,bybit,okx&windows=15m,2h,4h,8h`。每条仓位必须包含交易所、稳定账户标识、方向、名义价值、数量、标记价格和采样时间。筛选门槛为严格大于 500,000 USD，多空独立统计。

网关必须在服务端遵守各数据商的 API 权限、速率限制和服务条款。不得将 API 密钥写入仓库。

## Supabase

使用 `SUPABASE_URL` 与 `SUPABASE_SERVICE_ROLE_KEY` 两个 GitHub Actions secrets。Service Role Key 仅能作为 Actions secret 使用，禁止写入前端、README、日志或代码。现有 public 表启用了 RLS；服务端写入使用受保护的 service role 凭据。
