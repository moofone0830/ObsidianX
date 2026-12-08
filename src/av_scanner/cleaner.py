"""不需要／垃圾檔案偵測與手動清理模組。"""

from __future__ import annotations

import os
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from av_scanner.models import JunkDeleteResult, JunkFileItem, JunkScanSummary

JunkProgressCallback = Callable[[int, str], None]

# 依副檔名或檔名特徵辨識的垃圾／暫存檔案規則
_JUNK_EXTENSIONS: dict[str, tuple[str, str]] = {
    ".tmp": ("暫存檔", "暫存檔案 (.tmp)"),
    ".temp": ("暫存檔", "暫存檔案 (.temp)"),
    ".bak": ("備份與舊檔", "備份殘留檔 (.bak)"),
    ".old": ("備份與舊檔", "舊版本殘留檔 (.old)"),
    ".orig": ("備份與舊檔", "合併／更新殘留檔 (.orig)"),
    ".log": ("系統與軟體日誌", "日誌檔 (.log)"),
    ".dmp": ("錯誤傾印檔", "程式當機傾印檔 (.dmp)"),
    ".pyc": ("開發快取", "Python 編譯快取 (.pyc)"),
    ".pyo": ("開發快取", "Python 編譯快取 (.pyo)"),
}

_JUNK_CACHE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def format_size(size_bytes: int) -> str:
    """將位元組數格式化為易讀單位。"""
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.2f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{size_bytes} B"


def get_system_junk_targets() -> list[Path]:
    """取得本機常見系統暫存與快取目錄清單（自動去重並過濾不存在的路徑）。"""
    candidates: list[Path] = [Path(tempfile.gettempdir())]

    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "Temp")
            candidates.append(
                Path(local_app) / "Microsoft" / "Windows" / "Explorer"
            )
        win_dir = os.environ.get("SystemRoot", r"C:\Windows")
        candidates.append(Path(win_dir) / "Temp")

    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        try:
            resolved = str(path.resolve()).lower()
        except OSError:
            continue
        if resolved not in seen and path.is_dir():
            seen.add(resolved)
            unique.append(path)
    return unique


class JunkCleaner:
    """偵測不需要的暫存與垃圾檔案，並提供安全的手動刪除功能。"""

    def _classify_file(
        self, file_path: Path, is_temp_root: bool
    ) -> tuple[str, str] | None:
        name_lower = file_path.name.lower()
        suffix_lower = file_path.suffix.lower()
        parts_lower = {p.lower() for p in file_path.parts}

        # 1. Windows 縮圖快取資料庫
        if name_lower == "thumbs.db" or (
            name_lower.startswith("thumbcache_") and suffix_lower == ".db"
        ):
            return ("縮圖快取", "系統縮圖快取檔")

        # 2. Office 暫存鎖定檔
        if name_lower.startswith("~$"):
            return ("暫存檔", "Office 暫存殘留檔 (~$)")

        # 3. 開發工具快取目錄內的檔案
        for cache_dir in _JUNK_CACHE_DIRS:
            if cache_dir.lower() in parts_lower:
                return ("開發快取", f"{cache_dir} 快取內容")

        # 4. 明確的垃圾副檔名
        if suffix_lower in _JUNK_EXTENSIONS:
            return _JUNK_EXTENSIONS[suffix_lower]

        # 5. 若位於系統暫存目錄（Temp）內，其餘檔案亦可視為暫存垃圾（排除 Explorer 縮圖目錄）
        if is_temp_root and "explorer" not in parts_lower:
            return ("系統暫存目錄", "位於系統暫存目錄內")

        return None

    def scan_targets(
        self,
        targets: list[Path | str] | None = None,
        system_mode: bool = False,
        progress_cb: JunkProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> JunkScanSummary:
        """掃描指定目標或系統暫存目錄，整理出垃圾檔案清單（不自動刪除）。"""
        start = time.perf_counter()
        if targets is None:
            resolved_targets = get_system_junk_targets()
            system_mode = True
        else:
            resolved_targets = [Path(t) for t in targets]

        valid_targets = [p for p in resolved_targets if p.exists()]
        if not valid_targets:
            raise FileNotFoundError("找不到任何有效的垃圾掃描目標")

        summary = JunkScanSummary(targets=[str(t) for t in valid_targets])
        seen_files = 0
        seen_paths: set[str] = set()

        for root in valid_targets:
            is_temp_root = system_mode or (root.name.lower() == "temp")
            walker = (
                [(str(root.parent), [], [root.name])]
                if root.is_file()
                else os.walk(root, followlinks=False, onerror=lambda _err: None)
            )
            for dirpath, _, filenames in walker:
                if cancel_event is not None and cancel_event.is_set():
                    summary.cancelled = True
                    break
                for fname in filenames:
                    if cancel_event is not None and cancel_event.is_set():
                        summary.cancelled = True
                        break
                    file_path = Path(dirpath) / fname
                    seen_files += 1
                    if progress_cb is not None:
                        progress_cb(seen_files, str(file_path))

                    try:
                        key = str(file_path.resolve()).lower()
                    except OSError:
                        continue
                    if key in seen_paths:
                        continue

                    classification = self._classify_file(file_path, is_temp_root)
                    if classification is None:
                        continue

                    try:
                        stat = file_path.stat()
                    except OSError as exc:
                        summary.errors.append({"path": str(file_path), "error": str(exc)})
                        continue

                    seen_paths.add(key)
                    category, reason = classification
                    mtime = datetime.fromtimestamp(
                        stat.st_mtime, tz=timezone.utc
                    ).isoformat()
                    summary.items.append(
                        JunkFileItem(
                            path=str(file_path),
                            category=category,
                            reason=reason,
                            size_bytes=stat.st_size,
                            modified_at=mtime,
                        )
                    )
                    summary.total_junk_files += 1
                    summary.total_size_bytes += stat.st_size

            if summary.cancelled:
                break

        # 依檔案大小由大到小排序，方便使用者優先清理佔空間項目
        summary.items.sort(key=lambda item: item.size_bytes, reverse=True)
        summary.duration_seconds = time.perf_counter() - start
        return summary

    def delete_items(self, paths: list[Path | str]) -> JunkDeleteResult:
        """手動刪除使用者勾選的垃圾檔案清單，並回報釋放空間與失敗項目。"""
        result = JunkDeleteResult(requested_count=len(paths))
        for raw_path in paths:
            file_path = Path(raw_path)
            if not file_path.exists():
                result.failed.append(
                    {"path": str(file_path), "error": "檔案不存在或已被移除"}
                )
                continue
            try:
                size_bytes = file_path.stat().st_size
                file_path.unlink()
                result.deleted_count += 1
                result.freed_bytes += size_bytes
                # 若上層為開發快取資料夾且已清空，順手移除空目錄
                parent = file_path.parent
                if parent.name in _JUNK_CACHE_DIRS:
                    try:
                        if not any(parent.iterdir()):
                            parent.rmdir()
                    except OSError:
                        pass
            except OSError as exc:
                result.failed.append({"path": str(file_path), "error": str(exc)})
        return result
