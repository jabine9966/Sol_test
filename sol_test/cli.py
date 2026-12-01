"""Manual CLI entry point. No scheduler or automation is configured."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from .collector import OKXCollector
from .config import TIMEFRAMES, TEMP_DATA_DIR
from .history import append_derivatives_sample, summarize_derivative_windows
from .indicators import timeframe_summary
from .quality import validate_snapshot
from .report import write_report
from .storage import cleanup_temp_files, ensure_dirs, write_json_atomic


def run(refresh: bool = False) -> int:
    ensure_dirs()
    cleanup = cleanup_temp_files()
    collector = OKXCollector()
    try:
        snapshot = collector.collect_snapshot(refresh=refresh)
        quality = validate_snapshot(snapshot)
        if not quality["ok"]:
            raise RuntimeError("Data validation failed: " + "; ".join(quality["errors"]))
        summaries = {tf: timeframe_summary(snapshot["candles"].get(tf, [])) for tf in TIMEFRAMES}
        derivative_history = append_derivatives_sample(snapshot)
        derivative_windows = summarize_derivative_windows(derivative_history)
        write_json_atomic(TEMP_DATA_DIR / "latest_snapshot.json",
                         {"saved_at": datetime.now(timezone.utc).isoformat(), "snapshot": snapshot,
                          "summaries": summaries, "derivative_windows": derivative_windows,
                          "quality": quality})
        note = "采集与数据质量检查完成"
        if quality["warnings"]:
            note += "；" + "；".join(quality["warnings"])
        status = {"ok": True, "note": note}
        write_report(summaries, snapshot, strategy_stats=[], run_status=status,
                    derivatives_windows=derivative_windows)
        print("README.md 已更新（本地工作区）")
        print(f"采集请求：{collector.stats.requests}；缓存命中：{collector.stats.cache_hits}；重试：{collector.stats.retries}")
        print(f"临时文件清理：过期 {cleanup['expired_removed']} 个，残留临时文件 {cleanup['partial_removed']} 个")
        if quality["warnings"]:
            print("数据质量警告：" + "; ".join(quality["warnings"]))
        return 0
    except Exception as exc:
        status = {"ok": False, "note": f"采集/分析未完成：{type(exc).__name__}: {exc}"}
        # Fail-safe: never publish a normal-looking summary when required data is invalid.
        write_report({}, {}, strategy_stats=[], run_status=status)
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
