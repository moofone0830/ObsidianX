"""核心掃描引擎：結合 SHA-256 雜湊比對與 YARA 特徵碼偵測。"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import string
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Iterator

import yara

from av_scanner.models import FileScanResult, ScanSummary, ThreatMatch

ProgressCallback = Callable[[int, int, str], None]

DEFAULT_MAX_FILE_SIZE = 100 * 1024 * 1024  # 100 MB
CHUNK_SIZE = 65536


def get_all_drives() -> list[Path]:
    """取得目前系統所有可存取的磁碟機根目錄清單。"""
    if os.name != "nt":
        return [Path("/")]

    drives: list[Path] = []
    bitmask = ctypes.windll.kernel32.GetLogicalDrives()
    for idx, letter in enumerate(string.ascii_uppercase):
        if bitmask & (1 << idx):
            root = Path(f"{letter}:\\")
            # 僅納入實際可存取的磁碟（排除未插片的光碟機或無效掛載點）
            if root.exists():
                drives.append(root)
    return drives


def get_default_rules_dir() -> Path:
    """取得專案預設 rules 目錄路徑（支援 PyInstaller 打包環境）。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "rules"
        if bundled.is_dir():
            return bundled

    # 從 src/av_scanner/engine.py 往上三層即為專案根目錄
    pkg_root = Path(__file__).resolve().parents[2]
    candidate = pkg_root / "rules"
    if candidate.is_dir():
        return candidate
    return Path.cwd() / "rules"


def compute_sha256(file_path: Path) -> str:
    """分塊計算檔案的 SHA-256 十六進位摘要。"""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest().lower()


class ScannerEngine:
    """防毒掃描引擎，負責載入規則與執行檔案/目錄掃描。"""

    def __init__(
        self,
        rules_dir: Path | str | None = None,
        whitelist_hashes: set[str] | None = None,
        whitelist_paths: set[str] | None = None,
        max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    ) -> None:
        self.rules_dir = Path(rules_dir) if rules_dir else get_default_rules_dir()
        self.whitelist_hashes = {h.lower() for h in (whitelist_hashes or set())}
        self.whitelist_paths = {
            str(Path(p).resolve()).lower() for p in (whitelist_paths or set())
        }
        self.max_file_size = max_file_size

        self.hash_db: dict[str, dict[str, str]] = {}
        self.yara_rules: yara.Rules | None = None
        self.yara_rule_files: list[str] = []

        self.reload_rules()

    def reload_rules(self) -> None:
        """重新載入 SHA-256 黑名單與 YARA 規則檔。"""
        self.hash_db = self._load_hash_db()
        self.yara_rules, self.yara_rule_files = self._load_yara_rules()

    def _load_hash_db(self) -> dict[str, dict[str, str]]:
        hash_file = self.rules_dir / "hashes.json"
        if not hash_file.is_file():
            return {}
        data = json.loads(hash_file.read_text(encoding="utf-8"))
        raw_hashes = data.get("hashes", {})
        return {k.lower(): v for k, v in raw_hashes.items()}

    def _load_yara_rules(self) -> tuple[yara.Rules | None, list[str]]:
        if not self.rules_dir.is_dir():
            return None, []
        yar_files = sorted(
            [
                p
                for p in self.rules_dir.iterdir()
                if p.is_file() and p.suffix.lower() in {".yar", ".yara"}
            ]
        )
        if not yar_files:
            return None, []
        filepaths = {f"rule_{idx}_{p.stem}": str(p) for idx, p in enumerate(yar_files)}
        compiled = yara.compile(filepaths=filepaths)
        return compiled, [p.name for p in yar_files]

    def _is_whitelisted_path(self, file_path: Path) -> bool:
        try:
            resolved = str(file_path.resolve()).lower()
        except OSError:
            return False
        return resolved in self.whitelist_paths

    def scan_file(self, target: Path | str) -> FileScanResult:
        """掃描單一檔案，回傳 FileScanResult。"""
        file_path = Path(target)
        if not file_path.is_file():
            return FileScanResult(
                path=str(file_path),
                sha256="",
                size_bytes=0,
                error="目標不是有效檔案",
            )

        if self._is_whitelisted_path(file_path):
            return FileScanResult(
                path=str(file_path),
                sha256="",
                size_bytes=file_path.stat().st_size,
                skipped=True,
            )

        try:
            size_bytes = file_path.stat().st_size
            if self.max_file_size > 0 and size_bytes > self.max_file_size:
                return FileScanResult(
                    path=str(file_path),
                    sha256="",
                    size_bytes=size_bytes,
                    skipped=True,
                )

            sha256 = compute_sha256(file_path)
            if sha256 in self.whitelist_hashes:
                return FileScanResult(
                    path=str(file_path),
                    sha256=sha256,
                    size_bytes=size_bytes,
                    skipped=True,
                )

            matches: list[ThreatMatch] = []

            # 1. SHA-256 雜湊比對
            if sha256 in self.hash_db:
                info = self.hash_db[sha256]
                matches.append(
                    ThreatMatch(
                        source="sha256",
                        rule_name=info.get("name", "Known-Malicious-Hash"),
                        severity=info.get("severity", "high"),
                        description=info.get("description", "Matched SHA-256 blacklist"),
                        category=info.get("category", "hash-blacklist"),
                    )
                )

            # 2. YARA 特徵碼掃描
            if self.yara_rules is not None:
                yara_matches = self.yara_rules.match(filepath=str(file_path))
                for ym in yara_matches:
                    meta = getattr(ym, "meta", {}) or {}
                    matches.append(
                        ThreatMatch(
                            source="yara",
                            rule_name=ym.rule,
                            severity=str(meta.get("severity", "medium")),
                            description=str(meta.get("description", "")),
                            category=str(meta.get("category", "")),
                        )
                    )

            return FileScanResult(
                path=str(file_path),
                sha256=sha256,
                size_bytes=size_bytes,
                matches=matches,
            )
        except (PermissionError, OSError, yara.Error) as exc:
            return FileScanResult(
                path=str(file_path),
                sha256="",
                size_bytes=0,
                error=str(exc),
            )

    def iter_files(self, target: Path | str, recursive: bool = True) -> Iterator[Path]:
        """串流走訪待掃描的檔案（不預先佔用大量記憶體，適合全磁碟掃描）。"""
        root = Path(target)
        if root.is_file():
            yield root
            return
        if not root.is_dir():
            return

        if recursive:
            for dirpath, _, filenames in os.walk(
                root, followlinks=False, onerror=lambda _err: None
            ):
                for name in filenames:
                    yield Path(dirpath) / name
        else:
            try:
                for entry in root.iterdir():
                    if entry.is_file():
                        yield entry
            except OSError:
                return

    def collect_files(self, target: Path | str, recursive: bool = True) -> list[Path]:
        """收集待掃描的檔案清單。"""
        return list(self.iter_files(target, recursive=recursive))

    def _record_result(self, summary: ScanSummary, result: FileScanResult) -> None:
        if result.error:
            summary.error_count += 1
            summary.errors.append({"path": result.path, "error": result.error})
        elif result.skipped:
            summary.skipped_files += 1
        else:
            summary.scanned_files += 1
            if result.is_infected:
                summary.infected_files += 1
                summary.findings.append(result)

    def scan_path(
        self,
        target: Path | str,
        recursive: bool = True,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ScanSummary:
        """掃描單一檔案或資料夾，回傳 ScanSummary。"""
        start = time.perf_counter()
        target_path = Path(target)

        if not target_path.exists():
            raise FileNotFoundError(f"找不到掃描目標：{target_path}")

        files = self.collect_files(target_path, recursive=recursive)
        summary = ScanSummary(target=str(target_path), total_files=len(files))

        for idx, file_path in enumerate(files, start=1):
            if cancel_event is not None and cancel_event.is_set():
                summary.cancelled = True
                break

            if progress_cb is not None:
                progress_cb(idx, len(files), str(file_path))

            self._record_result(summary, self.scan_file(file_path))

        summary.duration_seconds = time.perf_counter() - start
        return summary

    def scan_paths(
        self,
        targets: list[Path | str],
        recursive: bool = True,
        progress_cb: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ScanSummary:
        """串流掃描多個路徑（例如全部磁碟），邊走訪邊掃描。"""
        start = time.perf_counter()
        valid_targets = [Path(t) for t in targets if Path(t).exists()]
        if not valid_targets:
            raise FileNotFoundError("找不到任何有效的掃描目標")

        summary = ScanSummary(target=", ".join(str(t) for t in valid_targets))
        seen = 0
        for target_path in valid_targets:
            for file_path in self.iter_files(target_path, recursive=recursive):
                if cancel_event is not None and cancel_event.is_set():
                    summary.cancelled = True
                    break
                seen += 1
                summary.total_files = seen
                if progress_cb is not None:
                    progress_cb(seen, 0, str(file_path))
                self._record_result(summary, self.scan_file(file_path))
            if summary.cancelled:
                break

        summary.duration_seconds = time.perf_counter() - start
        return summary
