# Sol_test

本仓库用于验证 Binance 与 OKX 官方 MCP 服务能否在 GitHub Actions 环境中完成连接、协议握手和公开市场数据调用。

## MCP 可用性测试

工作流：**.github/workflows/exchange-mcp-healthcheck.yml**

脚本：**scripts/check_exchange_mcps.py**

每次向 **main** 推送相关文件时自动触发，也支持 GitHub Actions 页面中的手动触发。不会创建或使用其他分支。

### 测试项目

- MCP initialize 握手
- tools/list 工具发现
- SOL 永续最新行情
- SOL 15 分钟 K 线
- SOL 永续持仓量（OI）
- SOL 永续资金费率
- 每次调用的响应延迟与返回数据是否为空

### 两个 MCP 服务的运行方式

- Binance：官方远程 MCP，https://agent.binance.com/mcp/agentic
- OKX：在 Actions runner 中启动官方 @okx_ai/okx-trade-mcp，仅加载 market 模块，通过 STDIO 传输 MCP 消息。

### 安全边界

仅调用公开行情工具，不需要 API Key，不启用账户、交易或提币模块，不会发送订单。

### 查看结果

在 GitHub 仓库的 Actions → Exchange MCP availability check 查看运行状态；每次运行还会上传 exchange-mcp-healthcheck 报告 artifact。作业摘要会显示各项检查结果和延迟。
