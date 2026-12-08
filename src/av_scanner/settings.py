"""使用者偏好與功能模式自動記憶設定模組。"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


def get_default_settings_path() -> Path:
    """取得預設設定檔路徑（~/.av_scanner/settings.json）。"""
    return Path.home() / ".av_scanner" / "settings.json"


@dataclass(slots=True)
class AppSettings:
    """ObsidianX 自動記憶的功能模式與介面狀態。"""

    op_mode: str = "performance"  # windows | silent | performance | turbo
    auto_boost: bool = False
    perf_monitoring: bool = True
    fan_adv_enabled: bool = False
    cpu_fan_percent: int = 70
    gpu_fan_percent: int = 70
    recursive_scan: bool = True
    active_tab: str = " 效能監測與最佳化"
    high_temp_alert: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SettingsManager:
    """負責載入與即時保存使用者模式設定。"""

    def __init__(self, settings_path: Path | str | None = None) -> None:
        self.settings_path = (
            Path(settings_path) if settings_path else get_default_settings_path()
        )
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> AppSettings:
        """載入設定檔，若檔案不存在或格式異常則回傳預設值。"""
        if not self.settings_path.is_file():
            return AppSettings()
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppSettings()
            defaults = AppSettings()
            op_mode = str(raw.get("op_mode", defaults.op_mode))
            if op_mode not in {"windows", "silent", "performance", "turbo"}:
                op_mode = defaults.op_mode

            def _clamp_pct(val: Any, fallback: int) -> int:
                try:
                    return max(20, min(100, int(val)))
                except (TypeError, ValueError):
                    return fallback

            return AppSettings(
                op_mode=op_mode,
                auto_boost=bool(raw.get("auto_boost", defaults.auto_boost)),
                perf_monitoring=bool(raw.get("perf_monitoring", defaults.perf_monitoring)),
                fan_adv_enabled=bool(raw.get("fan_adv_enabled", defaults.fan_adv_enabled)),
                cpu_fan_percent=_clamp_pct(
                    raw.get("cpu_fan_percent"), defaults.cpu_fan_percent
                ),
                gpu_fan_percent=_clamp_pct(
                    raw.get("gpu_fan_percent"), defaults.gpu_fan_percent
                ),
                recursive_scan=bool(raw.get("recursive_scan", defaults.recursive_scan)),
                active_tab=str(raw.get("active_tab", defaults.active_tab)),
                high_temp_alert=bool(raw.get("high_temp_alert", defaults.high_temp_alert)),
            )
        except (OSError, json.JSONDecodeError):
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        """將設定即時寫入磁碟。"""
        try:
            self.settings_path.write_text(
                json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass


def get_startup_shortcut_path() -> Path:
    """取得 Windows 使用者 Startup 資料夾中的 ObsidianX.lnk 路徑。"""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return (
            Path(appdata)
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / "Startup"
            / "ObsidianX.lnk"
        )
    return Path.home() / ".av_scanner" / "ObsidianX.lnk"


def is_startup_enabled(shortcut_path: Path | None = None) -> bool:
    """檢查是否已設定開機自動開啟 ObsidianX。"""
    target = shortcut_path or get_startup_shortcut_path()
    return target.is_file()


def set_startup_enabled(
    enabled: bool,
    shortcut_path: Path | None = None,
    app_dir: Path | None = None,
) -> tuple[bool, str]:
    """開啟或關閉 Windows 開機自動啟動 ObsidianX 捷徑。"""
    lnk = shortcut_path or get_startup_shortcut_path()
    if not enabled:
        try:
            if lnk.exists():
                lnk.unlink()
            return True, "已取消開機自動開啟 ObsidianX。"
        except OSError as exc:
            return False, f"取消開機啟動失敗：{exc}"

    # 優先指向正式版安裝目錄；若無則指向目前專案目錄
    prod_dir = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ObsidianX"
    if app_dir is not None:
        base_dir = app_dir
    elif (prod_dir / "launch_gui.bat").is_file():
        base_dir = prod_dir
    else:
        base_dir = Path(__file__).resolve().parents[2]

    bat_path = base_dir / "launch_gui.bat"
    ico_path = base_dir / "assets" / "obsidianx.ico"
    if not bat_path.is_file():
        return False, f"找不到啟動腳本：{bat_path}"

    if os.name != "nt":
        lnk.parent.mkdir(parents=True, exist_ok=True)
        lnk.write_text(str(bat_path), encoding="utf-8")
        return True, "已設定開機自動開啟 ObsidianX。"

    lnk.parent.mkdir(parents=True, exist_ok=True)
    ps = (
        f"$ws=New-Object -ComObject WScript.Shell;"
        f"$sc=$ws.CreateShortcut('{str(lnk)}');"
        f"$sc.TargetPath='{str(bat_path)}';"
        f"$sc.WorkingDirectory='{str(base_dir)}';"
        f"$sc.IconLocation='{str(ico_path)},0';"
        f"$sc.WindowStyle=7;"
        f"$sc.Description='開機自動開啟 ObsidianX';"
        f"$sc.Save()"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            timeout=5.0,
            creationflags=flags,
        )
        if proc.returncode == 0 and lnk.is_file():
            return True, "已開啟「開機時自動啟動 ObsidianX」。"
        return False, "建立開機啟動捷徑失敗。"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
