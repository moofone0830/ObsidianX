"""系統硬體監測（CPU / GPU / RAM / 網路速度）與效能最佳化模組。"""

from __future__ import annotations

import os
import platform
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import psutil

from av_scanner.cleaner import JunkCleaner, format_size

_SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Windows 電源配置子群組與最大處理器狀態 GUID
_SUB_PROCESSOR_GUID = "54533251-82be-4824-96c1-47b60b740d00"
_PROCTHROTTLEMAX_GUID = "bc5038f7-23e0-4960-96da-33abaf5935ec"

# 安全防護：不允許在清單中提供一鍵結束的系統關鍵進程
_PROTECTED_PROCESSES = {
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "taskmgr.exe",
    "msmpeng.exe",
}


@dataclass(slots=True)
class GpuSnapshot:
    """GPU 狀態資訊。"""

    name: str = "未偵測到獨立 GPU"
    utilization_percent: float | None = None
    temperature_c: float | None = None
    memory_used_mb: float | None = None
    memory_total_mb: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ProcessInfo:
    """高耗能背景進程摘要。"""

    pid: int
    name: str
    cpu_percent: float
    memory_mb: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SystemSnapshot:
    """即時系統效能快照。"""

    hostname: str
    os_name: str
    cpu_model: str
    cpu_cores_physical: int
    cpu_cores_logical: int
    cpu_percent: float
    cpu_freq_mhz: float | None
    cpu_temp_c: float | None
    ram_used_gb: float
    ram_total_gb: float
    ram_percent: float
    net_down_bps: float
    net_up_bps: float
    active_power_scheme: str
    gpu: GpuSnapshot = field(default_factory=GpuSnapshot)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["gpu"] = self.gpu.to_dict()
        return data


@dataclass(slots=True)
class OptimizationResult:
    """效能最佳化執行結果。"""

    mode: str
    success: bool
    actions: list[str] = field(default_factory=list)
    message: str = ""


def _run_silent(cmd: list[str], timeout: float = 3.0) -> tuple[int, str] | None:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            creationflags=_SUBPROCESS_FLAGS,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    raw = proc.stdout or b""
    for enc in ("utf-8", "cp950", "mbcs"):
        try:
            return proc.returncode, raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return proc.returncode, raw.decode("utf-8", errors="replace")


def query_nvidia_gpu() -> GpuSnapshot | None:
    """透過 nvidia-smi 讀取 NVIDIA GPU 使用率、溫度與 VRAM。"""
    res = _run_silent(
        [
            "nvidia-smi",
            "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ]
    )
    if res is None:
        return None
    returncode, stdout = res
    if returncode != 0 or not stdout.strip():
        return None

    first_line = stdout.strip().splitlines()[0]
    parts = [p.strip() for p in first_line.split(",")]
    if len(parts) < 5:
        return None

    def _to_float(val: str) -> float | None:
        try:
            return float(val)
        except ValueError:
            return None

    return GpuSnapshot(
        name=parts[0],
        utilization_percent=_to_float(parts[1]),
        temperature_c=_to_float(parts[2]),
        memory_used_mb=_to_float(parts[3]),
        memory_total_mb=_to_float(parts[4]),
    )


def query_generic_gpu() -> GpuSnapshot | None:
    """跨品牌顯卡後備偵測（支援 AMD / Intel 等 Windows WMI 顯卡基本資訊）。"""
    if os.name != "nt":
        return None
    ps = (
        "$g=Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | "
        "Where-Object {$_.Name -and $_.Name -notmatch 'Microsoft Basic|Remote'} | Select-Object -First 1;"
        "if($g){$ram=[math]::Round(($g.AdapterRAM/1MB),0); Write-Output \"$($g.Name)|$ram\"}"
    )
    res = _run_silent(["powershell", "-NoProfile", "-Command", ps], timeout=3.0)
    if res is None or res[0] != 0 or not res[1].strip():
        return None
    parts = res[1].strip().splitlines()[0].split("|")
    name = parts[0].strip()
    ram_mb: float | None = None
    if len(parts) > 1:
        try:
            val = float(parts[1].strip())
            if val > 0:
                ram_mb = val
        except ValueError:
            pass
    return GpuSnapshot(name=name, memory_total_mb=ram_mb)


def list_power_schemes() -> list[tuple[str, str, bool]]:
    """取得 Windows 電源配置清單：[(guid, name, is_active), ...]。"""
    if os.name != "nt":
        return []
    res = _run_silent(["powercfg", "/list"])
    if res is None:
        return []
    returncode, stdout = res
    if returncode != 0 or not stdout:
        return []

    schemes: list[tuple[str, str, bool]] = []
    pattern = re.compile(
        r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\s+\((.+?)\)\s*(\*?)"
    )
    for line in stdout.splitlines():
        m = pattern.search(line)
        if m:
            schemes.append((m.group(1), m.group(2).strip(), m.group(3) == "*"))
    return schemes


def format_net_speed(bytes_per_sec: float) -> str:
    """將網路位元組速率格式化為易讀網速（KB/s 或 MB/s）。"""
    return f"{format_size(int(max(0.0, bytes_per_sec)))}/s"


class SystemMonitor:
    """即時硬體效能監測與 Windows 效能最佳化器。"""

    def __init__(self) -> None:
        self._last_net = psutil.net_io_counters()
        self._last_ts = time.monotonic()
        # 預熱一次 cpu_percent，避免首次呼叫總是 0.0
        psutil.cpu_percent(interval=None)
        self._cpu_model = platform.processor() or "Unknown CPU"
        self._os_name = f"{platform.system()} {platform.release()}"
        self._hostname = platform.node()
        self._cached_cpu_temp: float | None = None
        self._last_temp_probe_ts: float = 0.0
        self._temp_probe_interval: float = 3.0
        self._acpi_temp_samples: list[float] = []
        self._acpi_frozen_value: float | None = None
        self._cached_generic_gpu: GpuSnapshot | None = None
        self._generic_gpu_probed: bool = False

    def _query_windows_cpu_temp(self) -> float | None:
        if os.name != "nt":
            return None
        ps_script = (
            "$ErrorActionPreference='Stop';"
            "foreach($ns in @('root/LibreHardwareMonitor','root/OpenHardwareMonitor')){"
            "try{$s=Get-CimInstance -Namespace $ns -ClassName Sensor | "
            "Where-Object{$_.SensorType -eq 'Temperature' -and $_.Name -match 'CPU|Package|Core'} | Select-Object -First 1;"
            "if($s -and $null -ne $s.Value){'LHM:' + [math]::Round([double]$s.Value,1); exit 0}}catch{}};"
            "$lhmDll=Join-Path $env:LOCALAPPDATA 'Programs\\LibreHardwareMonitor\\LibreHardwareMonitorLib.dll';"
            "if(Test-Path $lhmDll){"
            "try{Add-Type -Path $lhmDll;"
            "$c=New-Object LibreHardwareMonitor.Hardware.Computer;$c.IsCpuEnabled=$true;$c.Open();"
            "$pick=$null;"
            "foreach($hw in $c.Hardware){$hw.Update();"
            "foreach($s in $hw.Sensors){if($s.SensorType -eq 'Temperature' -and $null -ne $s.Value -and $s.Name -match 'CPU Package|Core Average|Core Max'){$pick=[double]$s.Value;break}}};"
            "$c.Close();"
            "if($null -ne $pick){'LHM:' + [math]::Round($pick,1); exit 0}}catch{}};"
            "try{$t=Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature | Select-Object -First 1;"
            "if($t -and $t.CurrentTemperature){'ACPI:' + [math]::Round(($t.CurrentTemperature/10)-273.15,1); exit 0}}catch{}"
        )
        res = _run_silent(["powershell", "-NoProfile", "-Command", ps_script], timeout=4.0)
        if res is None or res[0] != 0 or not res[1].strip():
            return None
        raw_line = res[1].strip().splitlines()[0].strip()
        source = "ACPI"
        num_str = raw_line
        if ":" in raw_line:
            source, num_str = raw_line.split(":", 1)
        try:
            val = float(num_str)
            if not (0.0 < val < 130.0):
                return None
        except ValueError:
            return None

        if source == "LHM":
            self._acpi_frozen_value = None
            return val

        # 過濾筆電 BIOS 常見的「假性高溫固定值」ACPI ThermalZone（例如長時間卡死在 95°C 不動）
        if self._acpi_frozen_value is not None and val == self._acpi_frozen_value:
            return None
        self._acpi_temp_samples.append(val)
        if len(self._acpi_temp_samples) > 4:
            self._acpi_temp_samples.pop(0)
        if (
            len(self._acpi_temp_samples) == 4
            and len(set(self._acpi_temp_samples)) == 1
            and val >= 80.0
        ):
            self._acpi_frozen_value = val
            return None
        self._acpi_frozen_value = None
        return val

    def _read_cpu_temp_c(self) -> float | None:
        if hasattr(psutil, "sensors_temperatures"):
            try:
                temps = psutil.sensors_temperatures()
                for key in ("coretemp", "k10temp", "cpu_thermal", "acpitz"):
                    if key in temps and temps[key]:
                        return float(temps[key][0].current)
            except Exception:
                pass

        now = time.monotonic()
        if (now - self._last_temp_probe_ts) >= self._temp_probe_interval:
            self._last_temp_probe_ts = now
            val = self._query_windows_cpu_temp()
            self._cached_cpu_temp = val
            # 若目前無權限或未安裝感測器，拉長重試間隔至 30 秒避免佔用 CPU
            self._temp_probe_interval = 3.0 if val is not None else 30.0
        return self._cached_cpu_temp

    def sample(self) -> SystemSnapshot:
        """採樣一次 CPU、GPU、記憶體、網速與電源模式。"""
        now = time.monotonic()
        elapsed = max(0.1, now - self._last_ts)
        net_now = psutil.net_io_counters()
        down_bps = max(0.0, (net_now.bytes_recv - self._last_net.bytes_recv) / elapsed)
        up_bps = max(0.0, (net_now.bytes_sent - self._last_net.bytes_sent) / elapsed)
        self._last_net = net_now
        self._last_ts = now

        # 確保 CPU 取樣至少有 0.25 秒視窗，避免短間隔回傳 0.0%
        if elapsed < 0.3:
            cpu_pct = float(psutil.cpu_percent(interval=0.25))
        else:
            cpu_pct = float(psutil.cpu_percent(interval=None))
            if cpu_pct == 0.0:
                cpu_pct = float(psutil.cpu_percent(interval=0.25))
        freq = psutil.cpu_freq()
        cpu_mhz = round(freq.current, 0) if freq else None

        mem = psutil.virtual_memory()
        ram_used_gb = round(mem.used / (1024**3), 2)
        ram_total_gb = round(mem.total / (1024**3), 2)

        gpu = query_nvidia_gpu()
        if gpu is None:
            if not self._generic_gpu_probed:
                self._generic_gpu_probed = True
                self._cached_generic_gpu = query_generic_gpu()
            gpu = self._cached_generic_gpu or GpuSnapshot()

        schemes = list_power_schemes()
        active_scheme = next((name for _g, name, act in schemes if act), "未取得")

        return SystemSnapshot(
            hostname=self._hostname,
            os_name=self._os_name,
            cpu_model=self._cpu_model,
            cpu_cores_physical=psutil.cpu_count(logical=False) or 0,
            cpu_cores_logical=psutil.cpu_count(logical=True) or 0,
            cpu_percent=cpu_pct,
            cpu_freq_mhz=cpu_mhz,
            cpu_temp_c=self._read_cpu_temp_c(),
            ram_used_gb=ram_used_gb,
            ram_total_gb=ram_total_gb,
            ram_percent=float(mem.percent),
            net_down_bps=down_bps,
            net_up_bps=up_bps,
            active_power_scheme=active_scheme,
            gpu=gpu,
        )

    def get_top_processes(self, limit: int = 6) -> list[ProcessInfo]:
        """取得佔用記憶體／CPU 較高的非系統背景程式清單。"""
        self_pid = os.getpid()
        items: list[ProcessInfo] = []
        # 先以極輕量屬性過濾關鍵系統與自身進程，再按需讀取記憶體與 CPU，並定期讓出 GIL 避免阻塞 GUI
        for idx, proc in enumerate(psutil.process_iter(["pid", "name"])):
            try:
                info = proc.info
                pid = info["pid"]
                name = (info["name"] or "").strip()
                if not name or pid == self_pid or name.lower() in _PROTECTED_PROCESSES:
                    continue
                with proc.oneshot():
                    mem_info = proc.memory_info()
                    cpu_raw = proc.cpu_percent()
                mem_mb = round((mem_info.rss / (1024**2)) if mem_info else 0.0, 1)
                cpu_pct = round(float(cpu_raw or 0.0), 1)
                if mem_mb < 30 and cpu_pct < 1.0:
                    continue
                items.append(
                    ProcessInfo(
                        pid=pid,
                        name=name,
                        cpu_percent=cpu_pct,
                        memory_mb=mem_mb,
                    )
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
            if idx % 15 == 14:
                time.sleep(0.001)

        items.sort(key=lambda p: (p.cpu_percent, p.memory_mb), reverse=True)
        return items[:limit]

    def terminate_process(self, pid: int) -> tuple[bool, str]:
        """安全終止使用者選定的高耗能背景程式。"""
        if pid == os.getpid():
            return False, "無法終止掃描器本身"
        try:
            proc = psutil.Process(pid)
            name = proc.name()
            if name.lower() in _PROTECTED_PROCESSES:
                return False, f"受保護的系統程序不允許終止：{name}"
            proc.terminate()
            proc.wait(timeout=3.0)
            return True, f"已結束進程：{name} (PID {pid})"
        except psutil.NoSuchProcess:
            return False, "該進程已不存在"
        except (psutil.AccessDenied, psutil.TimeoutExpired, OSError) as exc:
            return False, str(exc)

    def _set_max_processor_state(self, percent: int) -> bool:
        if os.name != "nt":
            return False
        pct = str(max(50, min(100, percent)))
        r1 = _run_silent(
            [
                "powercfg",
                "/setacvalueindex",
                "SCHEME_CURRENT",
                _SUB_PROCESSOR_GUID,
                _PROCTHROTTLEMAX_GUID,
                pct,
            ]
        )
        r2 = _run_silent(
            [
                "powercfg",
                "/setdcvalueindex",
                "SCHEME_CURRENT",
                _SUB_PROCESSOR_GUID,
                _PROCTHROTTLEMAX_GUID,
                pct,
            ]
        )
        r3 = _run_silent(["powercfg", "/setactive", "SCHEME_CURRENT"])
        return all(r is not None and r[0] == 0 for r in (r1, r2, r3))

    def _activate_preferred_scheme(self, keywords: tuple[str, ...]) -> str | None:
        schemes = list_power_schemes()
        for guid, name, _active in schemes:
            lower = name.lower()
            if any(k in lower for k in keywords):
                res = _run_silent(["powercfg", "/setactive", guid])
                if res is not None and res[0] == 0:
                    return name
        return None

    def apply_fps_boost(self, clean_temp: bool = True) -> OptimizationResult:
        """遊戲／高 FPS 模式：切換高效能電源配置、解除處理器降頻並清理系統暫存。"""
        actions: list[str] = []
        if os.name == "nt":
            chosen = self._activate_preferred_scheme(
                ("turbo", "high performance", "高效能", "ultimate", "卓越效能")
            )
            if chosen:
                actions.append(f"已切換電源配置為「{chosen}」")
            if self._set_max_processor_state(100):
                actions.append("已將最大處理器狀態設為 100%（全力輸出）")

        # 順手清理系統暫存釋放 I/O 與快取空間（背景週期維護時可略過以降低磁碟負載）
        if clean_temp:
            cleaner = JunkCleaner()
            try:
                summary = cleaner.scan_targets(targets=None, system_mode=True)
                if summary.items:
                    del_res = cleaner.delete_items([item.path for item in summary.items])
                    actions.append(
                        f"已清理 {del_res.deleted_count} 個系統暫存檔（釋放 {format_size(del_res.freed_bytes)}）"
                    )
            except OSError:
                pass

        return OptimizationResult(
            mode="fps_boost",
            success=len(actions) > 0,
            actions=actions,
            message="已完成遊戲／高 FPS 效能最佳化。" if actions else "無可套用的最佳化項目。",
        )

    def apply_cooling_mode(self, max_cpu_percent: int = 85) -> OptimizationResult:
        """CPU 降溫模式：切換平衡／省電配置並限制最大處理器負載以降低發熱。"""
        actions: list[str] = []
        if os.name == "nt":
            chosen = self._activate_preferred_scheme(
                ("power saver", "省電", "balanced", "平衡")
            )
            if chosen:
                actions.append(f"已切換電源配置為「{chosen}」")
            if self._set_max_processor_state(max_cpu_percent):
                actions.append(
                    f"已將最大處理器狀態調降至 {max_cpu_percent}%（降低滿載發熱與風扇噪音）"
                )

        return OptimizationResult(
            mode="cooling",
            success=len(actions) > 0,
            actions=actions,
            message="已套用 CPU 降溫／靜音模式。" if actions else "目前系統不支援電源配置調整。",
        )

    def restore_balanced_mode(self) -> OptimizationResult:
        """還原預設平衡模式（100% 最大處理器狀態 + 平衡電源配置）。"""
        actions: list[str] = []
        if os.name == "nt":
            chosen = self._activate_preferred_scheme(("balanced", "平衡"))
            if chosen:
                actions.append(f"已還原電源配置為「{chosen}」")
            if self._set_max_processor_state(100):
                actions.append("已恢復最大處理器狀態為 100%")

        return OptimizationResult(
            mode="balanced",
            success=len(actions) > 0,
            actions=actions,
            message="已還原預設平衡效能模式。" if actions else "目前系統不支援電源配置調整。",
        )
