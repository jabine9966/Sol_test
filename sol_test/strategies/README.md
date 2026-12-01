# RSI Trend-Following Strategy V1.0

- RSI period: 14 (Wilder RSI)
- Strategy timeframes: separate plugins for 15m and 30m confirmed candles.
- Signals are four independent signal types:
  - RSI-L50: RSI crosses upward through 50 (previous <= 50, current > 50)
  - RSI-L70: RSI crosses upward through 70 (previous <= 70, current > 70)
  - RSI-S50: RSI crosses downward through 50 (previous >= 50, current < 50)
  - RSI-S30: RSI crosses downward through 30 (previous >= 30, current < 30)
- Signal benchmark: midpoint of the triggering candle's high and low: (high + low) / 2.
- LONG TP: benchmark * 1.012; LONG SL: benchmark * 0.975.
- SHORT TP: benchmark * 0.988; SHORT SL: benchmark * 1.025.
- Multiple levels crossed by one confirmed candle generate multiple separate signals.
- Signal candle timestamp is represented by its close time.
- The core signal ledger applies the existing 1-hour entry validity and 4-hour post-entry outcome window.
- Plugins perform no network calls, persistence, or order placement.
- Signal scanning and monitoring are research-only and do not place orders.
