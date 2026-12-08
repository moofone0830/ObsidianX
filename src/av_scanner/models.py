"""掃描結果與隔離區資料模型。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class ThreatMatch:
    """單一偵測命中紀錄（來自 SHA-256 或 YARA 規則）。"""

    source: str  # "sha256" 或 "yara"
    rule_name: str
    severity: str = "medium"
    description: str = ""
    category: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class JunkFileItem:
    """單一不需要／垃圾檔案項目。"""

    path: str
    category: str
    reason: str
    size_bytes: int
    modified_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class JunkScanSummary:
    """垃圾檔案掃描摘要報告。"""

    targets: list[str]
    total_junk_files: int = 0
    total_size_bytes: int = 0
    duration_seconds: float = 0.0
    cancelled: bool = False
    items: list[JunkFileItem] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def category_totals(self) -> dict[str, dict[str, int]]:
        """依分類彙整數量與位元組大小。"""
        summary: dict[str, dict[str, int]] = {}
        for item in self.items:
            bucket = summary.setdefault(item.category, {"count": 0, "size_bytes": 0})
            bucket["count"] += 1
            bucket["size_bytes"] += item.size_bytes
        return summary

    def to_dict(self) -> dict[str, Any]:
        return {
            "targets": self.targets,
            "total_junk_files": self.total_junk_files,
            "total_size_bytes": self.total_size_bytes,
            "duration_seconds": round(self.duration_seconds, 3),
            "cancelled": self.cancelled,
            "categories": self.category_totals(),
            "items": [item.to_dict() for item in self.items],
            "errors": self.errors,
        }


@dataclass(slots=True)
class JunkDeleteResult:
    """手動刪除垃圾檔案的執行結果。"""

    requested_count: int = 0
    deleted_count: int = 0
    freed_bytes: int = 0
    failed: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class FileScanResult:
    """單一檔案的掃描結果。"""

    path: str
    sha256: str
    size_bytes: int
    matches: list[ThreatMatch] = field(default_factory=list)
    error: str | None = None
    skipped: bool = False

    @property
    def is_infected(self) -> bool:
        return len(self.matches) > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "is_infected": self.is_infected,
            "matches": [m.to_dict() for m in self.matches],
            "error": self.error,
            "skipped": self.skipped,
        }


@dataclass(slots=True)
class ScanSummary:
    """整體掃描摘要報告。"""

    target: str
    total_files: int = 0
    scanned_files: int = 0
    skipped_files: int = 0
    infected_files: int = 0
    error_count: int = 0
    duration_seconds: float = 0.0
    cancelled: bool = False
    findings: list[FileScanResult] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "total_files": self.total_files,
            "scanned_files": self.scanned_files,
            "skipped_files": self.skipped_files,
            "infected_files": self.infected_files,
            "error_count": self.error_count,
            "duration_seconds": round(self.duration_seconds, 3),
            "cancelled": self.cancelled,
            "findings": [f.to_dict() for f in self.findings],
            "errors": self.errors,
        }


@dataclass(slots=True)
class QuarantineItem:
    """隔離區項目中繼資料。"""

    item_id: str
    original_path: str
    quarantine_file: str
    sha256: str
    threat_name: str
    quarantined_at: str
    size_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class JunkFileItem:
    """單一不需要／垃圾檔案項目。"""

    path: str
    category: str
    reason: str
    size_bytes: int
    modified_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class JunkScanSummary:
    """垃圾檔案掃描摘要報告。"""

    targets: list[str]
    total_junk_files: int = 0
    total_size_bytes: int = 0
    duration_seconds: float = 0.0
    cancelled: bool = False
    items: list[JunkFileItem] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def category_totals(self) -> dict[str, dict[str, int]]:
        """依分類彙整數量與位元組大小。"""
        summary: dict[str, dict[str, int]] = {}
        for item in self.items:
            bucket = summary.setdefault(item.category, {"count": 0, "size_bytes": 0})
            bucket["count"] += 1
            bucket["size_bytes"] += item.size_bytes
        return summary

    def to_dict(self) -> dict[str, Any]:
        return {
            "targets": self.targets,
            "total_junk_files": self.total_junk_files,
            "total_size_bytes": self.total_size_bytes,
            "duration_seconds": round(self.duration_seconds, 3),
            "cancelled": self.cancelled,
            "categories": self.category_totals(),
            "items": [item.to_dict() for item in self.items],
            "errors": self.errors,
        }


@dataclass(slots=True)
class JunkDeleteResult:
    """手動刪除垃圾檔案的執行結果。"""

    requested_count: int = 0
    deleted_count: int = 0
    freed_bytes: int = 0
    failed: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
