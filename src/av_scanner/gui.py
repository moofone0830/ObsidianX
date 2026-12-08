"""現代化 CustomTkinter 桌面防毒掃描介面。"""

from __future__ import annotations

import argparse
import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Sequence

import customtkinter as ctk
from PIL import Image, ImageDraw

from av_scanner.cleaner import JunkCleaner, format_size
from av_scanner.engine import ScannerEngine, get_all_drives
from av_scanner.fan_control import (
    DEVID_CPU_FAN_RPM,
    DEVID_GPU_FAN_RPM,
    AsusFanController,
    is_admin,
)
from av_scanner.models import FileScanResult, JunkFileItem, JunkScanSummary, ScanSummary
from av_scanner.monitor import (
    OptimizationResult,
    ProcessInfo,
    SystemMonitor,
    SystemSnapshot,
    format_net_speed,
)
from av_scanner.quarantine import QuarantineManager
from av_scanner.settings import (
    AppSettings,
    SettingsManager,
    is_startup_enabled,
    set_startup_enabled,
)


# 現代化 Cyber-Slate 深色主題色票
THEME = {
    "bg_root": "#0B1120",
    "bg_card": "#111827",
    "bg_elevated": "#1E293B",
    "border": "#334155",
    "text_primary": "#F8FAFC",
    "text_muted": "#94A3B8",
    "accent_blue": "#3B6B9C",
    "accent_blue_hover": "#4A7EB3",
    "accent_teal": "#0D9488",
    "accent_teal_hover": "#0F766E",
    "accent_purple": "#7C3AED",
    "accent_purple_hover": "#6D28D9",
    "accent_amber": "#D97706",
    "accent_amber_hover": "#B45309",
    "accent_rose": "#E11D48",
    "accent_rose_hover": "#BE123C",
    "accent_cyan": "#38BDF8",
    "accent_green": "#34D399",
}


def _ui_font(size: int = 13, bold: bool = False, mono: bool = False) -> ctk.CTkFont:
    """建立統一的現代介面字體（Windows 優先使用微軟正黑體 UI / Consolas）。"""
    family = "Consolas" if mono else "Microsoft JhengHei UI"
    return ctk.CTkFont(family=family, size=size, weight="bold" if bold else "normal")


def _make_tab_icon(
    kind: str, size: int = 16, color: tuple[int, int, int, int] = (255, 255, 255, 255)
) -> ctk.CTkImage:
    """以 2x 抗鋸齒繪製純色線條向量圖示，確保與按鈕/標籤文字垂直完全置中對齊。"""
    img = Image.new("RGBA", (36, 36), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    white = color
    w = 3

    if kind == "perf":
        d.line([(4, 20), (11, 20), (15, 9), (21, 27), (25, 16), (32, 16)], fill=white, width=w, joint="curve")
    elif kind == "clean":
        d.line([(7, 10), (29, 10)], fill=white, width=w)
        d.rectangle([14, 5, 22, 10], outline=white, width=w)
        d.polygon([(10, 10), (26, 10), (24, 30), (12, 30)], outline=white, width=w)
        d.line([(16, 15), (16, 25)], fill=white, width=2)
        d.line([(20, 15), (20, 25)], fill=white, width=2)
    elif kind == "scan":
        d.ellipse([6, 6, 23, 23], outline=white, width=w)
        d.line([(21, 21), (30, 30)], fill=white, width=4)
    elif kind == "quar":
        d.arc([11, 5, 25, 20], start=180, end=360, fill=white, width=w)
        d.line([(11, 12), (11, 16)], fill=white, width=w)
        d.line([(25, 12), (25, 16)], fill=white, width=w)
        d.rounded_rectangle([8, 16, 28, 31], radius=4, outline=white, width=w)
        d.ellipse([16, 21, 20, 25], fill=white)
    elif kind == "rocket":
        # 向上極速箭頭／閃電加速
        d.polygon([(18, 4), (29, 17), (22, 17), (22, 31), (14, 31), (14, 17), (7, 17)], outline=white, width=w)
    elif kind == "snow":
        # 降溫雪花十字
        d.line([(18, 5), (18, 31)], fill=white, width=w)
        d.line([(5, 18), (31, 18)], fill=white, width=w)
        d.line([(9, 9), (27, 27)], fill=white, width=2)
        d.line([(27, 9), (9, 27)], fill=white, width=2)
    elif kind == "balance":
        # 天秤／平衡線
        d.line([(6, 18), (30, 18)], fill=white, width=w)
        d.line([(18, 8), (18, 28)], fill=white, width=w)
        d.ellipse([13, 13, 23, 23], outline=white, width=2)
    elif kind == "leaf":
        # 靜音模式圓弧葉片
        d.polygon([(8, 28), (12, 12), (28, 8), (24, 24)], outline=white, width=w)
        d.line([(8, 28), (22, 14)], fill=white, width=2)
    elif kind == "bolt":
        # 效能閃電
        d.polygon([(20, 4), (9, 20), (17, 20), (15, 32), (27, 16), (19, 16)], outline=white, width=2, fill=white)
    elif kind == "turbo":
        # 極速雙箭頭
        d.line([(7, 22), (18, 10), (29, 22)], fill=white, width=w, joint="curve")
        d.line([(7, 30), (18, 18), (29, 30)], fill=white, width=w, joint="curve")
    elif kind == "play":
        d.polygon([(11, 7), (28, 18), (11, 29)], fill=white)
    elif kind == "shield":
        d.polygon([(18, 4), (30, 9), (28, 21), (18, 32), (8, 21), (6, 9)], outline=white, width=w)
    elif kind == "refresh":
        d.arc([7, 7, 29, 29], start=40, end=310, fill=white, width=w)
        d.polygon([(26, 6), (31, 14), (22, 14)], fill=white)
    elif kind == "fan":
        d.ellipse([14, 14, 22, 22], outline=white, width=2)
        d.arc([12, 4, 24, 16], start=180, end=360, fill=white, width=w)
        d.arc([20, 12, 32, 24], start=270, end=90, fill=white, width=w)
        d.arc([12, 20, 24, 32], start=0, end=180, fill=white, width=w)
        d.arc([4, 12, 16, 24], start=90, end=270, fill=white, width=w)
    elif kind == "op_windows":
        # Windows 四宮格線條圖示
        d.rectangle([5, 5, 16, 16], outline=white, width=2)
        d.rectangle([20, 5, 31, 16], outline=white, width=2)
        d.rectangle([5, 20, 16, 31], outline=white, width=2)
        d.rectangle([20, 20, 31, 31], outline=white, width=2)
    elif kind == "op_silent":
        # Armoury Crate 風格：圓弧＋葉片
        d.arc([5, 6, 31, 32], start=150, end=30, fill=white, width=2)
        d.polygon([(11, 26), (14, 14), (26, 10), (22, 22)], outline=white, width=2)
        d.line([(11, 26), (21, 15)], fill=white, width=2)
    elif kind == "op_perf":
        # Armoury Crate 風格：圓弧＋儀表指針
        d.arc([5, 6, 31, 32], start=150, end=30, fill=white, width=2)
        d.polygon([(13, 25), (26, 13), (18, 26)], fill=white)
    elif kind == "op_turbo":
        # Armoury Crate 風格：圓弧＋火箭
        d.arc([5, 6, 31, 32], start=150, end=30, fill=white, width=2)
        d.polygon([(25, 10), (16, 16), (13, 23), (20, 20)], outline=white, width=2)
        d.line([(11, 25), (15, 21)], fill=white, width=2)
    elif kind == "thermometer":
        # 簡潔向量溫度計圖示（確保 CPU/GPU 溫度圖示像素級水平與垂直對齊）
        d.rounded_rectangle([14, 4, 22, 22], radius=4, outline=white, width=2)
        d.ellipse([11, 20, 25, 32], outline=white, width=2, fill=white)
        d.line([(18, 10), (18, 24)], fill=white, width=3)
    elif kind == "dot":
        d.ellipse([8, 8, 28, 28], fill=white)
    elif kind == "folder":
        d.polygon([(4, 9), (15, 9), (18, 13), (32, 13), (32, 29), (4, 29)], outline=white, width=w)
    elif kind == "check":
        d.ellipse([4, 4, 32, 32], outline=white, width=w)
        d.line([(10, 18), (16, 24), (26, 12)], fill=white, width=w, joint="curve")
    elif kind == "warn":
        d.polygon([(18, 5), (32, 30), (4, 30)], outline=white, width=w)
        d.line([(18, 13), (18, 21)], fill=white, width=w)
        d.ellipse([16, 24, 20, 27], fill=white)
    elif kind == "info":
        d.ellipse([4, 4, 32, 32], outline=white, width=w)
        d.ellipse([16, 10, 20, 14], fill=white)
        d.line([(18, 17), (18, 26)], fill=white, width=w)
    elif kind == "error":
        d.ellipse([4, 4, 32, 32], outline=white, width=w)
        d.line([(12, 12), (24, 24)], fill=white, width=w)
        d.line([(24, 12), (12, 24)], fill=white, width=w)

    resized = img.resize((size, size), Image.Resampling.LANCZOS)
    return ctk.CTkImage(light_image=resized, dark_image=resized, size=(size, size))


def _get_app_icon_path() -> Path | None:
    """取得應用程式圖示 obsidianx.ico 路徑。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "assets" / "obsidianx.ico"
        if candidate.is_file():
            return candidate
    candidate = Path(__file__).resolve().parents[2] / "assets" / "obsidianx.ico"
    if candidate.is_file():
        return candidate
    return None


class ModernDialog(ctk.CTkToplevel):
    """與 ObsidianX 風格一致的深色現代化提示與確認彈窗。"""

    def __init__(
        self,
        parent: ctk.CTk,
        title: str,
        message: str,
        kind: str = "info",  # info | warning | error | confirm
    ) -> None:
        super().__init__(parent)
        self.result: bool = False
        self.title(title)
        self.configure(fg_color=THEME["bg_root"])
        self.resizable(False, False)
        self.transient(parent)

        ico_path = _get_app_icon_path()
        if ico_path is not None:
            try:
                self.iconbitmap(str(ico_path))
                self.after(150, lambda p=str(ico_path): self.iconbitmap(p))
            except Exception:
                pass

        accent_map = {
            "info": (THEME["accent_blue"], "info", (56, 189, 248, 255)),
            "warning": (THEME["accent_amber"], "warn", (251, 191, 36, 255)),
            "error": (THEME["accent_rose"], "error", (244, 63, 94, 255)),
            "confirm": (THEME["accent_amber"], "warn", (251, 191, 36, 255)),
        }
        accent, icon_kind, icon_rgba = accent_map.get(
            kind, (THEME["accent_blue"], "info", (56, 189, 248, 255))
        )
        self._dialog_icon = _make_tab_icon(icon_kind, 18, icon_rgba)

        card = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)
        card.grid_columnconfigure(0, weight=1)

        # 頂部彩色識別條
        ctk.CTkFrame(card, height=3, corner_radius=2, fg_color=accent).grid(
            row=0, column=0, padx=16, pady=(12, 8), sticky="ew"
        )

        # 標題列（向量圖示與標題文字緊密對齊，無系統 Emoji 留白間隔）
        clean_title = title.lstrip("⚠️ ").strip() or title
        ctk.CTkLabel(
            card,
            text=f" {clean_title}",
            image=self._dialog_icon,
            compound="left",
            text_color=THEME["text_primary"],
            font=_ui_font(15, bold=True),
            anchor="w",
        ).grid(row=1, column=0, padx=18, pady=(0, 8), sticky="w")

        # 內文
        ctk.CTkLabel(
            card,
            text=message,
            text_color="#CBD5E1",
            font=_ui_font(13),
            justify="left",
            wraplength=400,
            anchor="w",
        ).grid(row=2, column=0, padx=18, pady=(0, 16), sticky="w")

        # 按鈕列
        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.grid(row=3, column=0, padx=18, pady=(0, 14), sticky="e")

        if kind == "confirm":
            ctk.CTkButton(
                btn_row,
                text="確定執行",
                width=104,
                height=34,
                corner_radius=8,
                fg_color=accent,
                hover_color=THEME["accent_amber_hover"] if accent == THEME["accent_amber"] else THEME["accent_blue_hover"],
                text_color="#FFFFFF",
                font=_ui_font(13, bold=True),
                command=self._on_ok,
            ).pack(side="left", padx=(0, 8))

            ctk.CTkButton(
                btn_row,
                text="取消 / 否",
                width=96,
                height=34,
                corner_radius=8,
                fg_color=THEME["bg_elevated"],
                hover_color=THEME["border"],
                border_width=1,
                border_color=THEME["border"],
                text_color="#FFFFFF",
                font=_ui_font(13, bold=True),
                command=self._on_cancel,
            ).pack(side="left")
        else:
            ctk.CTkButton(
                btn_row,
                text="確定",
                width=96,
                height=34,
                corner_radius=8,
                fg_color=accent,
                hover_color=THEME["border"],
                text_color="#FFFFFF",
                font=_ui_font(13, bold=True),
                command=self._on_ok,
            ).pack(side="left")

        self.bind("<Return>", lambda _e: self._on_ok())
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self.update_idletasks()
        pw, ph = parent.winfo_width(), parent.winfo_height()
        px, py = parent.winfo_rootx(), parent.winfo_rooty()
        dw, dh = max(440, self.winfo_reqwidth()), self.winfo_reqheight()
        x = px + max(0, (pw - dw) // 2)
        y = py + max(0, (ph - dh) // 2)
        self.geometry(f"{dw}x{dh}+{x}+{y}")

        self.grab_set()
        self.focus_force()

    def _on_ok(self) -> None:
        self.result = True
        self.destroy()

    def _on_cancel(self) -> None:
        self.result = False
        self.destroy()


class _ModernMessageBox:
    """提供與 tkinter.messagebox 相容的呼叫介面，統一顯示現代深色彈窗。"""

    def __init__(self, parent: ctk.CTk) -> None:
        self._parent = parent

    def showinfo(self, title: str, message: str) -> None:
        dlg = ModernDialog(self._parent, title, message, kind="info")
        self._parent.wait_window(dlg)

    def showwarning(self, title: str, message: str) -> None:
        dlg = ModernDialog(self._parent, title, message, kind="warning")
        self._parent.wait_window(dlg)

    def showerror(self, title: str, message: str) -> None:
        dlg = ModernDialog(self._parent, title, message, kind="error")
        self._parent.wait_window(dlg)

    def askyesno(self, title: str, message: str, **_kwargs) -> bool:
        dlg = ModernDialog(self._parent, title, message, kind="confirm")
        self._parent.wait_window(dlg)
        return dlg.result


class AntivirusApp(ctk.CTk):
    """防毒掃描器主視窗。"""

    def __init__(
        self,
        engine: ScannerEngine | None = None,
        quarantine_manager: QuarantineManager | None = None,
        auto_scan_all: bool = False,
        settings_manager: SettingsManager | None = None,
    ) -> None:
        if os.name == "nt":
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "ObsidianX.SystemCenter.1"
                )
            except Exception:
                pass
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("ObsidianX — 系統效能、清理與防毒中心")
        self.geometry("1080x780")
        self.minsize(920, 640)
        self.configure(fg_color=THEME["bg_root"])
        self.messagebox = _ModernMessageBox(self)

        ico_path = _get_app_icon_path()
        if ico_path is not None:
            try:
                self.iconbitmap(str(ico_path))
                # CustomTkinter 在 Windows 會在建立後延遲套用預設圖示，故 200ms 後再強制覆寫一次
                self.after(200, lambda p=str(ico_path): self.iconbitmap(p))
            except Exception:
                pass

        self.engine = engine or ScannerEngine()
        self.quarantine = quarantine_manager or QuarantineManager()
        self.cleaner = JunkCleaner()
        self.monitor = SystemMonitor()
        self.fan_controller = AsusFanController()
        self.settings_manager = settings_manager or SettingsManager()
        self._saved_settings = self.settings_manager.load()
        self._active_op_mode: str = self._saved_settings.op_mode

        self._cancel_event: threading.Event | None = None
        self._scan_thread: threading.Thread | None = None
        self._last_findings: list[FileScanResult] = []
        self._last_progress_ts: float = 0.0
        self._is_indeterminate: bool = False

        self._junk_items: list[JunkFileItem] = []
        self._junk_vars: list[tuple[ctk.BooleanVar, JunkFileItem]] = []
        self._last_junk_progress_ts: float = 0.0

        self._perf_monitoring: bool = True
        self._perf_busy: bool = False
        self._perf_after_id: str | None = None
        self._perf_queue: queue.SimpleQueue = queue.SimpleQueue()
        self._auto_boost_busy: bool = False
        self._auto_boost_first_run: bool = True
        self._last_high_temp_alert_ts: float = 0.0
        self._high_temp_prompt_open: bool = False
        self._closing: bool = False
        self._proc_slots: list[tuple[ctk.CTkFrame, ctk.CTkLabel, ctk.CTkButton]] = []
        self._proc_slot_visible: list[bool] = []
        self._ui_cache: dict[str, tuple] = {}

        self._build_ui()
        self._apply_saved_settings(auto_scan_all=auto_scan_all)
        self._refresh_quarantine_list()
        self._center_window(1080, 780)
        self.after(60, self._recenter_win32)
        self._schedule_perf_poll()
        self._drain_perf_queue()

        if auto_scan_all:
            self.after(200, self._auto_start_all_drives)

    def _center_window(self, width: int = 1080, height: int = 780) -> None:
        """依螢幕工作區與 DPI 縮放調整視窗大小並置中於螢幕正中央。"""
        self.update_idletasks()
        scale = self._get_window_scaling() if hasattr(self, "_get_window_scaling") else 1.0
        if os.name == "nt":
            try:
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                work = wintypes.RECT()
                user32.SystemParametersInfoW(48, 0, ctypes.byref(work), 0)
                work_w = max(800, work.right - work.left)
                work_h = max(600, work.bottom - work.top)
                width = min(width, max(920, int((work_w - 32) / scale)))
                height = min(height, max(640, int((work_h - 32) / scale)))
                phys_w = int(round(width * scale))
                phys_h = int(round(height * scale))
                x = work.left + max(0, (work_w - phys_w) // 2)
                y = work.top + max(0, (work_h - phys_h) // 2)
                self.geometry(f"{width}x{height}+{x}+{y}")
                return
            except Exception:
                pass
        phys_w = int(round(width * scale))
        phys_h = int(round(height * scale))
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = max(0, (sw - phys_w) // 2)
        y = max(0, (sh - phys_h) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _recenter_win32(self) -> None:
        """視窗實際繪製後再以 Win32 外框座標精確置中於目前顯示器工作區。"""
        if self._closing or os.name != "nt":
            return
        try:
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            win_rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(win_rect)):
                return
            win_w = win_rect.right - win_rect.left
            win_h = win_rect.bottom - win_rect.top

            class _MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            hmon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                work = mi.rcWork
            else:
                work = wintypes.RECT()
                user32.SystemParametersInfoW(48, 0, ctypes.byref(work), 0)

            work_w = work.right - work.left
            work_h = work.bottom - work.top
            x = work.left + max(0, (work_w - win_w) // 2)
            y = work.top + max(0, (work_h - win_h) // 2)
            # SWP_NOSIZE (0x0001) | SWP_NOZORDER (0x0004) | SWP_NOACTIVATE (0x0010)
            user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)
        except Exception:
            pass

    def destroy(self) -> None:
        self._closing = True
        self._perf_monitoring = False
        self._save_current_settings()
        if self._perf_after_id is not None:
            try:
                self.after_cancel(self._perf_after_id)
            except Exception:
                pass
            self._perf_after_id = None
        super().destroy()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # 頂部狀態列
        header = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
        )
        header.grid(row=0, column=0, padx=18, pady=(16, 8), sticky="ew")
        header.grid_columnconfigure(2, weight=1)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.grid(row=0, column=0, padx=(18, 12), pady=10, sticky="w")

        title_row = ctk.CTkFrame(title_box, fg_color="transparent")
        title_row.pack(anchor="w")

        # 以極簡向量盾牌取代系統 Emoji 留白，讓 ObsidianX 緊貼盾牌右側
        shield_canvas = tk.Canvas(
            title_row,
            width=24,
            height=26,
            bg=THEME["bg_card"],
            highlightthickness=0,
            bd=0,
        )
        shield_canvas.create_polygon(
            12, 2, 22, 6, 21, 15, 12, 24, 3, 15, 2, 6,
            fill="#0F2942",
            outline=THEME["accent_cyan"],
            width=2,
            smooth=False,
        )
        shield_canvas.create_line(
            8, 13, 11, 16, 17, 9,
            fill=THEME["accent_cyan"],
            width=2,
            capstyle="round",
            joinstyle="round",
        )
        shield_canvas.pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            title_row,
            text="ObsidianX",
            text_color=THEME["text_primary"],
            font=_ui_font(22, bold=True),
        ).pack(side="left", padx=0)

        ctk.CTkLabel(
            title_box,
            text="SYSTEM PERFORMANCE & SECURITY SUITE",
            text_color="#64748B",
            font=_ui_font(10, bold=True),
        ).pack(anchor="w")

        # 程式圖標與標題旁：開機自動啟動開關
        self.startup_var = ctk.BooleanVar(value=is_startup_enabled())
        self.startup_switch = ctk.CTkSwitch(
            header,
            text="開機自動啟動",
            variable=self.startup_var,
            font=_ui_font(12, bold=True),
            text_color="#FFFFFF",
            progress_color=THEME["accent_cyan"],
            button_color="#FFFFFF",
            command=self._on_startup_toggle,
        )
        self.startup_switch.grid(row=0, column=1, padx=(4, 12), pady=10, sticky="w")

        self._header_dot_icon = _make_tab_icon("dot", 11, (52, 211, 153, 255))
        if is_admin():
            admin_badge = ctk.CTkFrame(
                header,
                corner_radius=16,
                fg_color=THEME["bg_elevated"],
                border_width=1,
                border_color=THEME["accent_green"],
            )
            admin_badge.grid(row=0, column=3, padx=(0, 10), pady=10, sticky="e")
            ctk.CTkLabel(
                admin_badge,
                text=" 系統管理員模式",
                image=self._header_dot_icon,
                compound="left",
                text_color=THEME["accent_green"],
                font=_ui_font(12, bold=True),
            ).pack(padx=12, pady=4)
        else:
            self._header_shield_icon = _make_tab_icon("shield", 15)
            self.admin_relaunch_btn = ctk.CTkButton(
                header,
                text_color_disabled="#FFFFFF",
                text=" 以管理員身分重啟",
                image=self._header_shield_icon,
                compound="left",
                anchor="center",
                width=164,
                height=30,
                corner_radius=8,
                fg_color=THEME["bg_elevated"],
                hover_color="#1B2E46",
                border_width=1,
                border_color=THEME["accent_blue"],
                text_color="#FFFFFF",
                font=_ui_font(12, bold=True),
                command=self._relaunch_as_admin,
            )
            self.admin_relaunch_btn.grid(row=0, column=3, padx=(0, 10), pady=10, sticky="e")

        rules_badge = ctk.CTkFrame(
            header,
            corner_radius=16,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        rules_badge.grid(row=0, column=4, padx=(0, 16), pady=10, sticky="e")

        total_rules = len(self.engine.yara_rule_files) + len(self.engine.hash_db)
        rules_info = f" 防護引擎就緒  |  已載入 {total_rules} 項安全規則"
        self.rules_lbl = ctk.CTkLabel(
            rules_badge,
            text=rules_info,
            image=self._header_dot_icon,
            compound="left",
            text_color=THEME["accent_green"],
            font=_ui_font(12, bold=True),
        )
        self.rules_lbl.pack(padx=14, pady=6)

        # 主分頁
        self.tabview = ctk.CTkTabview(
            self,
            corner_radius=12,
            fg_color=THEME["bg_card"],
            border_width=1,
            border_color=THEME["border"],
            segmented_button_fg_color=THEME["bg_elevated"],
            segmented_button_selected_color=THEME["accent_blue"],
            segmented_button_selected_hover_color=THEME["accent_blue_hover"],
            segmented_button_unselected_color=THEME["bg_elevated"],
            segmented_button_unselected_hover_color=THEME["border"],
            text_color=THEME["text_primary"],
            command=self._save_current_settings,
        )
        self.tabview.grid(row=1, column=0, padx=18, pady=(4, 2), sticky="nsew")
        self.tabview._segmented_button.configure(
            font=_ui_font(13, bold=True),
            height=36,
            text_color="#FFFFFF",
        )

        self._tab_icons = {
            " 效能監測與最佳化": _make_tab_icon("perf"),
            " 垃圾清理": _make_tab_icon("clean"),
            " 掃描中心": _make_tab_icon("scan"),
            " 隔離區管理": _make_tab_icon("quar"),
        }
        self._btn_icons = {
            "rocket": _make_tab_icon("rocket", 15),
            "snow": _make_tab_icon("snow", 15),
            "balance": _make_tab_icon("balance", 15),
            "leaf": _make_tab_icon("leaf", 15),
            "bolt": _make_tab_icon("bolt", 15),
            "turbo": _make_tab_icon("turbo", 15),
            "play": _make_tab_icon("play", 14),
            "shield": _make_tab_icon("shield", 15),
            "refresh": _make_tab_icon("refresh", 15),
            "fan": _make_tab_icon("fan", 16),
            "op_windows": _make_tab_icon("op_windows", 24),
            "op_silent": _make_tab_icon("op_silent", 24),
            "op_perf": _make_tab_icon("op_perf", 24),
            "op_turbo": _make_tab_icon("op_turbo", 24),
            "thermometer": _make_tab_icon("thermometer", 15),
            "lock": _make_tab_icon("quar", 14),
            "dot_green": _make_tab_icon("dot", 11, (52, 211, 153, 255)),
            "folder": _make_tab_icon("folder", 15, (148, 163, 184, 255)),
            "check_green": _make_tab_icon("check", 16, (74, 222, 128, 255)),
            "warn_amber": _make_tab_icon("warn", 16, (251, 191, 36, 255)),
            "info_cyan": _make_tab_icon("info", 15, (56, 189, 248, 255)),
            "bolt_green": _make_tab_icon("bolt", 14, (52, 211, 153, 255)),
            "fan_cyan": _make_tab_icon("fan", 14, (56, 189, 248, 255)),
        }

        self.perf_tab = self.tabview.add(" 效能監測與最佳化")
        self.clean_tab = self.tabview.add(" 垃圾清理")
        self.scan_tab = self.tabview.add(" 掃描中心")
        self.quar_tab = self.tabview.add(" 隔離區管理")

        # 統一四個分頁按鈕寬度、置中對齊並掛載純白向量圖示
        for tab_name, btn in self.tabview._segmented_button._buttons_dict.items():
            btn.configure(
                image=self._tab_icons[tab_name],
                compound="left",
                width=195,
                anchor="center",
            )

        self._build_perf_tab()
        self._build_clean_tab()
        self._build_scan_tab()
        self._build_quarantine_tab()

        # 右下角版本標記（測試版自動標註 Beta Version 1.0，正式版顯示 Version 1.0）
        is_prod_install = "programs\\obsidianx" in str(Path(__file__).resolve()).lower()
        ver_text = "Version 1.0" if is_prod_install else "Beta Version 1.0"
        self.version_lbl = ctk.CTkLabel(
            self,
            text=ver_text,
            text_color="#64748B",
            font=_ui_font(11, bold=True),
            height=18,
            anchor="e",
        )
        self.version_lbl.grid(row=2, column=0, padx=22, pady=(0, 8), sticky="e")

    def _build_scan_tab(self) -> None:
        self.scan_tab.grid_columnconfigure(0, weight=1)
        self.scan_tab.grid_rowconfigure(3, weight=1)

        # 目標選擇列
        target_frame = ctk.CTkFrame(
            self.scan_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        target_frame.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        target_frame.grid_columnconfigure(0, weight=1)

        self.target_entry = ctk.CTkEntry(
            target_frame,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_root"],
            border_color=THEME["border"],
            font=_ui_font(13),
            placeholder_text="請選擇要掃描的資料夾或檔案路徑...",
        )
        self.target_entry.grid(row=0, column=0, padx=(12, 8), pady=12, sticky="ew")

        ctk.CTkButton(
            target_frame,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="選資料夾",
            width=92,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(13, bold=True),
            command=self._choose_folder,
        ).grid(row=0, column=1, padx=4, pady=12)
        ctk.CTkButton(
            target_frame,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="選檔案",
            width=82,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(13, bold=True),
            command=self._choose_file,
        ).grid(row=0, column=2, padx=4, pady=12)
        self.all_drives_btn = ctk.CTkButton(
            target_frame,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="掃描全部磁碟",
            width=120,
            height=36,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=_ui_font(13, bold=True),
            command=self._start_all_drives_scan,
        )
        self.all_drives_btn.grid(row=0, column=3, padx=(4, 12), pady=12)

        # 操作與選項列（卡片化提升層次與操作順手度）
        ctrl_frame = ctk.CTkFrame(
            self.scan_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        ctrl_frame.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="ew")
        ctrl_frame.grid_columnconfigure(1, weight=1)

        self.recursive_var = ctk.BooleanVar(value=True)
        self.recursive_chk = ctk.CTkCheckBox(
            ctrl_frame,
            text="包含所有子資料夾",
            variable=self.recursive_var,
            font=_ui_font(13, bold=True),
            text_color=THEME["text_primary"],
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            checkmark_color="#FFFFFF",
        )
        self.recursive_chk.grid(row=0, column=0, padx=14, pady=10, sticky="w")

        btn_box = ctk.CTkFrame(ctrl_frame, fg_color="transparent")
        btn_box.grid(row=0, column=2, padx=10, pady=8, sticky="e")

        self.scan_btn = ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text=" 開始掃描",
            image=self._btn_icons["play"],
            compound="left",
            anchor="center",
            width=114,
            height=36,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=_ui_font(13, bold=True),
            command=self._start_scan,
        )
        self.scan_btn.pack(side="left", padx=4)

        self.quar_all_btn = ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="全部隔離",
            width=96,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(13, bold=True),
            state="disabled",
            command=self._quarantine_all_findings,
        )
        self.quar_all_btn.pack(side="left", padx=4)

        self.cancel_btn = ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="停止",
            width=80,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(13, bold=True),
            state="disabled",
            command=self._cancel_scan,
        )
        self.cancel_btn.pack(side="left", padx=4)

        # 將「自動偵測並隔離」置於最右邊，以低調深靛藍與一般按鈕做優雅區分
        self.auto_quarantine_btn = ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text=" 自動偵測並隔離",
            image=self._btn_icons["bolt"],
            compound="left",
            anchor="center",
            width=148,
            height=36,
            corner_radius=8,
            fg_color="#1B2E46",
            hover_color="#254061",
            border_width=1,
            border_color="#3B6B9C",
            font=_ui_font(13, bold=True),
            command=self._auto_detect_and_quarantine,
        )
        self.auto_quarantine_btn.pack(side="left", padx=(4, 0))

        # 進度與摘要
        prog_frame = ctk.CTkFrame(
            self.scan_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        prog_frame.grid(row=2, column=0, padx=10, pady=(0, 10), sticky="ew")
        prog_frame.grid_columnconfigure(0, weight=1)

        self.status_lbl = ctk.CTkLabel(
            prog_frame,
            text="就緒，等待開始掃描。",
            text_color=THEME["text_primary"],
            font=_ui_font(13),
            anchor="w",
        )
        self.status_lbl.grid(row=0, column=0, padx=14, pady=(10, 6), sticky="ew")

        self.progress_bar = ctk.CTkProgressBar(
            prog_frame,
            height=8,
            corner_radius=4,
            fg_color=THEME["bg_root"],
            progress_color=THEME["accent_blue"],
        )
        self.progress_bar.set(0)
        self.progress_bar.grid(row=1, column=0, padx=14, pady=(0, 12), sticky="ew")

        # 威脅結果清單
        self.results_scroll = ctk.CTkScrollableFrame(
            self.scan_tab,
            border_width=1,
            border_color=THEME["border"],
            label_fg_color=THEME["bg_elevated"],
            label_text="偵測結果",
            label_font=_ui_font(13, bold=True),
            fg_color=THEME["bg_root"],
            corner_radius=10,
        )
        self.results_scroll.grid(row=3, column=0, padx=10, pady=(0, 8), sticky="nsew")
        self.results_scroll.grid_columnconfigure(0, weight=1)

    def _build_quarantine_tab(self) -> None:
        self.quar_tab.grid_columnconfigure(0, weight=1)
        self.quar_tab.grid_rowconfigure(1, weight=1)

        top_bar = ctk.CTkFrame(
            self.quar_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        top_bar.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        top_bar.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top_bar,
            text=f" 隔離目錄：{self.quarantine.quarantine_dir}",
            image=self._btn_icons["folder"],
            compound="left",
            text_color=THEME["text_muted"],
            font=_ui_font(12, mono=True),
            anchor="w",
        ).grid(row=0, column=0, padx=14, pady=10, sticky="w")

        ctk.CTkButton(
            top_bar,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text=" 重新整理",
            image=self._btn_icons["refresh"],
            compound="left",
            anchor="center",
            width=116,
            height=34,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(13, bold=True),
            command=self._refresh_quarantine_list,
        ).grid(row=0, column=1, padx=12, pady=8, sticky="e")

        self.quar_scroll = ctk.CTkScrollableFrame(
            self.quar_tab,
            border_width=1,
            border_color=THEME["border"],
            label_fg_color=THEME["bg_elevated"],
            label_text="已隔離檔案",
            label_font=_ui_font(13, bold=True),
            fg_color=THEME["bg_root"],
            corner_radius=10,
        )
        self.quar_scroll.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
        self.quar_scroll.grid_columnconfigure(0, weight=1)

    def _build_clean_tab(self) -> None:
        self.clean_tab.grid_columnconfigure(0, weight=1)
        self.clean_tab.grid_rowconfigure(2, weight=1)

        # 上方目標與掃描控制列
        top_frame = ctk.CTkFrame(
            self.clean_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        top_frame.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        top_frame.grid_columnconfigure(0, weight=1)

        self.clean_target_entry = ctk.CTkEntry(
            top_frame,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_root"],
            border_color=THEME["border"],
            font=_ui_font(13),
            placeholder_text="留空或點右側按鈕掃描系統暫存／快取，也可指定資料夾...",
        )
        self.clean_target_entry.grid(row=0, column=0, padx=(12, 6), pady=12, sticky="ew")

        ctk.CTkButton(
            top_frame,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="選資料夾",
            width=90,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(13, bold=True),
            command=self._choose_clean_folder,
        ).grid(row=0, column=1, padx=4, pady=12)

        self.clean_scan_folder_btn = ctk.CTkButton(
            top_frame,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="掃描指定路徑",
            width=112,
            height=36,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=_ui_font(13, bold=True),
            command=lambda: self._start_junk_scan(system_mode=False),
        )
        self.clean_scan_folder_btn.grid(row=0, column=2, padx=4, pady=12)

        self.clean_scan_sys_btn = ctk.CTkButton(
            top_frame,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="掃描系統暫存",
            width=120,
            height=36,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            font=_ui_font(13, bold=True),
            command=lambda: self._start_junk_scan(system_mode=True),
        )
        self.clean_scan_sys_btn.grid(row=0, column=3, padx=(4, 12), pady=12)

        # 統計與手動操作列（卡片化對齊）
        action_frame = ctk.CTkFrame(
            self.clean_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        action_frame.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="ew")
        action_frame.grid_columnconfigure(0, weight=1)

        self.clean_status_lbl = ctk.CTkLabel(
            action_frame,
            text="尚未掃描垃圾檔案（不會自動刪除，請先掃描並手動勾選）。",
            text_color=THEME["text_primary"],
            font=_ui_font(13),
            anchor="w",
        )
        self.clean_status_lbl.grid(row=0, column=0, padx=14, pady=10, sticky="w")

        btn_box = ctk.CTkFrame(action_frame, fg_color="transparent")
        btn_box.grid(row=0, column=1, padx=10, pady=8, sticky="e")

        ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="全選",
            width=68,
            height=34,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(12, bold=True),
            command=lambda: self._set_all_junk_selected(True),
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="全不選",
            width=76,
            height=34,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(12, bold=True),
            command=lambda: self._set_all_junk_selected(False),
        ).pack(side="left", padx=4)

        self.clean_delete_btn = ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="手動刪除已勾選",
            width=128,
            height=34,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(13, bold=True),
            state="disabled",
            command=self._delete_selected_junk,
        )
        self.clean_delete_btn.pack(side="left", padx=(6, 4))

        self.clean_auto_btn = ctk.CTkButton(
            btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text=" 自動偵測並清除",
            image=self._btn_icons["bolt"],
            compound="left",
            anchor="center",
            width=146,
            height=34,
            corner_radius=8,
            fg_color="#1B2E46",
            hover_color="#254061",
            border_width=1,
            border_color="#3B6B9C",
            font=_ui_font(13, bold=True),
            command=self._auto_detect_and_clean,
        )
        self.clean_auto_btn.pack(side="left", padx=(4, 0))

        self.clean_scroll = ctk.CTkScrollableFrame(
            self.clean_tab,
            border_width=1,
            border_color=THEME["border"],
            label_fg_color=THEME["bg_elevated"],
            label_text="偵測到的不需要／垃圾檔案（依大小排序）",
            label_font=_ui_font(13, bold=True),
            fg_color=THEME["bg_root"],
            corner_radius=10,
        )
        self.clean_scroll.grid(row=2, column=0, padx=10, pady=(0, 10), sticky="nsew")
        self.clean_scroll.grid_columnconfigure(0, weight=1)

    def _choose_folder(self) -> None:
        path = filedialog.askdirectory(title="選擇要掃描的資料夾")
        if path:
            self.target_entry.delete(0, "end")
            self.target_entry.insert(0, path)

    def _choose_file(self) -> None:
        path = filedialog.askopenfilename(title="選擇要掃描的檔案")
        if path:
            self.target_entry.delete(0, "end")
            self.target_entry.insert(0, path)

    def _prepare_scan_ui(self, status_text: str, indeterminate: bool = False) -> None:
        self._clear_results_list()
        self._last_findings = []
        self._last_progress_ts = 0.0
        self.quar_all_btn.configure(state="disabled")
        self.scan_btn.configure(state="disabled")
        self.all_drives_btn.configure(state="disabled")
        self.auto_quarantine_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self._is_indeterminate = indeterminate
        if indeterminate:
            self.progress_bar.configure(mode="indeterminate")
            self.progress_bar.start()
        else:
            self.progress_bar.configure(mode="determinate")
            self.progress_bar.set(0)
        self.status_lbl.configure(text=status_text)

    def _restore_scan_controls(self) -> None:
        if self._is_indeterminate:
            self.progress_bar.stop()
            self.progress_bar.configure(mode="determinate")
            self._is_indeterminate = False
        self.scan_btn.configure(state="normal")
        self.all_drives_btn.configure(state="normal")
        self.auto_quarantine_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")

    def _auto_start_all_drives(self) -> None:
        """開機自動掃描模式：將視窗帶至前景並開始全磁碟掃描。"""
        self.deiconify()
        self.lift()
        self.focus_force()
        self.tabview.set(" 掃描中心")
        self._start_all_drives_scan()

    def _start_all_drives_scan(self) -> None:
        drives = get_all_drives()
        if not drives:
            self.messagebox.showerror("錯誤", "找不到任何可掃描的磁碟機。")
            return
        self.target_entry.delete(0, "end")
        self.target_entry.insert(0, ", ".join(str(d) for d in drives))
        self._prepare_scan_ui(
            f"正在進行全磁碟掃描（{', '.join(str(d) for d in drives)}）...",
            indeterminate=True,
        )

        self._cancel_event = threading.Event()
        recursive = self.recursive_var.get()

        def worker() -> None:
            try:
                summary = self.engine.scan_paths(
                    drives,
                    recursive=recursive,
                    progress_cb=self._on_scan_progress,
                    cancel_event=self._cancel_event,
                )
                self._post_ui(lambda s=summary: self._on_scan_complete(s))
            except Exception as exc:
                msg = str(exc)
                self._post_ui(lambda m=msg: self._on_scan_error(m))

        self._scan_thread = threading.Thread(target=worker, daemon=True)
        self._scan_thread.start()

    def _start_scan(self) -> None:
        target = self.target_entry.get().strip()
        if not target:
            self.messagebox.showwarning("提醒", "請先選擇要掃描的資料夾或檔案。")
            return
        if not Path(target).exists():
            self.messagebox.showerror("錯誤", f"找不到路徑：\n{target}")
            return

        self._prepare_scan_ui("正在收集檔案並掃描...", indeterminate=False)

        self._cancel_event = threading.Event()
        recursive = self.recursive_var.get()

        def worker() -> None:
            try:
                summary = self.engine.scan_path(
                    target,
                    recursive=recursive,
                    progress_cb=self._on_scan_progress,
                    cancel_event=self._cancel_event,
                )
                self._post_ui(lambda s=summary: self._on_scan_complete(s))
            except Exception as exc:
                msg = str(exc)
                self._post_ui(lambda m=msg: self._on_scan_error(m))

        self._scan_thread = threading.Thread(target=worker, daemon=True)
        self._scan_thread.start()

    def _auto_detect_and_quarantine(self) -> None:
        """自動偵測威脅並立即移入隔離區（執行前跳出防誤觸確認提醒）。"""
        raw = self.target_entry.get().strip()
        if raw and Path(raw).exists():
            scope_desc = f"指定目標：\n{raw}"
            use_all_drives = False
        else:
            drives = get_all_drives()
            if not drives:
                self.messagebox.showerror("錯誤", "找不到任何可掃描的磁碟機。")
                return
            scope_desc = f"全部磁碟（{', '.join(str(d) for d in drives)}）"
            use_all_drives = True

        confirmed = self.messagebox.askyesno(
            "⚠️ 防誤觸確認：自動偵測並隔離",
            f"即將掃描「{scope_desc}」，\n"
            "若偵測到任何威脅檔案，系統將「直接自動移入隔離區」。\n"
            "（被隔離的檔案可在『隔離區管理』分頁隨時還原或刪除）\n\n"
            "確定要立即執行自動偵測並隔離嗎？",
            icon="warning",
        )
        if not confirmed:
            return

        if use_all_drives:
            self.target_entry.delete(0, "end")
            self.target_entry.insert(0, ", ".join(str(d) for d in drives))
            self._prepare_scan_ui(
                f"自動偵測並隔離中（{', '.join(str(d) for d in drives)}）...",
                indeterminate=True,
            )
        else:
            self._prepare_scan_ui("自動偵測並隔離中...", indeterminate=False)

        self._cancel_event = threading.Event()
        recursive = self.recursive_var.get()

        def worker() -> None:
            try:
                if use_all_drives:
                    summary = self.engine.scan_paths(
                        drives,
                        recursive=recursive,
                        progress_cb=self._on_scan_progress,
                        cancel_event=self._cancel_event,
                    )
                else:
                    summary = self.engine.scan_path(
                        raw,
                        recursive=recursive,
                        progress_cb=self._on_scan_progress,
                        cancel_event=self._cancel_event,
                    )

                quarantined_count = 0
                failed_count = 0
                for finding in summary.findings:
                    if not Path(finding.path).exists():
                        continue
                    threat_names = ", ".join(m.rule_name for m in finding.matches)
                    try:
                        self.quarantine.quarantine_file(
                            finding.path, threat_name=threat_names
                        )
                        quarantined_count += 1
                    except OSError:
                        failed_count += 1

                def finish_ui() -> None:
                    self._on_scan_complete(summary)
                    self._refresh_quarantine_list()
                    if summary.findings:
                        self.quar_all_btn.configure(state="disabled")
                        msg = (
                            f"自動偵測並隔離完成！\n"
                            f"發現威脅：{summary.infected_files} 個\n"
                            f"已自動隔離：{quarantined_count} 個"
                        )
                        if failed_count:
                            msg += f"\n另有 {failed_count} 個檔案因系統鎖定或權限不足未能隔離。"
                        self.messagebox.showinfo("自動隔離完成", msg)
                    elif not summary.cancelled:
                        self.messagebox.showinfo("掃描完成", "未偵測到任何威脅檔案。")

                self._post_ui(finish_ui)
            except Exception as exc:
                msg = str(exc)
                self._post_ui(lambda m=msg: self._on_scan_error(m))

        self._scan_thread = threading.Thread(target=worker, daemon=True)
        self._scan_thread.start()

    def _cancel_scan(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
            self.status_lbl.configure(text="正在取消掃描...")
            self.cancel_btn.configure(state="disabled")

    def _on_scan_progress(self, current: int, total: int, filepath: str) -> None:
        now = time.monotonic()
        # 節流 UI 更新頻率，避免全磁碟掃描大量檔案時阻塞主執行緒
        if total == 0 and (now - self._last_progress_ts) < 0.08:
            return
        self._last_progress_ts = now

        short_name = Path(filepath).name
        if total > 0:
            ratio = current / total
            msg = f"掃描中 ({current}/{total})：{short_name}"
            self._post_ui(
                lambda r=ratio, m=msg: (
                    self.progress_bar.set(r),
                    self.status_lbl.configure(text=m),
                )
            )
        else:
            msg = f"全磁碟掃描中（已檢查 {current} 個檔案）：{short_name}"
            self._post_ui(lambda m=msg: self.status_lbl.configure(text=m))

    def _on_scan_error(self, message: str) -> None:
        self._restore_scan_controls()
        self.status_lbl.configure(text=f"掃描失敗：{message}")
        self.messagebox.showerror("掃描錯誤", message)

    def _on_scan_complete(self, summary: ScanSummary) -> None:
        self._restore_scan_controls()
        self.progress_bar.set(1.0 if not summary.cancelled else self.progress_bar.get())

        state_text = "已取消" if summary.cancelled else "掃描完成"
        self.status_lbl.configure(
            text=(
                f"{state_text} | 已掃描: {summary.scanned_files}/{summary.total_files} "
                f"| 發現威脅: {summary.infected_files} "
                f"| 錯誤: {summary.error_count} "
                f"| 耗時: {summary.duration_seconds:.2f}s"
            )
        )

        self._last_findings = summary.findings
        if not summary.findings:
            ok_lbl = ctk.CTkLabel(
                self.results_scroll,
                text=" 未偵測到任何威脅。",
                image=self._btn_icons["check_green"],
                compound="left",
                text_color="#4ade80",
                font=ctk.CTkFont(size=14, weight="bold"),
            )
            ok_lbl.grid(row=0, column=0, padx=10, pady=18, sticky="w")
            return

        self.quar_all_btn.configure(state="normal")
        for idx, finding in enumerate(summary.findings):
            self._render_finding_row(idx, finding)

    def _render_finding_row(self, idx: int, finding: FileScanResult) -> None:
        card = ctk.CTkFrame(self.results_scroll)
        card.grid(row=idx, column=0, padx=6, pady=6, sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        rules_text = ", ".join(
            f"{m.rule_name} [{m.source}/{m.severity}]" for m in finding.matches
        )
        info_lbl = ctk.CTkLabel(
            card,
            text=f" {finding.path}\n命中規則：{rules_text}",
            image=self._btn_icons["warn_amber"],
            compound="left",
            justify="left",
            anchor="w",
        )
        info_lbl.grid(row=0, column=0, padx=12, pady=10, sticky="w")

        threat_names = ", ".join(m.rule_name for m in finding.matches)
        quar_btn = ctk.CTkButton(
            card,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
            text="隔離",
            width=80,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            font=_ui_font(12, bold=True),
        )
        quar_btn.configure(
            command=lambda p=finding.path, t=threat_names, b=quar_btn: self._quarantine_single(
                p, t, b
            )
        )
        quar_btn.grid(row=0, column=1, padx=12, pady=10, sticky="e")

    def _quarantine_single(
        self, file_path: str, threat_name: str, button: ctk.CTkButton
    ) -> None:
        try:
            self.quarantine.quarantine_file(file_path, threat_name=threat_name)
            button.configure(text="已隔離", state="disabled", fg_color="#475569")
            self._refresh_quarantine_list()
        except Exception as exc:
            self.messagebox.showerror("隔離失敗", str(exc))

    def _quarantine_all_findings(self) -> None:
        findings = list(self._last_findings)
        if not findings:
            return
        self.quar_all_btn.configure(state="disabled")
        self.status_lbl.configure(text="正在將威脅檔案移入隔離區...")

        def worker() -> None:
            count = 0
            for finding in findings:
                if not Path(finding.path).exists():
                    continue
                threat_names = ", ".join(m.rule_name for m in finding.matches)
                try:
                    self.quarantine.quarantine_file(finding.path, threat_name=threat_names)
                    count += 1
                except OSError:
                    pass

            def finish_ui() -> None:
                self.status_lbl.configure(text=f"已完成隔離，共處理 {count} 個威脅檔案。")
                self._refresh_quarantine_list()
                self.messagebox.showinfo("完成", f"已將 {count} 個威脅檔案移入隔離區。")

            self._post_ui(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _clear_results_list(self) -> None:
        for widget in self.results_scroll.winfo_children():
            widget.destroy()

    def _refresh_quarantine_list(self) -> None:
        for widget in self.quar_scroll.winfo_children():
            widget.destroy()

        items = self.quarantine.list_items()
        if not items:
            ctk.CTkLabel(
                self.quar_scroll,
                text="隔離區目前為空。",
                text_color="#94a3b8",
            ).grid(row=0, column=0, padx=10, pady=18, sticky="w")
            return

        for idx, item in enumerate(items):
            card = ctk.CTkFrame(self.quar_scroll)
            card.grid(row=idx, column=0, padx=6, pady=6, sticky="ew")
            card.grid_columnconfigure(0, weight=1)

            desc = (
                f"[{item.item_id}] {item.threat_name}\n"
                f"原路徑：{item.original_path} | 時間：{item.quarantined_at[:19]}"
            )
            ctk.CTkLabel(card, text=desc, justify="left", anchor="w").grid(
                row=0, column=0, padx=12, pady=10, sticky="w"
            )

            btn_box = ctk.CTkFrame(card, fg_color="transparent")
            btn_box.grid(row=0, column=1, padx=10, pady=10, sticky="e")

            ctk.CTkButton(
                btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
                text="還原",
                width=70,
                command=lambda iid=item.item_id: self._restore_quarantine(iid),
            ).pack(side="left", padx=4)

            ctk.CTkButton(
                btn_box,
            text_color_disabled="#FFFFFF",
            text_color="#FFFFFF",
                text="刪除",
                width=70,
                fg_color="#dc2626",
                hover_color="#b91c1c",
                command=lambda iid=item.item_id: self._delete_quarantine(iid),
            ).pack(side="left", padx=4)

    def _restore_quarantine(self, item_id: str) -> None:
        try:
            dest = self.quarantine.restore_item(item_id)
            self._refresh_quarantine_list()
            self.messagebox.showinfo("已還原", f"檔案已還原至：\n{dest}")
        except Exception as exc:
            self.messagebox.showerror("還原失敗", str(exc))

    def _delete_quarantine(self, item_id: str) -> None:
        if not self.messagebox.askyesno("確認刪除", "確定要永久刪除此隔離檔案嗎？"):
            return
        try:
            self.quarantine.delete_item(item_id)
            self._refresh_quarantine_list()
        except Exception as exc:
            self.messagebox.showerror("刪除失敗", str(exc))

    def _choose_clean_folder(self) -> None:
        path = filedialog.askdirectory(title="選擇要掃描垃圾檔案的資料夾")
        if path:
            self.clean_target_entry.delete(0, "end")
            self.clean_target_entry.insert(0, path)

    def _set_junk_buttons_state(self, scanning: bool) -> None:
        state = "disabled" if scanning else "normal"
        self.clean_scan_sys_btn.configure(state=state)
        self.clean_scan_folder_btn.configure(state=state)
        self.clean_auto_btn.configure(state=state)

    def _start_junk_scan(self, system_mode: bool) -> None:
        targets: list[Path | str] | None = None
        if not system_mode:
            raw = self.clean_target_entry.get().strip()
            if not raw:
                self.messagebox.showwarning("提醒", "請先選擇資料夾，或直接點「掃描系統暫存」。")
                return
            if not Path(raw).exists():
                self.messagebox.showerror("錯誤", f"找不到路徑：\n{raw}")
                return
            targets = [raw]

        for widget in self.clean_scroll.winfo_children():
            widget.destroy()
        self._junk_items = []
        self._junk_vars = []
        self._last_junk_progress_ts = 0.0
        self.clean_delete_btn.configure(state="disabled")
        self._set_junk_buttons_state(scanning=True)
        self.clean_status_lbl.configure(text="正在偵測不需要／垃圾檔案...")

        def on_progress(count: int, filepath: str) -> None:
            now = time.monotonic()
            if (now - self._last_junk_progress_ts) < 0.08:
                return
            self._last_junk_progress_ts = now
            short = Path(filepath).name
            self._post_ui(
                lambda c=count, s=short: self.clean_status_lbl.configure(
                    text=f"偵測中（已檢查 {c} 個檔案）：{s}"
                )
            )

        def worker() -> None:
            try:
                summary = self.cleaner.scan_targets(
                    targets=targets,
                    system_mode=system_mode,
                    progress_cb=on_progress,
                )
                self._post_ui(lambda s=summary: self._on_junk_scan_complete(s))
            except Exception as exc:
                msg = str(exc)
                self._post_ui(lambda m=msg: self._on_junk_scan_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_junk_scan_error(self, message: str) -> None:
        self._set_junk_buttons_state(scanning=False)
        self.clean_status_lbl.configure(text=f"偵測失敗：{message}")
        self.messagebox.showerror("垃圾掃描錯誤", message)

    def _on_junk_scan_complete(self, summary: JunkScanSummary) -> None:
        self._set_junk_buttons_state(scanning=False)
        self._junk_items = summary.items
        self._junk_vars = []

        if not summary.items:
            self.clean_status_lbl.configure(text="掃描完成，未發現可清理的垃圾檔案。")
            ctk.CTkLabel(
                self.clean_scroll,
                text=" 目前沒有偵測到不需要的垃圾或暫存檔案。",
                image=self._btn_icons["check_green"],
                compound="left",
                text_color="#4ade80",
                font=ctk.CTkFont(size=14, weight="bold"),
            ).grid(row=0, column=0, padx=10, pady=18, sticky="w")
            return

        # 限制 UI 一次最多渲染前 200 筆（已依大小由大到小排序），維持流暢度
        display_limit = 200
        display_items = summary.items[:display_limit]

        for idx, item in enumerate(display_items):
            var = ctk.BooleanVar(value=True)
            self._junk_vars.append((var, item))

            row = ctk.CTkFrame(self.clean_scroll)
            row.grid(row=idx, column=0, padx=6, pady=4, sticky="ew")
            row.grid_columnconfigure(1, weight=1)

            chk = ctk.CTkCheckBox(
                row,
                text="",
                variable=var,
                width=24,
                fg_color=THEME["accent_blue"],
                hover_color=THEME["accent_blue_hover"],
                checkmark_color="#FFFFFF",
                command=self._update_junk_selection_label,
            )
            chk.grid(row=0, column=0, padx=(10, 4), pady=8)

            info = (
                f"[{item.category}] {format_size(item.size_bytes)} — {item.reason}\n"
                f"{item.path}"
            )
            ctk.CTkLabel(row, text=info, justify="left", anchor="w").grid(
                row=0, column=1, padx=6, pady=8, sticky="w"
            )

        if len(summary.items) > display_limit:
            ctk.CTkLabel(
                self.clean_scroll,
                text=f"（僅顯示前 {display_limit} 筆最大檔案，共 {len(summary.items)} 筆）",
                text_color="#94a3b8",
            ).grid(row=display_limit, column=0, padx=10, pady=8, sticky="w")

        self.clean_delete_btn.configure(state="normal")
        self._update_junk_selection_label()

    def _set_all_junk_selected(self, value: bool) -> None:
        for var, _ in self._junk_vars:
            var.set(value)
        self._update_junk_selection_label()

    def _update_junk_selection_label(self) -> None:
        total_count = len(self._junk_items)
        total_size = sum(item.size_bytes for item in self._junk_items)
        selected = [item for var, item in self._junk_vars if var.get()]
        sel_size = sum(item.size_bytes for item in selected)

        self.clean_status_lbl.configure(
            text=(
                f"共偵測 {total_count} 個垃圾檔（{format_size(total_size)}）| "
                f"已勾選 {len(selected)} 個（{format_size(sel_size)}）"
            )
        )
        self.clean_delete_btn.configure(
            state="normal" if selected else "disabled"
        )

    def _delete_selected_junk(self) -> None:
        selected = [item for var, item in self._junk_vars if var.get()]
        if not selected:
            self.messagebox.showinfo("提示", "請先勾選要刪除的檔案。")
            return

        total_sel_bytes = sum(item.size_bytes for item in selected)
        confirmed = self.messagebox.askyesno(
            "確認手動刪除",
            f"確定要永久刪除已勾選的 {len(selected)} 個不需要的檔案嗎？\n"
            f"預計可釋放空間：{format_size(total_sel_bytes)}\n\n"
            "（注意：正在被系統或程式使用的檔案會自動略過。）",
        )
        if not confirmed:
            return

        self._set_junk_buttons_state(scanning=True)
        self.clean_delete_btn.configure(state="disabled")
        self.clean_status_lbl.configure(text=f"正在刪除已勾選的 {len(selected)} 個垃圾檔案...")
        selected_paths = [item.path for item in selected]

        def worker() -> None:
            result = self.cleaner.delete_items(selected_paths)
            deleted_paths = set(selected_paths) - {f["path"] for f in result.failed}
            remaining = [item for item in self._junk_items if item.path not in deleted_paths]

            def finish_ui() -> None:
                self._set_junk_buttons_state(scanning=False)
                msg = (
                    f"已成功刪除 {result.deleted_count} 個檔案，"
                    f"釋放 {format_size(result.freed_bytes)}。"
                )
                if result.failed:
                    msg += f"\n另有 {len(result.failed)} 個檔案因鎖定或權限不足已略過。"
                self.messagebox.showinfo("清理完成", msg)

                refreshed = JunkScanSummary(
                    targets=[],
                    total_junk_files=len(remaining),
                    total_size_bytes=sum(i.size_bytes for i in remaining),
                    items=remaining,
                )
                for widget in self.clean_scroll.winfo_children():
                    widget.destroy()
                self._on_junk_scan_complete(refreshed)

            self._post_ui(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _auto_detect_and_clean(self) -> None:
        """一鍵自動偵測垃圾檔案並直接清除（執行前跳出防誤觸確認提醒）。"""
        raw = self.clean_target_entry.get().strip()
        if raw:
            if not Path(raw).exists():
                self.messagebox.showerror("錯誤", f"找不到路徑：\n{raw}")
                return
            scope_desc = f"指定資料夾：\n{raw}"
            targets: list[Path | str] | None = [raw]
            system_mode = False
        else:
            scope_desc = "系統暫存與快取目錄（%TEMP%、Windows Temp 等）"
            targets = None
            system_mode = True

        confirmed = self.messagebox.askyesno(
            "⚠️ 防誤觸確認：自動偵測並清除",
            f"即將自動掃描「{scope_desc}」，\n"
            "並「直接永久刪除」所有偵測到的不需要／垃圾檔案（無法復原）。\n\n"
            "若只想先查看清單再手動挑選，請點「否」並改用掃描按鈕。\n\n"
            "確定要立即執行自動偵測並清除嗎？",
            icon="warning",
        )
        if not confirmed:
            return

        for widget in self.clean_scroll.winfo_children():
            widget.destroy()
        self._junk_items = []
        self._junk_vars = []
        self._last_junk_progress_ts = 0.0
        self.clean_delete_btn.configure(state="disabled")
        self._set_junk_buttons_state(scanning=True)
        self.clean_status_lbl.configure(text="正在自動偵測並準備清除垃圾檔案...")

        def worker() -> None:
            try:
                summary = self.cleaner.scan_targets(
                    targets=targets,
                    system_mode=system_mode,
                )
                if not summary.items:
                    self._post_ui(lambda s=summary: self._on_junk_scan_complete(s))
                    return

                del_result = self.cleaner.delete_items(
                    [item.path for item in summary.items]
                )
                failed_paths = {f["path"] for f in del_result.failed}
                remaining = [
                    item for item in summary.items if item.path in failed_paths
                ]
                refreshed = JunkScanSummary(
                    targets=summary.targets,
                    total_junk_files=len(remaining),
                    total_size_bytes=sum(i.size_bytes for i in remaining),
                    items=remaining,
                )

                def finish_ui() -> None:
                    self._on_junk_scan_complete(refreshed)
                    msg = (
                        f"自動清理完成！\n"
                        f"共偵測：{summary.total_junk_files} 個\n"
                        f"已清除：{del_result.deleted_count} 個\n"
                        f"釋放空間：{format_size(del_result.freed_bytes)}"
                    )
                    if del_result.failed:
                        msg += f"\n另有 {len(del_result.failed)} 個檔案因系統鎖定或權限不足已略過。"
                    self.messagebox.showinfo("自動清理完成", msg)

                self._post_ui(finish_ui)
            except Exception as exc:
                msg = str(exc)
                self._post_ui(lambda m=msg: self._on_junk_scan_error(m))

        threading.Thread(target=worker, daemon=True).start()

    # ── 效能監測與最佳化分頁 ──────────────────────────────────────────────

    def _temp_style(self, temp_c: float | None) -> tuple[str, str]:
        """依溫度回傳淺顯易懂的文字與分級色彩。"""
        if temp_c is None:
            if is_admin():
                return " 感測器未開放 (可開 LHM)", THEME["text_muted"]
            return " 未開放 (需管理員)", THEME["text_muted"]
        if temp_c < 60.0:
            return f" {temp_c:.0f}°C  涼爽", THEME["accent_green"]
        if temp_c < 80.0:
            return f" {temp_c:.0f}°C  適中", "#FBBF24"
        return f" {temp_c:.0f}°C  偏高", "#FB7185"

    def _make_metric_card(
        self, parent: ctk.CTkFrame, col: int, title: str, accent: str
    ) -> tuple[ctk.CTkLabel, ctk.CTkLabel, ctk.CTkLabel]:
        card = ctk.CTkFrame(
            parent,
            corner_radius=12,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        card.grid(row=0, column=col, padx=6, pady=6, sticky="nsew")
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(4, weight=1)

        # 頂部彩色識別條，提升旗艦卡片質感
        ctk.CTkFrame(
            card,
            height=3,
            corner_radius=2,
            fg_color=accent,
        ).grid(row=0, column=0, padx=14, pady=(10, 6), sticky="ew")

        ctk.CTkLabel(
            card,
            text=title,
            text_color=THEME["text_muted"],
            font=_ui_font(12, bold=True),
            anchor="w",
        ).grid(row=1, column=0, padx=14, pady=(2, 2), sticky="ew")

        val_lbl = ctk.CTkLabel(
            card,
            text="--",
            text_color=accent,
            font=_ui_font(26, bold=True),
            height=36,
            anchor="w",
        )
        val_lbl.grid(row=2, column=0, padx=14, pady=(0, 2), sticky="ew")

        temp_lbl = ctk.CTkLabel(
            card,
            text="",
            text_color=THEME["text_muted"],
            font=_ui_font(15, bold=True),
            height=24,
            anchor="w",
        )
        temp_lbl.grid(row=3, column=0, padx=14, pady=(2, 2), sticky="ew")

        sub_lbl = ctk.CTkLabel(
            card,
            text="等待採樣...",
            text_color=THEME["text_muted"],
            font=_ui_font(12),
            justify="left",
            anchor="nw",
        )
        sub_lbl.grid(row=4, column=0, padx=14, pady=(2, 12), sticky="nw")
        return val_lbl, temp_lbl, sub_lbl

    def _build_perf_tab(self) -> None:
        self.perf_tab.grid_columnconfigure(0, weight=1)
        self.perf_tab.grid_rowconfigure(4, weight=1)

        # 4 張硬體即時監測卡片
        cards_frame = ctk.CTkFrame(self.perf_tab, fg_color="transparent")
        cards_frame.grid(row=0, column=0, padx=6, pady=(8, 4), sticky="ew")
        for c in range(4):
            cards_frame.grid_columnconfigure(c, weight=1, uniform="metric")

        self.cpu_val_lbl, self.cpu_temp_lbl, self.cpu_sub_lbl = self._make_metric_card(
            cards_frame, 0, "CPU 處理器", THEME["accent_cyan"]
        )
        self.gpu_val_lbl, self.gpu_temp_lbl, self.gpu_sub_lbl = self._make_metric_card(
            cards_frame, 1, "GPU 顯示卡", THEME["accent_purple"]
        )
        self.ram_val_lbl, self.ram_temp_lbl, self.ram_sub_lbl = self._make_metric_card(
            cards_frame, 2, "記憶體 (RAM)", THEME["accent_amber"]
        )
        self.net_val_lbl, self.net_temp_lbl, self.net_sub_lbl = self._make_metric_card(
            cards_frame, 3, "即時網路速度", THEME["accent_green"]
        )
        self.cpu_temp_lbl.configure(
            image=self._btn_icons["thermometer"],
            compound="left",
            text=" 讀取中...",
        )
        self.gpu_temp_lbl.configure(
            image=self._btn_icons["thermometer"],
            compound="left",
            text=" 讀取中...",
        )
        self.ram_temp_lbl.configure(text="系統可用記憶體", text_color=THEME["text_muted"], font=_ui_font(12))
        self.net_temp_lbl.configure(text="即時網速監測", text_color=THEME["text_muted"], font=_ui_font(12))

        # 系統資訊與電源模式列
        info_bar = ctk.CTkFrame(
            self.perf_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        info_bar.grid(row=1, column=0, padx=12, pady=(4, 8), sticky="ew")
        info_bar.grid_columnconfigure(0, weight=1)

        self.sys_info_lbl = ctk.CTkLabel(
            info_bar,
            text="正在讀取電腦硬體資訊...",
            text_color=THEME["text_primary"],
            font=_ui_font(12),
            anchor="w",
        )
        self.sys_info_lbl.grid(row=0, column=0, padx=14, pady=10, sticky="w")

        self.perf_cool_btn = ctk.CTkButton(
            info_bar,
            text_color_disabled="#FFFFFF",
            text=" 強效散熱",
            image=self._btn_icons["fan"],
            compound="left",
            anchor="center",
            width=106,
            height=30,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            text_color="#FFFFFF",
            font=_ui_font(12, bold=True),
            command=self._run_perf_cooling,
        )
        self.perf_cool_btn.grid(row=0, column=1, padx=(4, 10), pady=8, sticky="e")

        self.high_temp_alert_var = ctk.BooleanVar(value=False)
        self.auto_cool_switch = ctk.CTkSwitch(
            info_bar,
            text="高溫時自動散熱",
            variable=self.high_temp_alert_var,
            font=_ui_font(12, bold=True),
            text_color="#FFFFFF",
            progress_color=THEME["accent_cyan"],
            button_color="#FFFFFF",
            command=self._on_auto_cool_toggle,
        )
        self.auto_cool_switch.grid(row=0, column=2, padx=10, pady=10, sticky="e")

        self.perf_toggle_var = ctk.BooleanVar(value=True)
        self.perf_toggle_chk = ctk.CTkCheckBox(
            info_bar,
            text="即時監測 (1.5秒)",
            variable=self.perf_toggle_var,
            font=_ui_font(12, bold=True),
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            checkmark_color="#FFFFFF",
            command=self._on_perf_toggle,
        )
        self.perf_toggle_chk.grid(row=0, column=3, padx=14, pady=10, sticky="e")

        # 效能最佳化操作列
        opt_frame = ctk.CTkFrame(self.perf_tab, fg_color="transparent")
        opt_frame.grid(row=2, column=0, padx=12, pady=(0, 8), sticky="ew")
        opt_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            opt_frame,
            text="一鍵效能最佳化（調整電源配置／處理器上限與釋放快取）：",
            text_color=THEME["text_muted"],
            font=_ui_font(12, bold=True),
            anchor="w",
        ).grid(row=0, column=0, padx=(14, 0), sticky="w")

        self.auto_boost_status_lbl = ctk.CTkLabel(
            opt_frame,
            text="",
            text_color=THEME["accent_green"],
            font=_ui_font(12, bold=True),
            anchor="w",
        )
        self.auto_boost_status_lbl.grid(row=1, column=0, columnspan=2, pady=(4, 0), sticky="w")

        opt_btns = ctk.CTkFrame(opt_frame, fg_color="transparent")
        opt_btns.grid(row=0, column=1, sticky="e")

        self.fps_boost_btn = ctk.CTkButton(
            opt_btns,
            text_color_disabled="#FFFFFF",
            text=" 遊戲／高 FPS 模式",
            image=self._btn_icons["rocket"],
            compound="left",
            anchor="center",
            width=158,
            height=36,
            corner_radius=8,
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            text_color="#FFFFFF",
            font=_ui_font(13, bold=True),
            command=lambda: self._run_optimization("fps"),
        )
        self.fps_boost_btn.pack(side="left", padx=4)

        self.auto_boost_var = ctk.BooleanVar(value=False)
        self.auto_boost_switch = ctk.CTkSwitch(
            opt_btns,
            text="自動加速",
            variable=self.auto_boost_var,
            font=_ui_font(12, bold=True),
            text_color="#FFFFFF",
            progress_color=THEME["accent_blue"],
            button_color="#FFFFFF",
            command=self._on_auto_boost_toggle,
        )
        self.auto_boost_switch.pack(side="left", padx=(6, 10))

        self.cooling_btn = ctk.CTkButton(
            opt_btns,
            text_color_disabled="#FFFFFF",
            text=" 省電降溫",
            image=self._btn_icons["snow"],
            compound="left",
            anchor="center",
            width=112,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_elevated"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            text_color="#FFFFFF",
            font=_ui_font(13, bold=True),
            command=lambda: self._run_optimization("cooling"),
        )
        self.cooling_btn.pack(side="left", padx=4)

        self.balanced_btn = ctk.CTkButton(
            opt_btns,
            text_color_disabled="#FFFFFF",
            text=" 還原預設平衡",
            image=self._btn_icons["balance"],
            compound="left",
            anchor="center",
            width=136,
            height=36,
            corner_radius=8,
            fg_color=THEME["bg_elevated"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            text_color="#FFFFFF",
            font=_ui_font(13, bold=True),
            command=lambda: self._run_optimization("balanced"),
        )
        self.balanced_btn.pack(side="left", padx=(4, 0))

        # 風扇與散熱控制卡片（Armoury Crate 風格三段切換 + 進階手動滑桿開關）
        fan_frame = ctk.CTkFrame(
            self.perf_tab,
            corner_radius=10,
            fg_color=THEME["bg_elevated"],
            border_width=1,
            border_color=THEME["border"],
        )
        fan_frame.grid(row=3, column=0, padx=12, pady=(0, 8), sticky="ew")
        fan_frame.grid_columnconfigure(0, weight=1)

        fan_top = ctk.CTkFrame(fan_frame, fg_color="transparent")
        fan_top.grid(row=0, column=0, padx=14, pady=(10, 8), sticky="ew")
        fan_top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            fan_top,
            text=" 風扇與散熱控制",
            image=self._btn_icons["fan"],
            compound="left",
            text_color=THEME["text_primary"],
            font=_ui_font(13, bold=True),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        self._hw_fan_supported = self.fan_controller.supports_hardware_fans()
        if not self._hw_fan_supported:
            ctk.CTkLabel(
                fan_top,
                text=" 通用散熱模式（此裝置無專屬風扇介面）",
                image=self._btn_icons["info_cyan"],
                compound="left",
                text_color=THEME["accent_cyan"],
                font=_ui_font(12, bold=True),
            ).grid(row=0, column=1, sticky="e")
        elif is_admin():
            ctk.CTkLabel(
                fan_top,
                text=" 已具備硬體風扇控制權限",
                image=self._btn_icons["dot_green"],
                compound="left",
                text_color=THEME["accent_green"],
                font=_ui_font(12, bold=True),
            ).grid(row=0, column=1, sticky="e")
        else:
            ctk.CTkLabel(
                fan_top,
                text=" 硬體風扇控制需系統管理員權限（請由上方重啟）",
                image=self._btn_icons["lock"],
                compound="left",
                text_color=THEME["text_muted"],
                font=_ui_font(12, bold=True),
            ).grid(row=0, column=1, sticky="e")

        # Armoury Crate 風格「操作模式」四等分圖文切換列（圖示在上、文字在下、底部發光指示條）
        mode_bar = ctk.CTkFrame(fan_frame, fg_color="transparent")
        mode_bar.grid(row=1, column=0, padx=14, pady=(0, 10), sticky="ew")
        for c in range(4):
            mode_bar.grid_columnconfigure(c, weight=1, uniform="thermal_mode")

        self._op_mode_tiles: dict[str, tuple[ctk.CTkFrame, ctk.CTkFrame, str, str]] = {}
        op_specs = [
            ("windows", "Windows ®", self._btn_icons["op_windows"], "#0F2942", "#38BDF8"),
            ("silent", "安靜", self._btn_icons["op_silent"], "#064E3B", "#34D399"),
            ("performance", "效能", self._btn_icons["op_perf"], "#172554", "#3B82F6"),
            ("turbo", "極速", self._btn_icons["op_turbo"], "#4A1230", "#EC4899"),
        ]
        for col, (key, label, icon_img, active_bg, bar_color) in enumerate(op_specs):
            tile = ctk.CTkFrame(
                mode_bar,
                corner_radius=4,
                fg_color="transparent",
                cursor="hand2",
            )
            tile.grid(row=0, column=col, padx=3, sticky="nsew")
            tile.grid_columnconfigure(0, weight=1)

            icon_lbl = ctk.CTkLabel(
                tile,
                text="",
                image=icon_img,
                fg_color="transparent",
                cursor="hand2",
            )
            icon_lbl.grid(row=0, column=0, pady=(8, 4))

            text_box = ctk.CTkFrame(tile, corner_radius=0, fg_color="transparent", cursor="hand2")
            text_box.grid(row=1, column=0, sticky="ew")
            text_box.grid_columnconfigure(0, weight=1)

            txt_lbl = ctk.CTkLabel(
                text_box,
                text=label,
                text_color="#FFFFFF",
                font=_ui_font(13, bold=True),
                cursor="hand2",
            )
            txt_lbl.grid(row=0, column=0, pady=(6, 7))

            bar = ctk.CTkFrame(tile, height=3, corner_radius=0, fg_color=THEME["border"])
            bar.grid(row=2, column=0, sticky="ew")

            for widget in (tile, icon_lbl, text_box, txt_lbl, bar):
                widget.bind("<Button-1>", lambda _e, k=key: self._on_op_mode_click(k))

            self._op_mode_tiles[key] = (tile, bar, active_bg, bar_color)

        self._highlight_thermal_btn("performance")

        # 進階調整：先開啟「進階手動調整」開關，才解鎖 CPU / GPU 滑軌
        sliders_row = ctk.CTkFrame(fan_frame, fg_color="transparent")
        sliders_row.grid(row=2, column=0, padx=14, pady=(0, 10), sticky="ew")
        sliders_row.grid_columnconfigure(2, weight=1)
        sliders_row.grid_columnconfigure(4, weight=1)

        self.fan_adv_var = ctk.BooleanVar(value=False)
        self.fan_adv_switch = ctk.CTkSwitch(
            sliders_row,
            text="進階調整",
            variable=self.fan_adv_var,
            font=_ui_font(12, bold=True),
            text_color="#FFFFFF",
            progress_color=THEME["accent_cyan"],
            button_color="#FFFFFF",
            command=self._on_fan_adv_toggle,
        )
        self.fan_adv_switch.grid(row=0, column=0, padx=(0, 14), sticky="w")

        self.cpu_fan_pct_lbl = ctk.CTkLabel(
            sliders_row,
            text="CPU 風扇: 70%",
            text_color=THEME["text_muted"],
            font=_ui_font(12, bold=True),
            width=105,
            anchor="w",
        )
        self.cpu_fan_pct_lbl.grid(row=0, column=1, padx=(0, 6), sticky="w")

        self.cpu_fan_slider = ctk.CTkSlider(
            sliders_row,
            from_=20,
            to=100,
            number_of_steps=16,
            state="disabled",
            progress_color=THEME["accent_cyan"],
            command=lambda v: self.cpu_fan_pct_lbl.configure(text=f"CPU 風扇: {int(round(v))}%"),
        )
        self.cpu_fan_slider.set(70)
        self.cpu_fan_slider.grid(row=0, column=2, padx=(0, 14), sticky="ew")

        self.gpu_fan_pct_lbl = ctk.CTkLabel(
            sliders_row,
            text="GPU 風扇: 70%",
            text_color=THEME["text_muted"],
            font=_ui_font(12, bold=True),
            width=105,
            anchor="w",
        )
        self.gpu_fan_pct_lbl.grid(row=0, column=3, padx=(0, 6), sticky="w")

        self.gpu_fan_slider = ctk.CTkSlider(
            sliders_row,
            from_=20,
            to=100,
            number_of_steps=16,
            state="disabled",
            progress_color=THEME["accent_cyan"],
            command=lambda v: self.gpu_fan_pct_lbl.configure(text=f"GPU 風扇: {int(round(v))}%"),
        )
        self.gpu_fan_slider.set(70)
        self.gpu_fan_slider.grid(row=0, column=4, padx=(0, 12), sticky="ew")

        self.apply_fan_btn = ctk.CTkButton(
            sliders_row,
            text_color_disabled="#FFFFFF",
            text="套用轉速",
            width=86,
            height=32,
            corner_radius=8,
            state="disabled",
            fg_color=THEME["accent_blue"],
            hover_color=THEME["accent_blue_hover"],
            text_color="#FFFFFF",
            font=_ui_font(12, bold=True),
            command=self._apply_manual_fans,
        )
        self.apply_fan_btn.grid(row=0, column=5, padx=4)

        self.reset_fan_btn = ctk.CTkButton(
            sliders_row,
            text_color_disabled="#FFFFFF",
            text="恢復自動",
            width=84,
            height=32,
            corner_radius=8,
            fg_color=THEME["bg_card"],
            hover_color=THEME["border"],
            border_width=1,
            border_color=THEME["border"],
            text_color="#FFFFFF",
            font=_ui_font(12, bold=True),
            command=lambda: self._set_thermal_mode("performance"),
        )
        self.reset_fan_btn.grid(row=0, column=6, padx=(4, 0))
        if not self._hw_fan_supported:
            sliders_row.grid_remove()

        # 高耗能背景程式清單
        self.proc_scroll = ctk.CTkScrollableFrame(
            self.perf_tab,
            border_width=1,
            border_color=THEME["border"],
            label_fg_color=THEME["bg_elevated"],
            label_text="高耗能背景程式排行（可手動結束非必要程式以釋放效能）",
            label_font=_ui_font(13, bold=True),
            fg_color=THEME["bg_root"],
            corner_radius=10,
        )
        self.proc_scroll.grid(row=4, column=0, padx=12, pady=(0, 10), sticky="nsew")
        self.proc_scroll.grid_columnconfigure(0, weight=1)

        # 預先建立 6 個固定進程卡片槽位，刷新時僅更新文字而不重複建立/摧毀元件
        self._proc_empty_lbl = ctk.CTkLabel(
            self.proc_scroll,
            text="目前沒有高耗能的非系統背景程式。",
            text_color=THEME["text_muted"],
            font=_ui_font(13),
        )
        self._proc_slots = []
        self._proc_slot_visible = []
        for idx in range(6):
            card = ctk.CTkFrame(
                self.proc_scroll,
                corner_radius=8,
                fg_color=THEME["bg_elevated"],
                border_width=1,
                border_color=THEME["border"],
            )
            card.grid_columnconfigure(0, weight=1)
            lbl = ctk.CTkLabel(
                card,
                text="",
                text_color=THEME["text_primary"],
                font=_ui_font(12),
                anchor="w",
            )
            lbl.grid(row=0, column=0, padx=12, pady=8, sticky="w")
            btn = ctk.CTkButton(
                card,
                text_color_disabled="#FFFFFF",
                text_color="#FFFFFF",
                text="結束進程",
                width=84,
                height=30,
                corner_radius=6,
                fg_color=THEME["accent_rose"],
                hover_color=THEME["accent_rose_hover"],
                font=_ui_font(12, bold=True),
            )
            btn.grid(row=0, column=1, padx=10, pady=6, sticky="e")
            self._proc_slots.append((card, lbl, btn))
            self._proc_slot_visible.append(False)

    def _on_startup_toggle(self) -> None:
        desired = bool(self.startup_var.get())
        ok, msg = set_startup_enabled(desired)
        if not ok:
            self.startup_var.set(not desired)
            self.messagebox.showerror("開機啟動設定失敗", msg)

    def _save_current_settings(self) -> None:
        if not hasattr(self, "tabview"):
            return
        try:
            settings = AppSettings(
                op_mode=self._active_op_mode,
                auto_boost=bool(self.auto_boost_var.get()),
                perf_monitoring=bool(self.perf_toggle_var.get()),
                fan_adv_enabled=bool(self.fan_adv_var.get()),
                cpu_fan_percent=int(round(self.cpu_fan_slider.get())),
                gpu_fan_percent=int(round(self.gpu_fan_slider.get())),
                recursive_scan=bool(self.recursive_var.get()),
                active_tab=str(self.tabview.get()),
                high_temp_alert=bool(self.high_temp_alert_var.get()),
            )
            self.settings_manager.save(settings)
        except Exception:
            pass

    def _apply_saved_settings(self, auto_scan_all: bool = False) -> None:
        s = self._saved_settings
        self.recursive_var.set(s.recursive_scan)
        self.high_temp_alert_var.set(s.high_temp_alert)
        self.perf_toggle_var.set(s.perf_monitoring)
        self._perf_monitoring = s.perf_monitoring

        self.cpu_fan_slider.set(s.cpu_fan_percent)
        self.cpu_fan_pct_lbl.configure(text=f"CPU 風扇: {s.cpu_fan_percent}%")
        self.gpu_fan_slider.set(s.gpu_fan_percent)
        self.gpu_fan_pct_lbl.configure(text=f"GPU 風扇: {s.gpu_fan_percent}%")

        self.fan_adv_var.set(s.fan_adv_enabled)
        self._on_fan_adv_toggle(save=False)

        self._active_op_mode = s.op_mode
        self._highlight_thermal_btn(s.op_mode, save=False)
        # 啟動時於背景靜默恢復上次的操作模式（不彈出提示視窗）
        if s.op_mode != "performance":
            def restore_op() -> None:
                if s.op_mode == "windows":
                    self.monitor.restore_balanced_mode()
                else:
                    self.fan_controller.set_thermal_mode(s.op_mode)
            threading.Thread(target=restore_op, daemon=True).start()

        if s.auto_boost:
            self.auto_boost_var.set(True)
            self.auto_boost_status_lbl.configure(
                text=" 自動加速已開啟（已自動恢復上次模式）",
                image=self._btn_icons["bolt_green"],
                compound="left",
            )
            self._auto_boost_loop()

        if not auto_scan_all and s.active_tab in self.tabview._tab_dict:
            self.tabview.set(s.active_tab)

    def _on_auto_boost_toggle(self) -> None:
        if self.auto_boost_var.get():
            self._auto_boost_first_run = True
            self.auto_boost_status_lbl.configure(
                text=" 自動加速已開啟：正在後台執行並持續維持高 FPS 最佳化狀態...",
                image=self._btn_icons["bolt_green"],
                compound="left",
            )
            self._auto_boost_loop()
        else:
            self.auto_boost_status_lbl.configure(text="已關閉自動加速。", image=None)
        self._save_current_settings()

    def _auto_boost_loop(self) -> None:
        if self._closing or not self.auto_boost_var.get():
            return
        if not self._auto_boost_busy:
            self._auto_boost_busy = True
            threading.Thread(target=self._auto_boost_worker, daemon=True).start()
        # 每 30 秒於後台自動檢查並維持高 FPS 電源配置
        self.after(30000, self._auto_boost_loop)

    def _auto_boost_worker(self) -> None:
        try:
            clean_temp = self._auto_boost_first_run
            self._auto_boost_first_run = False
            res = self.monitor.apply_fps_boost(clean_temp=clean_temp)
            if not self._closing and self.auto_boost_var.get():
                detail = "；".join(res.actions) if res.actions else res.message
                self._perf_queue.put(("boost_status", f" 自動加速運行中：{detail}"))
        except Exception:
            pass
        finally:
            self._auto_boost_busy = False

    def _on_perf_toggle(self) -> None:
        self._perf_monitoring = self.perf_toggle_var.get()
        if self._perf_monitoring:
            self._schedule_perf_poll()
        elif self._perf_after_id is not None:
            try:
                self.after_cancel(self._perf_after_id)
            except Exception:
                pass
            self._perf_after_id = None
        self._save_current_settings()

    def _schedule_perf_poll(self) -> None:
        self._perf_after_id = None
        if self._closing or not self._perf_monitoring:
            return
        if not self._perf_busy:
            self._perf_busy = True
            include_procs = self.tabview.get() == " 效能監測與最佳化"
            threading.Thread(
                target=self._poll_perf_worker,
                args=(include_procs,),
                daemon=True,
            ).start()
        self._perf_after_id = self.after(1500, self._schedule_perf_poll)

    def _poll_perf_worker(self, include_procs: bool = True) -> None:
        # 背景執行緒絕對不直接呼叫 Tkinter self.after，改透過 thread-safe queue 傳遞結果
        try:
            snap = self.monitor.sample()
            procs = self.monitor.get_top_processes(limit=6) if include_procs else []
            if not self._closing:
                self._perf_queue.put(("perf", (snap, procs)))
        except Exception:
            pass
        finally:
            self._perf_busy = False

    def _post_ui(self, callback: Any) -> None:
        """從背景執行緒安全地將 UI 回呼排入主執行緒佇列，避免跨執行緒呼叫 self.after 造成卡死。"""
        if not self._closing:
            self._perf_queue.put(("ui_cb", callback))

    def _drain_perf_queue(self) -> None:
        if self._closing:
            return
        try:
            while True:
                kind, payload = self._perf_queue.get_nowait()
                if kind == "perf":
                    snap, procs = payload
                    self._update_perf_ui(snap, procs)
                elif kind == "boost_status":
                    if self.auto_boost_var.get():
                        self.auto_boost_status_lbl.configure(
                            text=payload,
                            image=self._btn_icons["bolt_green"],
                            compound="left",
                        )
                elif kind == "ui_cb":
                    payload()
        except queue.Empty:
            pass
        self.after(100, self._drain_perf_queue)

    def _set_if_changed(
        self, key: str, widget: ctk.CTkLabel, text: str, text_color: str | None = None
    ) -> None:
        val = (text, text_color)
        if self._ui_cache.get(key) == val:
            return
        self._ui_cache[key] = val
        if text_color is not None:
            widget.configure(text=text, text_color=text_color)
        else:
            widget.configure(text=text)

    def _update_perf_ui(
        self, snap: SystemSnapshot, procs: list[ProcessInfo]
    ) -> None:
        if self._closing:
            return

        # 若使用者目前正在其他分頁，僅執行高溫檢查，跳過不可見卡片重繪以節省主執行緒時間
        if self.tabview.get() != " 效能監測與最佳化":
            self._check_high_temp_alert(snap)
            return

        # CPU（保留小數一位，避免低負載如 0.8% 被四捨五入顯示成 0%）
        self._set_if_changed("cpu_val", self.cpu_val_lbl, f"{snap.cpu_percent:.1f}%")
        freq_txt = f"{snap.cpu_freq_mhz:.0f} MHz" if snap.cpu_freq_mhz else "N/A"
        cpu_t_txt, cpu_t_color = self._temp_style(snap.cpu_temp_c)
        self._set_if_changed("cpu_temp", self.cpu_temp_lbl, cpu_t_txt, cpu_t_color)
        self._set_if_changed(
            "cpu_sub",
            self.cpu_sub_lbl,
            f"{snap.cpu_cores_physical}核{snap.cpu_cores_logical}緒  |  {freq_txt}",
        )

        # GPU
        if snap.gpu.utilization_percent is not None:
            self._set_if_changed("gpu_val", self.gpu_val_lbl, f"{snap.gpu.utilization_percent:.0f}%")
            gpu_t_txt, gpu_t_color = self._temp_style(snap.gpu.temperature_c)
            self._set_if_changed("gpu_temp", self.gpu_temp_lbl, gpu_t_txt, gpu_t_color)
            vram_txt = (
                f"{snap.gpu.memory_used_mb:.0f}/{snap.gpu.memory_total_mb:.0f} MB"
                if snap.gpu.memory_used_mb is not None
                and snap.gpu.memory_total_mb is not None
                else "N/A"
            )
            short_gpu = snap.gpu.name[:24]
            self._set_if_changed("gpu_sub", self.gpu_sub_lbl, f"{short_gpu}\nVRAM：{vram_txt}")
        elif snap.gpu.name != "未偵測到獨立 GPU":
            self._set_if_changed("gpu_val", self.gpu_val_lbl, "通用 GPU")
            self._set_if_changed("gpu_temp", self.gpu_temp_lbl, " 不支援溫度感測", THEME["text_muted"])
            vram_txt = (
                f"{snap.gpu.memory_total_mb:.0f} MB"
                if snap.gpu.memory_total_mb is not None
                else "共用記憶體"
            )
            self._set_if_changed("gpu_sub", self.gpu_sub_lbl, f"{snap.gpu.name[:24]}\nVRAM：{vram_txt}")
        else:
            self._set_if_changed("gpu_val", self.gpu_val_lbl, "N/A")
            self._set_if_changed("gpu_temp", self.gpu_temp_lbl, " 無獨立 GPU", THEME["text_muted"])
            self._set_if_changed("gpu_sub", self.gpu_sub_lbl, "未偵測到支援的獨立顯示卡")

        # RAM
        self._set_if_changed("ram_val", self.ram_val_lbl, f"{snap.ram_percent:.0f}%")
        self._set_if_changed(
            "ram_sub",
            self.ram_sub_lbl,
            f"已使用 {snap.ram_used_gb:.1f} GB / {snap.ram_total_gb:.1f} GB",
        )

        # Network
        self._set_if_changed("net_val", self.net_val_lbl, f"↓ {format_net_speed(snap.net_down_bps)}")
        self._set_if_changed(
            "net_sub",
            self.net_sub_lbl,
            f"↑ 上傳：{format_net_speed(snap.net_up_bps)}\n電源：{snap.active_power_scheme}",
        )

        # System Info bar
        self._set_if_changed(
            "sys_info",
            self.sys_info_lbl,
            f"電腦：{snap.hostname} ({snap.os_name})  |  電源配置：{snap.active_power_scheme}",
        )

        # Top processes（僅在顯示狀態或內容實際變更時才更新，避免不必要重繪與排版）
        if not procs:
            for idx, (card, _lbl, _btn) in enumerate(self._proc_slots):
                if self._proc_slot_visible[idx]:
                    card.grid_remove()
                    self._proc_slot_visible[idx] = False
            if self._ui_cache.get("proc_empty") != (True,):
                self._ui_cache["proc_empty"] = (True,)
                self._proc_empty_lbl.grid(row=0, column=0, padx=10, pady=14, sticky="w")
        else:
            if self._ui_cache.get("proc_empty") != (False,):
                self._ui_cache["proc_empty"] = (False,)
                self._proc_empty_lbl.grid_remove()
            for idx, (card, lbl, btn) in enumerate(self._proc_slots):
                if idx < len(procs):
                    proc = procs[idx]
                    desc = (
                        f"{proc.name}  (PID {proc.pid})  —  "
                        f"CPU: {proc.cpu_percent:.1f}%  |  記憶體: {proc.memory_mb:.1f} MB"
                    )
                    self._set_if_changed(f"proc_lbl_{idx}", lbl, desc)
                    if self._ui_cache.get(f"proc_pid_{idx}") != (proc.pid, proc.name):
                        self._ui_cache[f"proc_pid_{idx}"] = (proc.pid, proc.name)
                        btn.configure(
                            command=lambda pid=proc.pid, name=proc.name: self._confirm_kill_proc(
                                pid, name
                            )
                        )
                    if not self._proc_slot_visible[idx]:
                        card.grid(row=idx, column=0, padx=6, pady=4, sticky="ew")
                        self._proc_slot_visible[idx] = True
                elif self._proc_slot_visible[idx]:
                    card.grid_remove()
                    self._proc_slot_visible[idx] = False

        self._check_high_temp_alert(snap)

    def _on_auto_cool_toggle(self) -> None:
        if self.high_temp_alert_var.get():
            confirmed = self.messagebox.askyesno(
                "⚠️ 確認開啟：高溫時自動散熱",
                "開啟後，當監測到 CPU 或 GPU 溫度 ≥ 80°C 時，\n"
                "系統將自動啟動「強效散熱（保留效能模式）」：\n"
                "• 維持目前效能／電源模式（不降頻）\n"
                "• 自動將風扇轉速提升至 90% 加速降溫\n\n"
                "確定要開啟高溫時自動散熱嗎？",
                icon="warning",
            )
            if not confirmed:
                self.high_temp_alert_var.set(False)
                self._save_current_settings()
                return
            self._last_high_temp_alert_ts = 0.0
        self._save_current_settings()

    def _check_high_temp_alert(self, snap: SystemSnapshot) -> None:
        """偵測到 CPU 或 GPU 溫度 ≥ 80°C 時，自動啟動不影響效能模式的強效散熱。"""
        if self._closing or self._high_temp_prompt_open:
            return
        if not self.high_temp_alert_var.get():
            return

        hot_parts: list[str] = []
        if snap.cpu_temp_c is not None and snap.cpu_temp_c >= 80.0:
            hot_parts.append(f"CPU {snap.cpu_temp_c:.0f}°C")
        if snap.gpu.temperature_c is not None and snap.gpu.temperature_c >= 80.0:
            hot_parts.append(f"GPU {snap.gpu.temperature_c:.0f}°C")
        if not hot_parts:
            return

        now = time.monotonic()
        if self._last_high_temp_alert_ts > 0 and (now - self._last_high_temp_alert_ts) < 180.0:
            return

        self._last_high_temp_alert_ts = now
        hot_desc = "、".join(hot_parts)
        self._apply_perf_cooling(silent_notice=True, hot_desc=hot_desc)

    def _run_perf_cooling(self) -> None:
        if not self.messagebox.askyesno(
            "⚠️ 確認啟動：強效散熱（保留效能模式）",
            "將維持目前的效能／電源模式（不降頻），\n"
            "改以提升風扇散熱轉速至 90% 與強制主動散熱來降低溫度。\n\n"
            "確定要立即執行嗎？",
        ):
            return
        self._apply_perf_cooling()

    def _apply_perf_cooling(
        self, silent_notice: bool = False, hot_desc: str = ""
    ) -> None:
        def worker() -> None:
            res = self.fan_controller.boost_cooling_preserve_performance(90)

            def finish_ui() -> None:
                if res.success:
                    if self._hw_fan_supported:
                        self.cpu_fan_slider.set(90)
                        self.cpu_fan_pct_lbl.configure(text="CPU 風扇: 90%")
                        self.gpu_fan_slider.set(90)
                        self.gpu_fan_pct_lbl.configure(text="GPU 風扇: 90%")
                        self._save_current_settings()
                    if silent_notice:
                        self.auto_boost_status_lbl.configure(
                            text=f" 偵測到高溫（{hot_desc}），已自動啟動強效散熱（90% 風扇・保留效能模式）",
                            image=self._btn_icons["fan_cyan"],
                            compound="left",
                        )
                    else:
                        self.messagebox.showinfo("強效散熱已啟動", res.message)
                elif not silent_notice and res.requires_admin:
                    if self.messagebox.askyesno(
                        "需要系統管理員權限",
                        f"{res.message}\n\n要立即以「系統管理員身分」重啟 ObsidianX 嗎？",
                    ):
                        self._relaunch_as_admin()
                elif not silent_notice:
                    self.messagebox.showerror("散熱執行失敗", res.message)

            self._post_ui(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_kill_proc(self, pid: int, name: str) -> None:
        if not self.messagebox.askyesno(
            "⚠️ 確認結束進程",
            f"確定要結束背景程式「{name}」(PID {pid}) 嗎？\n"
            "若該程式有未儲存的資料可能會遺失。",
            icon="warning",
        ):
            return
        ok, msg = self.monitor.terminate_process(pid)
        if ok:
            self.messagebox.showinfo("已結束", msg)
        else:
            self.messagebox.showerror("操作失敗", msg)

    def _run_optimization(self, mode: str) -> None:
        prompts = {
            "fps": (
                "⚠️ 確認啟用：遊戲／高 FPS 模式",
                "將執行以下最佳化動作：\n"
                "1. 切換電源配置為高效能 / Turbo（若支援）\n"
                "2. 設定最大處理器狀態為 100%\n"
                "3. 清理系統暫存檔釋放磁碟與快取壓力\n\n"
                "確定要套用嗎？",
            ),
            "cooling": (
                "⚠️ 確認啟用：CPU 降溫／省電模式",
                "將執行以下降溫動作：\n"
                "1. 切換電源配置為平衡／省電\n"
                "2. 將最大處理器負載調降至 85%，有效降低滿載溫度與風扇噪音\n\n"
                "確定要套用嗎？",
            ),
            "balanced": (
                "確認還原預設平衡模式",
                "將還原 Windows 預設「平衡」電源配置並恢復 100% 最大處理器狀態。\n確定要套用嗎？",
            ),
        }
        title, body = prompts[mode]
        if not self.messagebox.askyesno(title, body):
            return

        def worker() -> None:
            if mode == "fps":
                res = self.monitor.apply_fps_boost()
            elif mode == "cooling":
                res = self.monitor.apply_cooling_mode(85)
            else:
                res = self.monitor.restore_balanced_mode()
            self._post_ui(lambda r=res: self._on_opt_done(r))

        threading.Thread(target=worker, daemon=True).start()

    def _on_opt_done(self, res: OptimizationResult) -> None:
        detail = "\n".join(f"• {a}" for a in res.actions) if res.actions else res.message
        self.messagebox.showinfo("效能最佳化結果", f"{res.message}\n\n{detail}")
        if not self._perf_busy:
            self._perf_busy = True
            include_procs = self.tabview.get() == " 效能監測與最佳化"
            threading.Thread(
                target=self._poll_perf_worker,
                args=(include_procs,),
                daemon=True,
            ).start()

    def _on_fan_adv_toggle(self, save: bool = True) -> None:
        enabled = self.fan_adv_var.get()
        state = "normal" if enabled else "disabled"
        self.cpu_fan_slider.configure(state=state)
        self.gpu_fan_slider.configure(state=state)
        self.apply_fan_btn.configure(state=state)
        self.cpu_fan_pct_lbl.configure(
            text_color=THEME["accent_cyan"] if enabled else THEME["text_muted"]
        )
        self.gpu_fan_pct_lbl.configure(
            text_color=THEME["accent_cyan"] if enabled else THEME["text_muted"]
        )
        if save:
            self._save_current_settings()

    def _highlight_thermal_btn(self, active_key: str, save: bool = True) -> None:
        self._active_op_mode = active_key
        for key, (tile, bar, active_bg, bar_color) in self._op_mode_tiles.items():
            if key == active_key:
                tile.configure(fg_color=active_bg)
                bar.configure(fg_color=bar_color, height=3)
            else:
                tile.configure(fg_color="transparent")
                bar.configure(fg_color=THEME["border"], height=1)
        if save:
            self._save_current_settings()

    def _on_op_mode_click(self, mode_key: str) -> None:
        if mode_key == "windows":
            def worker() -> None:
                res = self.monitor.restore_balanced_mode()

                def finish_ui() -> None:
                    self._highlight_thermal_btn("windows")
                    detail = "\n".join(f"• {a}" for a in res.actions) if res.actions else res.message
                    self.messagebox.showinfo("已切換至 Windows ® 模式", detail)

                self._post_ui(finish_ui)

            threading.Thread(target=worker, daemon=True).start()
            return
        self._set_thermal_mode(mode_key)

    def _set_thermal_mode(self, mode_key: str) -> None:
        def worker() -> None:
            res = self.fan_controller.set_thermal_mode(mode_key)

            def finish_ui() -> None:
                if res.success:
                    self._highlight_thermal_btn(mode_key)
                    self.messagebox.showinfo("散熱模式已切換", res.message)
                elif res.requires_admin:
                    if self.messagebox.askyesno(
                        "需要系統管理員權限",
                        f"{res.message}\n\n要立即以「系統管理員身分」重啟 ObsidianX 嗎？",
                    ):
                        self._relaunch_as_admin()
                else:
                    self.messagebox.showerror("切換失敗", res.message)

            self._post_ui(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_manual_fans(self) -> None:
        cpu_pct = int(round(self.cpu_fan_slider.get()))
        gpu_pct = int(round(self.gpu_fan_slider.get()))
        if not self.messagebox.askyesno(
            "確認套用手動風扇轉速",
            f"即將套用手動風扇曲線：\n"
            f"• CPU 風扇：{cpu_pct}%\n"
            f"• GPU 風扇：{gpu_pct}%\n\n"
            "（系統仍保留 90°C 以上高溫安全保護，防止過熱）\n確定要套用嗎？",
        ):
            return

        def worker() -> None:
            res = self.fan_controller.set_manual_fan_speeds(cpu_pct, gpu_pct)

            def finish_ui() -> None:
                if res.success:
                    self._save_current_settings()
                    self.messagebox.showinfo("風扇轉速已套用", res.message)
                elif res.requires_admin:
                    if self.messagebox.askyesno(
                        "需要系統管理員權限",
                        f"{res.message}\n\n要立即以「系統管理員身分」重啟 ObsidianX 嗎？",
                    ):
                        self._relaunch_as_admin()
                else:
                    self.messagebox.showerror("套用失敗", res.message)

            self._post_ui(finish_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _relaunch_as_admin(self) -> None:
        """透過 Windows UAC 以系統管理員身分重新啟動目前視窗。"""
        if os.name != "nt":
            return
        try:
            exe = sys.executable
            params = "-m av_scanner.gui" if not getattr(sys, "frozen", False) else ""
            cwd = str(Path(__file__).resolve().parents[2])
            ret = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", exe, params, cwd, 1
            )
            if ret > 32:
                self.destroy()
        except Exception as exc:
            self.messagebox.showerror("提權失敗", str(exc))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AV Scanner 桌面防毒介面")
    parser.add_argument(
        "--auto-scan",
        action="store_true",
        help="啟動後自動開啟視窗並執行全磁碟掃描",
    )
    args = parser.parse_args(argv)

    app = AntivirusApp(auto_scan_all=args.auto_scan)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
