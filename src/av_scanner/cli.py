"""輕量 CLI 防毒掃描器，適合排程與自動化腳本整合。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from av_scanner.cleaner import JunkCleaner, format_size
from av_scanner.engine import ScannerEngine
from av_scanner.monitor import SystemMonitor, format_net_speed
from av_scanner.quarantine import QuarantineManager


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="av-scan",
        description="輕量級防毒掃描器（支援 YARA 特徵碼、SHA-256 雜湊比對與隔離區管理）",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # scan 子命令
    scan_parser = subparsers.add_parser("scan", help="掃描指定檔案或資料夾")
    scan_parser.add_argument("target", help="待掃描的檔案或資料夾路徑")
    scan_parser.add_argument(
        "--no-recursive",
        action="store_true",
        help="不遞迴掃描子資料夾",
    )
    scan_parser.add_argument(
        "--rules-dir",
        type=Path,
        default=None,
        help="自訂規則目錄（含 .yar/.yara 與 hashes.json）",
    )
    scan_parser.add_argument(
        "--quarantine",
        action="store_true",
        help="自動將偵測到的威脅檔案移入隔離區",
    )
    scan_parser.add_argument(
        "--quarantine-dir",
        type=Path,
        default=None,
        help="自訂隔離區目錄",
    )
    scan_parser.add_argument(
        "--whitelist-hash",
        action="append",
        default=[],
        help="略過的 SHA-256 雜湊（可重複指定）",
    )
    scan_parser.add_argument(
        "--whitelist-path",
        action="append",
        default=[],
        help="略過的檔案路徑（可重複指定）",
    )
    scan_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="以 JSON 格式輸出掃描報告",
    )
    scan_parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="將 JSON 報告寫入指定檔案",
    )

    # quarantine 子命令
    quar_parser = subparsers.add_parser("quarantine", help="管理隔離區檔案")
    quar_parser.add_argument(
        "--quarantine-dir",
        type=Path,
        default=None,
        help="自訂隔離區目錄",
    )
    quar_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="以 JSON 格式輸出",
    )
    quar_sub = quar_parser.add_subparsers(dest="quar_action", required=True)
    quar_sub.add_parser("list", help="列出所有隔離項目")

    restore_p = quar_sub.add_parser("restore", help="還原隔離項目至原路徑")
    restore_p.add_argument("item_id", help="隔離項目 ID")
    restore_p.add_argument("--overwrite", action="store_true", help="覆蓋已存在的檔案")

    delete_p = quar_sub.add_parser("delete", help="永久刪除隔離項目")
    delete_p.add_argument("item_id", help="隔離項目 ID")

    # info 子命令
    info_parser = subparsers.add_parser("info", help="顯示載入的規則庫資訊")
    info_parser.add_argument(
        "--rules-dir",
        type=Path,
        default=None,
        help="自訂規則目錄",
    )
    info_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="以 JSON 格式輸出",
    )

    # clean 子命令
    clean_parser = subparsers.add_parser(
        "clean", help="偵測不需要／垃圾檔案並提供手動清理"
    )
    clean_parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="指定掃描資料夾（留空則掃描系統暫存與快取目錄）",
    )
    clean_parser.add_argument(
        "--delete",
        action="store_true",
        help="執行刪除（未加此旗標前僅做預覽整理）",
    )
    clean_parser.add_argument(
        "--yes",
        action="store_true",
        help="搭配 --delete 跳過互動確認提示",
    )
    clean_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="以 JSON 格式輸出",
    )

    # perf 子命令
    perf_parser = subparsers.add_parser(
        "perf", help="顯示即時 CPU / GPU / RAM / 網路速度與電源資訊"
    )
    perf_parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="以 JSON 格式輸出",
    )

    return parser


def _handle_scan(args: argparse.Namespace) -> int:
    try:
        engine = ScannerEngine(
            rules_dir=args.rules_dir,
            whitelist_hashes=set(args.whitelist_hash),
            whitelist_paths=set(args.whitelist_path),
        )
        summary = engine.scan_path(
            args.target,
            recursive=not args.no_recursive,
        )
    except Exception as exc:
        if args.json_output:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    quarantined_records: list[dict] = []
    if args.quarantine and summary.findings:
        qm = QuarantineManager(args.quarantine_dir)
        for finding in summary.findings:
            threat_names = ", ".join(m.rule_name for m in finding.matches)
            try:
                item = qm.quarantine_file(finding.path, threat_name=threat_names)
                quarantined_records.append(item.to_dict())
            except OSError as exc:
                summary.errors.append(
                    {"path": finding.path, "error": f"隔離失敗: {exc}"}
                )
                summary.error_count += 1

    payload = summary.to_dict()
    if quarantined_records:
        payload["quarantined"] = quarantined_records

    if args.output:
        args.output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if args.json_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"掃描目標: {summary.target}")
        print(
            f"總計檔案: {summary.total_files} | 已掃描: {summary.scanned_files} "
            f"| 略過: {summary.skipped_files} | 錯誤: {summary.error_count} "
            f"| 耗時: {summary.duration_seconds:.2f}s"
        )
        if summary.findings:
            print(f"\n[!] 發現 {summary.infected_files} 個威脅檔案：")
            for finding in summary.findings:
                rules_str = ", ".join(
                    f"{m.rule_name} ({m.source}/{m.severity})" for m in finding.matches
                )
                print(f"  - {finding.path}\n    命中: {rules_str}")
            if quarantined_records:
                print(f"\n已自動隔離 {len(quarantined_records)} 個檔案。")
        else:
            print("\n[OK] 未發現威脅。")

    return 1 if summary.infected_files > 0 else 0


def _handle_quarantine(args: argparse.Namespace) -> int:
    qm = QuarantineManager(args.quarantine_dir)
    try:
        if args.quar_action == "list":
            items = [item.to_dict() for item in qm.list_items()]
            if args.json_output:
                print(json.dumps({"items": items}, ensure_ascii=False, indent=2))
            else:
                if not items:
                    print("隔離區目前為空。")
                else:
                    for item in items:
                        print(
                            f"[{item['item_id']}] {item['threat_name']} -> {item['original_path']}"
                        )
            return 0

        if args.quar_action == "restore":
            dest = qm.restore_item(args.item_id, overwrite=args.overwrite)
            if args.json_output:
                print(json.dumps({"restored_to": str(dest)}, ensure_ascii=False))
            else:
                print(f"已還原至: {dest}")
            return 0

        if args.quar_action == "delete":
            qm.delete_item(args.item_id)
            if args.json_output:
                print(json.dumps({"deleted": args.item_id}, ensure_ascii=False))
            else:
                print(f"已永久刪除隔離項目: {args.item_id}")
            return 0
    except Exception as exc:
        if args.json_output:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    return 2


def _handle_info(args: argparse.Namespace) -> int:
    try:
        engine = ScannerEngine(rules_dir=args.rules_dir)
    except Exception as exc:
        if args.json_output:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    info = {
        "rules_dir": str(engine.rules_dir),
        "yara_rule_files": engine.yara_rule_files,
        "sha256_blacklist_count": len(engine.hash_db),
    }
    if args.json_output:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print(f"規則目錄: {info['rules_dir']}")
        print(f"YARA 規則檔: {', '.join(info['yara_rule_files']) or '無'}")
        print(f"SHA-256 黑名單筆數: {info['sha256_blacklist_count']}")
    return 0


def _handle_clean(args: argparse.Namespace) -> int:
    cleaner = JunkCleaner()
    targets = [args.target] if args.target else None
    try:
        summary = cleaner.scan_targets(targets=targets)
    except Exception as exc:
        if args.json_output:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    payload = summary.to_dict()

    if args.delete and summary.items:
        should_delete = args.yes
        if not should_delete:
            answer = input(
                f"確定要刪除 {summary.total_junk_files} 個垃圾檔案"
                f"（預計釋放 {format_size(summary.total_size_bytes)}）嗎？[y/N]: "
            ).strip().lower()
            should_delete = answer in {"y", "yes"}

        if should_delete:
            del_res = cleaner.delete_items([item.path for item in summary.items])
            payload["deleted"] = del_res.to_dict()

    if args.json_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"垃圾掃描目標: {', '.join(summary.targets)}")
        print(
            f"偵測到 {summary.total_junk_files} 個不需要／垃圾檔案，"
            f"合計 {format_size(summary.total_size_bytes)} "
            f"(耗時 {summary.duration_seconds:.2f}s)"
        )
        for cat, stats in summary.category_totals().items():
            print(f"  - [{cat}] {stats['count']} 個檔案 ({format_size(stats['size_bytes'])})")
        if "deleted" in payload:
            d = payload["deleted"]
            print(
                f"\n已手動刪除 {d['deleted_count']}/{d['requested_count']} 個檔案，"
                f"釋放 {format_size(d['freed_bytes'])}。"
            )
    return 0


def _handle_perf(args: argparse.Namespace) -> int:
    import time

    mon = SystemMonitor()
    time.sleep(0.2)
    snap = mon.sample()
    if args.json_output:
        print(json.dumps(snap.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"電腦: {snap.hostname} ({snap.os_name})")
        print(
            f"CPU: {snap.cpu_percent:.1f}% ({snap.cpu_cores_physical}核{snap.cpu_cores_logical}緒)"
        )
        print(
            f"RAM: {snap.ram_used_gb:.1f}/{snap.ram_total_gb:.1f} GB ({snap.ram_percent:.1f}%)"
        )
        if snap.gpu.utilization_percent is not None:
            print(
                f"GPU: {snap.gpu.name} | 負載 {snap.gpu.utilization_percent:.0f}% "
                f"| 溫度 {snap.gpu.temperature_c}°C"
            )
        print(
            f"網路: ↓ {format_net_speed(snap.net_down_bps)} | ↑ {format_net_speed(snap.net_up_bps)}"
        )
        print(f"電源配置: {snap.active_power_scheme}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        return _handle_scan(args)
    if args.command == "quarantine":
        return _handle_quarantine(args)
    if args.command == "info":
        return _handle_info(args)
    if args.command == "clean":
        return _handle_clean(args)
    if args.command == "perf":
        return _handle_perf(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
