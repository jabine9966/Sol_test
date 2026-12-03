"""Manual CLI entry point. No scheduler or automation is configured."""
from __future__ import annotations
import argparse
from pathlib import Path
from datetime import datetime, timezone
from .collector import OKXCollector
from .config import TIMEFRAMES, TEMP_DATA_DIR, SIGNAL_STATE_DIR
from .history import append_derivatives_sample, summarize_derivative_windows
from .derivative_windows import build_derivative_windows
from .indicators import timeframe_summary
from .indicator_engine import build_indicator_snapshot
from .quality import validate_snapshot
from .report import write_report
from .storage import cleanup_temp_files, ensure_dirs, read_json, write_json_atomic
from .plugins.manager import PluginManager
from .signals import SignalLedger
from .monitor import SignalMonitor
from .statistics import calculate_statistics, save_statistics


def run(refresh: bool = False) -> int:
    ensure_dirs()
    cleanup = cleanup_temp_files()
    collector = OKXCollector()
    try:
        snapshot = collector.collect_snapshot(refresh=refresh)
        quality = validate_snapshot(snapshot)
        if not quality["ok"]:
            raise RuntimeError("Data validation failed: " + "; ".join(quality["errors"]))
        indicator_series = {tf: build_indicator_snapshot(snapshot["candles"].get(tf, [])) for tf in TIMEFRAMES}
        summaries = {tf: timeframe_summary(snapshot["candles"].get(tf, []), indicator_series[tf]) for tf in TIMEFRAMES}
        # Compare the latest closed-bar readings with the previous successful run.
        indicator_state_path = SIGNAL_STATE_DIR / "indicator_tracking.json"
        previous_indicator_state = read_json(indicator_state_path, default={})
        indicator_diagnostics = {}
        for tf in ("15m", "30m"):
            item = indicator_series.get(tf, {})
            latest = item.get("latest", {})
            timestamps = item.get("timestamps", [])
            candle_ts = int(timestamps[-1]) if timestamps else None
            candle_end_ms = candle_ts + {"15m": 900000, "30m": 1800000}[tf] if candle_ts is not None else None
            previous_tf = (previous_indicator_state or {}).get(tf, {})
            values = {"rsi14": latest.get("rsi14"), "ma30": latest.get("ma30"), "ema10": latest.get("ema10")}
            changes = {}
            for key, value in values.items():
                old_value = previous_tf.get(key)
                changes[key] = (float(value) - float(old_value)) if isinstance(value, (int, float)) and isinstance(old_value, (int, float)) else None
            indicator_diagnostics[tf] = {
                "candle_ts": candle_ts, "candle_end_ms": candle_end_ms,
                "values": values, "changes": changes,
                "previous_candle_ts": previous_tf.get("candle_ts"),
                "candle_advanced": candle_ts is not None and candle_ts != previous_tf.get("candle_ts"),
            }
        write_json_atomic(indicator_state_path, {
            tf: {"candle_ts": row["candle_ts"], **row["values"]}
            for tf, row in indicator_diagnostics.items()
        })
        derivative_history = append_derivatives_sample(snapshot)
        derivative_windows = build_derivative_windows(snapshot)
        legacy_windows = summarize_derivative_windows(derivative_history)
        for tf, row in derivative_windows.items():
            if tf in legacy_windows and legacy_windows[tf].get('funding_rate_change_abs') is not None:
                row['funding_rate_change_abs'] = legacy_windows[tf]['funding_rate_change_abs']

        # Load monitor callbacks first, then review old signals before scanning new ones.
        plugins = PluginManager()
        plugin_load_errors = plugins.load_from_directory(Path(__file__).resolve().parent / "strategies")
        ledger = SignalLedger()
        monitor_counts = SignalMonitor(ledger).process(
            snapshot["candles"]["5m"], entry_evaluators=plugins.entry_monitor_evaluators(),
            monitor_context={"derivatives": {key: snapshot.get(key, []) for key in ("funding_rate", "open_interest", "ticker")},
                            "indicator_series": indicator_series.get("5m", {})})

        shared_snapshot = {"candles": snapshot["candles"], "summaries": summaries,
                           "indicator_series": indicator_series,
                           "derivatives": {key: snapshot.get(key, []) for key in ("funding_rate", "open_interest", "ticker")}}
        new_signals, scan_errors = plugins.scan(shared_snapshot)
        registered, ignored = 0, 0
        for signal in new_signals:
            accepted, _reason = ledger.register(signal)
            if accepted:
                registered += 1
            else:
                ignored += 1
        current_states = []
        for plugin in plugins.list_enabled():
            meta = plugin.metadata
            plugin_signals = [sig for sig in new_signals if sig.strategy_id == meta.strategy_id]
            directions = sorted({sig.direction for sig in plugin_signals})
            direction_state = "多空同时触发" if len(directions) == 2 else (
                "多头信号" if directions == ["LONG"] else ("空头信号" if directions == ["SHORT"] else "暂无信号"))
            if any(err.get("strategy_id") == meta.strategy_id for err in scan_errors):
                direction_state = "策略扫描异常"
            current_states.append({"name": meta.name, "strategy_id": meta.strategy_id,
                                  "timeframe": meta.timeframe, "direction_state": direction_state})
        for err in plugin_load_errors:
            current_states.append({"name": err.get("file", "插件加载错误"),
                                  "timeframe": "—", "direction_state": "插件加载异常"})
        statistics = calculate_statistics(ledger.records, plugins.list_enabled())
        save_statistics(statistics)
        terminal_statuses = {"TP_HIT", "SL_HIT", "ENTRY_EXPIRED", "OUTCOME_EXPIRED", "DATA_UNAVAILABLE", "AMBIGUOUS"}
        name_map = {p.metadata.strategy_id: p.metadata.name for p in plugins.list_enabled()}
        active_signal_rows = [dict(record, name=name_map.get(record.get("strategy_id"), record.get("strategy_id")))
                              for record in ledger.records.values()
                              if record.get("status") not in terminal_statuses]
        active_signal_rows.sort(key=lambda row: int(row.get("signal_timestamp_ms", 0)), reverse=True)
        note = "采集、审查与基础统计完成"
        if quality["warnings"]:
            note += "；数据警告：" + "；".join(quality["warnings"])
        if plugin_load_errors or scan_errors:
            note += f"；策略插件错误 {len(plugin_load_errors)+len(scan_errors)} 项"
        note += f"；本次新登记信号 {registered}，重复/拒绝 {ignored}"
        write_json_atomic(TEMP_DATA_DIR / "latest_snapshot.json",
                         {"saved_at": datetime.now(timezone.utc).isoformat(), "snapshot": snapshot,
                          "summaries": summaries, "indicator_series": indicator_series,
                          "derivative_windows": derivative_windows, "quality": quality, "monitor_counts": monitor_counts,
                          "plugin_load_errors": plugin_load_errors, "scan_errors": scan_errors})
        status = {"ok": not (plugin_load_errors or scan_errors), "note": note}
        write_report(summaries, snapshot, strategy_stats=statistics, run_status=status,
                    derivatives_windows=derivative_windows, strategy_market_states=current_states,
                    indicator_diagnostics=indicator_diagnostics,
                    active_signals=active_signal_rows)
        print("README.md 已更新（本地工作区）")
        print(f"采集请求：{collector.stats.requests}；缓存命中：{collector.stats.cache_hits}；重试：{collector.stats.retries}")
        print(f"信号监测结果：{monitor_counts}；新登记：{registered}；重复/拒绝：{ignored}")
        print(f"临时文件清理：过期 {cleanup['expired_removed']} 个，残留临时文件 {cleanup['partial_removed']} 个")
        if quality["warnings"]:
            print("数据质量警告：" + "; ".join(quality["warnings"]))
        if plugin_load_errors or scan_errors:
            print("策略插件错误：" + str(plugin_load_errors + scan_errors))
        return 1 if plugin_load_errors or scan_errors else 0
    except Exception as exc:
        status = {"ok": False, "note": f"采集/分析未完成：{type(exc).__name__}: {exc}"}
        # Preserve already accumulated signal statistics even if market data is unavailable.
        try:
            existing_ledger = SignalLedger()
            existing_plugins = PluginManager()
            existing_plugins.load_from_directory(Path(__file__).resolve().parent / "strategies")
            existing_statistics = calculate_statistics(existing_ledger.records, existing_plugins.list_enabled())
        except Exception:
            existing_statistics = []
        # Fail-safe: never publish a normal-looking market summary from invalid data.
        write_report({}, {}, strategy_stats=existing_statistics, run_status=status)
        print(status["note"])
        print("README 已标记数据异常；本次不生成正常行情判断。")
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="SOL perpetual research system (manual run only)")
    parser.add_argument("--refresh", action="store_true", help="Force fresh API requests; bypass caches")
    parser.add_argument("--cleanup-only", action="store_true", help="Clean expired temporary files only")
    args = parser.parse_args()
    if args.cleanup_only:
        ensure_dirs()
        print(cleanup_temp_files())
        return
    raise SystemExit(run(refresh=args.refresh))
