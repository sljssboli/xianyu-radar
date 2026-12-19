from __future__ import annotations

import logging
import os
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Callable

logger = logging.getLogger("xianyu_radar.tray")

IS_WINDOWS = sys.platform == "win32"
TRAY_WINDOW_CLASS = "XianyuRadarTrayWindow"
TRAY_ICON_ID = 1
CMD_OPEN = 1001
CMD_EXIT = 1002


def tray_supported() -> bool:
    """只有 Windows 桌面会话才显示系统托盘图标。"""
    return IS_WINDOWS


def tray_icon_path() -> Path | None:
    candidates: list[Path] = []
    env = os.environ.get("XY_TRAY_ICON", "").strip()
    if env:
        candidates.append(Path(env).expanduser())
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(getattr(sys, "_MEIPASS")) / "packaging" / "icon.ico")
    candidates.append(Path(__file__).resolve().parent.parent / "packaging" / "icon.ico")
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WM_NULL = 0x0000
    WM_DESTROY = 0x0002
    WM_CLOSE = 0x0010
    WM_COMMAND = 0x0111
    WM_TRAYICON = 0x8000 + 1  # WM_APP + 1
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205
    WM_CONTEXTMENU = 0x007B

    NIM_ADD = 0x00000000
    NIM_MODIFY = 0x00000001
    NIM_DELETE = 0x00000002
    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004
    NIF_INFO = 0x00000010
    NIIF_INFO = 0x00000001
    NIIF_NOSOUND = 0x00000010

    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x00000010
    LR_DEFAULTSIZE = 0x00000040
    SM_CXSMICON = 49
    SM_CYSMICON = 50
    IDI_APPLICATION = 32512
    MF_STRING = 0x00000000
    MF_SEPARATOR = 0x00000800
    TPM_RIGHTBUTTON = 0x0002
    TPM_RETURNCMD = 0x0100
    TPM_NONOTIFY = 0x0080
    ERROR_CLASS_ALREADY_EXISTS = 1410

    WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t,
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    )

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uTimeoutOrVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    class NOTIFYICONIDENTIFIER(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("guidItem", GUID),
        ]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadIconW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    user32.SetMenuDefaultItem.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    user32.TrackPopupMenu.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    shell32.Shell_NotifyIconGetRect.argtypes = [ctypes.POINTER(NOTIFYICONIDENTIFIER), ctypes.POINTER(wintypes.RECT)]
    shell32.Shell_NotifyIconGetRect.restype = ctypes.c_long
    shell32.ExtractIconExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        ctypes.POINTER(wintypes.HICON),
        ctypes.POINTER(wintypes.HICON),
        wintypes.UINT,
    ]
    shell32.ExtractIconExW.restype = wintypes.UINT

    def _notification_icon_data(hwnd: int, uflags: int, hicon: int | None = None, tip: str = "") -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = TRAY_ICON_ID
        nid.uFlags = uflags
        nid.uCallbackMessage = WM_TRAYICON
        if hicon:
            nid.hIcon = hicon
        if tip:
            nid.szTip = tip[:127]
        return nid

    class TrayIcon:
        """Windows 系统托盘图标（纯 ctypes，无第三方依赖）。

        双击图标：打开行情雷达页面；右键：弹出「打开行情雷达 / 退出（关闭进程）」菜单。
        """

        OPEN_LABEL = "打开行情雷达页面"
        EXIT_LABEL = "退出（关闭进程）"

        def __init__(
            self,
            title: str,
            url: str,
            icon_path: Path | str | None = None,
            on_exit: Callable[[], None] | None = None,
            on_open: Callable[[], None] | None = None,
        ):
            self.title = title
            self.url = url
            self.icon_path = Path(icon_path) if icon_path else tray_icon_path()
            self.on_exit = on_exit
            self.on_open = on_open
            self._thread: threading.Thread | None = None
            self._ready = threading.Event()
            self._hwnd: int | None = None
            self._hinstance = None
            self._hicon = None
            self._hicon_owned = False
            self._wndproc_ref = None
            self._added = False

        @property
        def added(self) -> bool:
            return self._added

        @property
        def hwnd(self) -> int | None:
            return self._hwnd

        def start(self, wait: float = 3.0) -> bool:
            if self._thread is not None and self._thread.is_alive():
                return self._added
            self._thread = threading.Thread(target=self._run, name="xianyu-radar-tray", daemon=True)
            self._thread.start()
            self._ready.wait(wait)
            return self._added

        def stop(self) -> None:
            hwnd = self._hwnd
            if hwnd:
                try:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                except Exception:
                    pass
            thread = self._thread
            if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
                thread.join(timeout=2.0)
            self._thread = None

        # ------------------------------------------------------------ internals
        def _run(self) -> None:
            try:
                self._create_window_and_icon()
            except Exception:
                logger.exception("failed to initialize system tray icon")
                self._ready.set()
                return
            self._ready.set()
            msg = wintypes.MSG()
            try:
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            except Exception:
                logger.exception("system tray message loop stopped unexpectedly")
            finally:
                self._remove_icon()
                self._hwnd = None

        def _create_window_and_icon(self) -> None:
            self._hinstance = kernel32.GetModuleHandleW(None)
            self._wndproc_ref = WNDPROC(self._wndproc)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = self._hinstance
            wc.lpszClassName = TRAY_WINDOW_CLASS
            atom = user32.RegisterClassExW(ctypes.byref(wc))
            if not atom and ctypes.get_last_error() != ERROR_CLASS_ALREADY_EXISTS:
                raise OSError(f"RegisterClassExW failed: {ctypes.get_last_error()}")
            self._hwnd = user32.CreateWindowExW(0, TRAY_WINDOW_CLASS, self.title, 0, 0, 0, 0, 0, None, None, self._hinstance, None)
            if not self._hwnd:
                raise OSError(f"CreateWindowExW failed: {ctypes.get_last_error()}")
            self._hicon = self._load_icon()
            nid = _notification_icon_data(self._hwnd, NIF_MESSAGE | NIF_ICON | NIF_TIP, self._hicon, f"{self.title} · 双击打开页面，右键退出")
            if not shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
                raise OSError(f"Shell_NotifyIconW(NIM_ADD) failed: {ctypes.get_last_error()}")
            self._added = True
            self._show_balloon("闲鱼行情雷达已启动", "右键任务栏右下角的雷达图标 →「退出（关闭进程）」可随时关闭服务；双击图标可重新打开页面。")

        def _load_icon(self):
            cx = user32.GetSystemMetrics(SM_CXSMICON) or 16
            cy = user32.GetSystemMetrics(SM_CYSMICON) or 16
            hicon = None
            if self.icon_path and self.icon_path.is_file():
                hicon = user32.LoadImageW(None, str(self.icon_path), IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
                if not hicon:
                    hicon = user32.LoadImageW(None, str(self.icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if not hicon and getattr(sys, "frozen", False):
                large = wintypes.HICON()
                small = wintypes.HICON()
                try:
                    extracted = shell32.ExtractIconExW(sys.executable, 0, ctypes.byref(large), ctypes.byref(small), 1)
                    if extracted:
                        hicon = small.value or large.value
                except Exception:
                    hicon = None
            if hicon:
                self._hicon_owned = True
                return hicon
            self._hicon_owned = False
            return user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))

        def _show_balloon(self, title: str, text: str) -> None:
            if not self._hwnd:
                return
            try:
                nid = _notification_icon_data(self._hwnd, NIF_INFO, self._hicon, f"{self.title} · 右键退出")
                nid.szInfoTitle = title[:63]
                nid.szInfo = text[:255]
                nid.dwInfoFlags = NIIF_INFO | NIIF_NOSOUND
                shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
            except Exception:
                logger.debug("failed to show tray balloon", exc_info=True)

        def _remove_icon(self) -> None:
            if self._added and self._hwnd:
                try:
                    nid = _notification_icon_data(self._hwnd, 0)
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                except Exception:
                    pass
            self._added = False
            if self._hicon_owned and self._hicon:
                try:
                    user32.DestroyIcon(self._hicon)
                except Exception:
                    pass
            self._hicon = None
            self._hicon_owned = False

        def _wndproc(self, hwnd, msg, wparam, lparam):
            try:
                if msg == WM_TRAYICON:
                    if lparam == WM_LBUTTONDBLCLK:
                        self._open()
                    elif lparam in (WM_RBUTTONUP, WM_CONTEXTMENU):
                        self._show_menu(hwnd)
                    return 0
                if msg == WM_COMMAND:
                    command = int(wparam) & 0xFFFF
                    if command == CMD_EXIT:
                        self._request_exit()
                    elif command == CMD_OPEN:
                        self._open()
                    return 0
                if msg == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    self._remove_icon()
                    user32.PostQuitMessage(0)
                    return 0
            except Exception:
                logger.exception("tray window procedure error")
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        def _show_menu(self, hwnd) -> None:
            hmenu = user32.CreatePopupMenu()
            if not hmenu:
                return
            try:
                user32.AppendMenuW(hmenu, MF_STRING, CMD_OPEN, self.OPEN_LABEL)
                user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                user32.AppendMenuW(hmenu, MF_STRING, CMD_EXIT, self.EXIT_LABEL)
                user32.SetMenuDefaultItem(hmenu, CMD_OPEN, 0)
                point = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(point))
                user32.SetForegroundWindow(hwnd)
                command = int(
                    user32.TrackPopupMenu(
                        hmenu,
                        TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                        point.x,
                        point.y,
                        0,
                        hwnd,
                        None,
                    )
                )
                if command == CMD_EXIT:
                    self._request_exit()
                elif command == CMD_OPEN:
                    self._open()
                user32.PostMessageW(hwnd, WM_NULL, 0, 0)
            finally:
                user32.DestroyMenu(hmenu)

        def _request_exit(self) -> None:
            callback = self.on_exit
            if callback is not None:
                try:
                    callback()
                except Exception:
                    logger.exception("tray on_exit callback failed")
            hwnd = self._hwnd
            if hwnd:
                try:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                except Exception:
                    pass

        def _open(self) -> None:
            if self.on_open is not None:
                try:
                    self.on_open()
                    return
                except Exception:
                    logger.exception("tray on_open callback failed")
            threading.Thread(target=self._open_browser, name="xianyu-radar-open", daemon=True).start()

        def _open_browser(self) -> None:
            try:
                webbrowser.open(self.url)
            except Exception:
                logger.exception("failed to open browser from tray")

else:  # pragma: no cover - 非 Windows 平台占位

    class TrayIcon:  # type: ignore[no-redef]
        def __init__(self, *args, **kwargs):
            raise RuntimeError("system tray is only supported on Windows")

        def start(self, wait: float = 3.0) -> bool:
            return False

        def stop(self) -> None:
            return None


def start_tray(
    title: str,
    url: str,
    on_exit: Callable[[], None] | None = None,
    on_open: Callable[[], None] | None = None,
    icon_path: Path | str | None = None,
) -> "TrayIcon | None":
    """在 Windows 上启动系统托盘图标；其他平台或不支持时返回 None。"""
    if not tray_supported():
        return None
    tray = TrayIcon(title=title, url=url, icon_path=icon_path or tray_icon_path(), on_exit=on_exit, on_open=on_open)
    if tray.start():
        return tray
    return None
