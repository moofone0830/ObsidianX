"""安全隔離區管理：負責隔離、列出、還原與永久刪除可疑檔案。"""

from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from av_scanner.engine import compute_sha256
from av_scanner.models import QuarantineItem

# 簡單可逆位元遮罩，避免隔離檔案在磁碟上保留可執行檔頭
_QUAR_XOR_KEY = 0x5A


def get_default_quarantine_dir() -> Path:
    """取得預設使用者隔離區目錄。"""
    return Path.home() / ".av_scanner" / "quarantine"


def _xor_bytes(data: bytes) -> bytes:
    return bytes(b ^ _QUAR_XOR_KEY for b in data)


class QuarantineManager:
    """管理受隔離的檔案與索引中繼資料。"""

    def __init__(self, quarantine_dir: Path | str | None = None) -> None:
        self.quarantine_dir = (
            Path(quarantine_dir) if quarantine_dir else get_default_quarantine_dir()
        )
        self.quarantine_dir.mkdir(parents=True, exist_ok=True)
        self.index_file = self.quarantine_dir / "index.json"

    def _load_index(self) -> list[dict]:
        if not self.index_file.is_file():
            return []
        try:
            data = json.loads(self.index_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except json.JSONDecodeError:
            return []

    def _save_index(self, items: list[dict]) -> None:
        self.index_file.write_text(
            json.dumps(items, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def list_items(self) -> list[QuarantineItem]:
        """列出所有隔離區項目。"""
        return [QuarantineItem(**entry) for entry in self._load_index()]

    def quarantine_file(
        self,
        file_path: Path | str,
        threat_name: str = "Unknown-Threat",
    ) -> QuarantineItem:
        """將目標檔案移入隔離區並以 .quar 格式封裝。"""
        src = Path(file_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(f"找不到要隔離的檔案：{src}")

        sha256 = compute_sha256(src)
        size_bytes = src.stat().st_size
        item_id = uuid.uuid4().hex[:12]
        quar_filename = f"{item_id}.quar"
        quar_path = self.quarantine_dir / quar_filename

        raw_bytes = src.read_bytes()
        quar_path.write_bytes(_xor_bytes(raw_bytes))
        src.unlink()

        item = QuarantineItem(
            item_id=item_id,
            original_path=str(src),
            quarantine_file=quar_filename,
            sha256=sha256,
            threat_name=threat_name,
            quarantined_at=datetime.now(timezone.utc).isoformat(),
            size_bytes=size_bytes,
        )

        items = self._load_index()
        items.append(item.to_dict())
        self._save_index(items)
        return item

    def restore_item(
        self,
        item_id: str,
        overwrite: bool = False,
    ) -> Path:
        """將隔離項目還原至原始路徑。"""
        items = self._load_index()
        target_entry = next((x for x in items if x["item_id"] == item_id), None)
        if target_entry is None:
            raise KeyError(f"找不到隔離項目：{item_id}")

        quar_path = self.quarantine_dir / target_entry["quarantine_file"]
        if not quar_path.is_file():
            raise FileNotFoundError(f"隔離檔案遺失：{quar_path}")

        dest = Path(target_entry["original_path"])
        if dest.exists() and not overwrite:
            raise FileExistsError(f"原路徑已存在檔案，無法覆蓋：{dest}")

        dest.parent.mkdir(parents=True, exist_ok=True)
        restored_bytes = _xor_bytes(quar_path.read_bytes())
        dest.write_bytes(restored_bytes)
        quar_path.unlink()

        remaining = [x for x in items if x["item_id"] != item_id]
        self._save_index(remaining)
        return dest

    def delete_item(self, item_id: str) -> None:
        """永久刪除隔離區內的項目。"""
        items = self._load_index()
        target_entry = next((x for x in items if x["item_id"] == item_id), None)
        if target_entry is None:
            raise KeyError(f"找不到隔離項目：{item_id}")

        quar_path = self.quarantine_dir / target_entry["quarantine_file"]
        if quar_path.is_file():
            quar_path.unlink()

        remaining = [x for x in items if x["item_id"] != item_id]
        self._save_index(remaining)

    def clear_all(self) -> int:
        """清空整個隔離區，回傳清除數量。"""
        items = self._load_index()
        count = len(items)
        for entry in items:
            quar_path = self.quarantine_dir / entry["quarantine_file"]
            if quar_path.is_file():
                quar_path.unlink()
        if self.index_file.is_file():
            self._save_index([])
        return count
