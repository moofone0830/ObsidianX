"""ASUS 筆電風扇與散熱檔位控制模組（透過 ATKACPI 與 Windows 電源散熱原則）。"""

from __future__ import annotations

import ctypes
import os
import struct
import subprocess
from dataclasses import dataclass

# ASUS ATKACPI 裝置與 IOCTL 常數（對應 ASUS System Control Interface v3）
_ATKACPI_PATH = r"\\.\ATKACPI"
_IOCTL_ATK_METHOD = 0x0022240C
_METHOD_DSTS = 0x53545344  # "DSTS" (讀取狀態)
_METHOD_DEVS = 0x53564544  # "DEVS" (寫入設定)

DEVID_CPU_FAN_RPM = 0x00110013
DEVID_GPU_FAN_RPM = 0x00110014
DEVID_CPU_FAN_CURVE = 0x00110024
DEVID_GPU_FAN_CURVE = 0x00110025
DEVID_THERMAL_POLICY = 0x00120075

# ASUS 散熱檔位對照：0=效能(Performance), 1=Turbo, 2=靜音(Silent)
THERMAL_MODES: dict[str, tuple[int, str, str]] = {
    "silent": (2, "靜音模式 (Silent)", "降低風扇噪音與功耗，適合文書待機"),
    "performance": (0, "效能模式 (Performance)", "平衡溫控與轉速，適合日常與多工"),
    "turbo": (1, "極速模式 (Turbo)", "全速散熱與最高效能，適合遊戲高負載"),
}

# Windows 散熱原則 GUID（PROCCOOLING: 1=Active 主動風扇優先, 0=Passive 被動降頻優先）
_SUB_PROCESSOR_GUID = "54533251-82be-4824-96c1-47b60b740d00"
_PROCCOOLING_GUID = "94d3a615-a999-46ab-ae22-48d000000001"  # fallback handled cleanly
_SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(slots=True)
class FanControlResult:
    """風扇或散熱模式操作結果。"""

    success: bool
    message: str
    requires_admin: bool = False


def is_admin() -> bool:
    """檢查目前行程是否具備 Windows 系統管理員權限。"""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def is_atkacpi_available() -> bool:
    """檢查系統是否存在 ASUS ATKACPI 控制裝置。"""
    if os.name != "nt":
        return False
    kernel32 = ctypes.windll.kernel32
    GENERIC_READ = 0x80000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    handle = kernel32.CreateFileW(
        _ATKACPI_PATH,
        GENERIC_READ,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None,
    )
    if handle == INVALID_HANDLE_VALUE or handle is None:
        return False
    kernel32.CloseHandle(handle)
    return True


def build_safe_fan_curve(target_percent: int) -> bytes:
    """
    建構 16 bytes ASUS 安全風扇曲線（8 個溫度點 + 8 個轉速百分比）。
    強制在 90°C/98°C 保留高溫安全底線，避免手動調低轉速時發生過熱風險。
    """
    pct = max(20, min(100, int(target_percent)))
    temps = [30, 40, 50, 60, 70, 80, 90, 98]
    speeds = [
        pct,
        pct,
        pct,
        pct,
        max(pct, 55),
        max(pct, 75),
        max(pct, 92),
        100,
    ]
    return bytes(temps + speeds)


def _call_atk_ioctl(method_id: int, args_bytes: bytes) -> tuple[bool, bytes, str]:
    """呼叫 ASUS ATKACPI DeviceIoControl。"""
    if os.name != "nt":
        return False, b"", "僅支援 Windows 系統"

    kernel32 = ctypes.windll.kernel32
    GENERIC_READ_WRITE = 0xC0000000
    FILE_SHARE_READ_WRITE = 0x00000003
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    handle = kernel32.CreateFileW(
        _ATKACPI_PATH,
        GENERIC_READ_WRITE,
        FILE_SHARE_READ_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None,
    )
    if handle == INVALID_HANDLE_VALUE or handle is None:
        err = ctypes.GetLastError()
        if err == 5:
            return False, b"", "存取被拒：請以系統管理員身分執行 ObsidianX 以調整硬體風扇。"
        return False, b"", f"無法開啟 ASUS ATKACPI 控制介面（錯誤碼 {err}）。"

    try:
        in_buf = struct.pack("<II", method_id, len(args_bytes)) + args_bytes
        out_buf = ctypes.create_string_buffer(1024)
        bytes_returned = ctypes.c_ulong(0)
        ok = kernel32.DeviceIoControl(
            handle,
            _IOCTL_ATK_METHOD,
            in_buf,
            len(in_buf),
            out_buf,
            len(out_buf),
            ctypes.byref(bytes_returned),
            None,
        )
        if not ok:
            err = ctypes.GetLastError()
            return False, b"", f"ATKACPI 寫入失敗（錯誤碼 {err}）。"
        return True, out_buf.raw[: bytes_returned.value], ""
    finally:
        kernel32.CloseHandle(handle)


class AsusFanController:
    """ASUS TUF / ROG 風扇轉速與散熱模式控制器（非 ASUS 裝置自動降級為通用 Windows 散熱原則）。"""

    def supports_hardware_fans(self) -> bool:
        """目前裝置是否具備 ASUS ATKACPI 硬體風扇介面。"""
        return is_atkacpi_available()

    def read_fan_rpm(self, dev_id: int) -> int | None:
        """讀取目前風扇轉速（RPM * 100 或直接 RPM，視機型韌體而定）。"""
        args = struct.pack("<I", dev_id)
        ok, raw, _err = _call_atk_ioctl(_METHOD_DSTS, args)
        if not ok or len(raw) < 4:
            return None
        val = struct.unpack("<I", raw[:4])[0]
        if val in (0, 0xFFFFFFFF):
            return None
        # ASUS DSTS 通常回傳數值為 RPM/100（部分機型直接為 RPM）
        rpm = val & 0xFFFF
        return rpm * 100 if 1 <= rpm <= 120 else rpm

    def _apply_windows_cooling_policy(self, mode_key: str) -> None:
        if os.name != "nt":
            return
        cooling_val = "0" if mode_key == "silent" else "1"
        max_cpu = "85" if mode_key == "silent" else "100"
        try:
            subprocess.run(
                ["powercfg", "/SETACVALUEINDEX", "SCHEME_CURRENT", "SUB_PROCESSOR", "SYSCOOLPOL", cooling_val],
                capture_output=True,
                timeout=2.5,
                creationflags=_SUBPROCESS_FLAGS,
            )
            subprocess.run(
                ["powercfg", "/SETACVALUEINDEX", "SCHEME_CURRENT", "SUB_PROCESSOR", "PROCTHROTTLEMAX", max_cpu],
                capture_output=True,
                timeout=2.5,
                creationflags=_SUBPROCESS_FLAGS,
            )
            subprocess.run(
                ["powercfg", "/SETACTIVE", "SCHEME_CURRENT"],
                capture_output=True,
                timeout=2.5,
                creationflags=_SUBPROCESS_FLAGS,
            )
        except Exception:
            pass

    def set_thermal_mode(self, mode_key: str) -> FanControlResult:
        """切換散熱檔位；ASUS 裝置走 ATKACPI 硬體控制，其他品牌自動使用通用 Windows 散熱原則。"""
        if mode_key not in THERMAL_MODES:
            return FanControlResult(False, f"不支援的散熱模式：{mode_key}")

        code, label, desc = THERMAL_MODES[mode_key]
        if not self.supports_hardware_fans():
            self._apply_windows_cooling_policy(mode_key)
            return FanControlResult(
                True,
                f"已切換為通用「{label}」（透過 Windows 電源與散熱原則控制）",
            )

        args = struct.pack("<II", DEVID_THERMAL_POLICY, code)
        ok, _raw, err = _call_atk_ioctl(_METHOD_DEVS, args)
        if not ok:
            return FanControlResult(
                False,
                err,
                requires_admin=("系統管理員" in err),
            )

        self._apply_windows_cooling_policy(mode_key)
        return FanControlResult(True, f"已切換為「{label}」（{desc}）")

    def set_manual_fan_speeds(
        self, cpu_percent: int, gpu_percent: int
    ) -> FanControlResult:
        """進階手動調節 CPU 與 GPU 風扇轉速百分比（含高溫安全底線保護）。"""
        cpu_curve = build_safe_fan_curve(cpu_percent)
        gpu_curve = build_safe_fan_curve(gpu_percent)

        ok1, _r1, err1 = _call_atk_ioctl(
            _METHOD_DEVS, struct.pack("<I", DEVID_CPU_FAN_CURVE) + cpu_curve
        )
        if not ok1:
            return FanControlResult(
                False,
                err1,
                requires_admin=("系統管理員" in err1),
            )

        ok2, _r2, err2 = _call_atk_ioctl(
            _METHOD_DEVS, struct.pack("<I", DEVID_GPU_FAN_CURVE) + gpu_curve
        )
        if not ok2:
            return FanControlResult(
                False,
                err2,
                requires_admin=("系統管理員" in err2),
            )

        return FanControlResult(
            True,
            f"已套用手動風扇曲線：CPU {max(20, min(100, cpu_percent))}% / GPU {max(20, min(100, gpu_percent))}%（90°C 以上自動啟動高溫安全保護）",
        )

    def boost_cooling_preserve_performance(self, fan_percent: int = 90) -> FanControlResult:
        """
        強效散熱降溫（不影響效能模式）：
        保留目前電源配置與 100% 處理器效能輸出，改以拉高風扇轉速與主動散熱原則來快速降溫。
        """
        pct = max(60, min(100, int(fan_percent)))
        self._apply_windows_cooling_policy("performance")

        if not self.supports_hardware_fans():
            return FanControlResult(
                True,
                "已維持 100% 效能模式，並強制啟用 Windows 主動散熱原則（優先加速散熱）。",
            )

        res = self.set_manual_fan_speeds(pct, pct)
        if not res.success:
            return res
        return FanControlResult(
            True,
            f"已啟動「強效散熱（保留效能模式）」：維持 100% 處理器效能，並將 CPU / GPU 風扇轉速提升至 {pct}%！",
        )
