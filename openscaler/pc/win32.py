"""Thin ctypes wrappers over the Win32 API used by the OpenScaler PC app.

Frames travel as top-down BGR uint8 numpy arrays (H, W, 3) — the same channel
order OpenCV uses, so optical-flow interpolation needs no conversion.

Only imports ctypes/wintypes; all functions raise RuntimeError on non-Windows
so the rest of the project (protocol, scaler, framegen, agent) stays
importable and testable on Linux/macOS.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32
    dwmapi = ctypes.windll.dwmapi
else:  # placeholders so module-level code still runs
    user32 = gdi32 = kernel32 = dwmapi = None


def _win_only():
    if not IS_WINDOWS:
        raise RuntimeError("This feature requires Windows (Track 1 runs on the PC).")


# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
BLACKNESS = 0x00000042
DIB_RGB_COLORS = 0
PW_RENDERFULLCONTENT = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

WM_TIMER = 0x0113
WM_HOTKEY = 0x0312
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_QUIT = 0x0012
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_CHAR = 0x0102
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
MOUSE_MESSAGES = (WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP,
                  WM_RBUTTONDOWN, WM_RBUTTONUP, WM_MBUTTONDOWN, WM_MBUTTONUP,
                  WM_MOUSEWHEEL)
KEY_MESSAGES = (WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_CHAR)

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

# pointer-sized ints (correct on both 32/64-bit)
LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t

if IS_WINDOWS:
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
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
        ]

    class MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", WPARAM),
            ("lParam", LPARAM),
            ("time", wintypes.DWORD),
            ("pt", wintypes.POINT),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

    # correct 64-bit signatures for the functions we call with pointers
    _HAS_PTR = hasattr(user32, "GetWindowLongPtrW")  # absent on 32-bit Python
    GetWindowLongPtr = user32.GetWindowLongPtrW if _HAS_PTR else user32.GetWindowLongW
    SetWindowLongPtr = user32.SetWindowLongPtrW if _HAS_PTR else user32.SetWindowLongW
    GetWindowLongPtr.restype = LPARAM
    GetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int]
    SetWindowLongPtr.restype = LPARAM
    SetWindowLongPtr.argtypes = [wintypes.HWND, ctypes.c_int, LPARAM]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetDC.restype = wintypes.HDC
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.StretchDIBits.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT, wintypes.DWORD,
    ]
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]


# ---------------------------------------------------------------------------
# window enumeration / lookup
# ---------------------------------------------------------------------------
def enum_top_windows() -> list[dict]:
    """Return [{'hwnd': int, 'title': str, 'exe': str, 'visible': bool}, ...]."""
    _win_only()
    results = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, LPARAM)

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        exe = process_exe(hwnd)
        if title or exe:
            results.append({"hwnd": int(hwnd), "title": title, "exe": exe,
                            "visible": True})
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return results


def process_exe(hwnd) -> str:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return ""
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not hproc:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return buf.value.split("\\")[-1]
        return ""
    finally:
        kernel32.CloseHandle(hproc)


def find_window(exe: str | None = None, title: str | None = None, hwnd: int | None = None) -> int | None:
    """Find a top-level window by hwnd, exe name (case-insensitive) or title substring."""
    if hwnd:
        return int(hwnd) if user32.IsWindow(hwnd) else None
    for w in enum_top_windows():
        if exe and w["exe"].lower() == exe.lower():
            return w["hwnd"]
        if title and title.lower() in w["title"].lower():
            return w["hwnd"]
    return None


def window_rect(hwnd) -> tuple[int, int, int, int]:
    """(x, y, w, h) of the window in screen coordinates."""
    _win_only()
    rc = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rc))
    return rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top


def screen_size() -> tuple[int, int]:
    _win_only()
    SM_CXSCREEN, SM_CYSCREEN = 0, 1
    return user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN)


# ---------------------------------------------------------------------------
# window styling (borderless-fullscreen trick used by LS-alikes)
# ---------------------------------------------------------------------------
def make_borderless(hwnd, x: int, y: int, w: int, h: int, topmost: bool = True) -> None:
    """Strip title bar/thickness and resize; the classic 'fake fullscreen'."""
    _win_only()
    style = GetWindowLongPtr(hwnd, GWL_STYLE)
    style &= ~(WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
    style |= WS_POPUP
    SetWindowLongPtr(hwnd, GWL_STYLE, style)
    user32.SetWindowPos(hwnd, HWND_TOPMOST if topmost else HWND_NOTOPMOST,
                        x, y, w, h, SWP_FRAMECHANGED | SWP_SHOWWINDOW)


def restore_style(hwnd, style: int, exstyle: int, x: int, y: int, w: int, h: int) -> None:
    _win_only()
    SetWindowLongPtr(hwnd, GWL_STYLE, style)
    SetWindowLongPtr(hwnd, GWL_EXSTYLE, exstyle)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, x, y, w, h, SWP_FRAMECHANGED | SWP_SHOWWINDOW)


def get_styles(hwnd) -> tuple[int, int]:
    _win_only()
    return int(GetWindowLongPtr(hwnd, GWL_STYLE)), int(GetWindowLongPtr(hwnd, GWL_EXSTYLE))


def post_input(target, msg: int, wparam: int, lparam: int) -> None:
    """Forward one input message to the game window (see overlay.py mapping)."""
    _win_only()
    user32.PostMessageW(target, msg, wparam, lparam)


# ---------------------------------------------------------------------------
# GDI capture
# ---------------------------------------------------------------------------
class DibSurface:
    """Reusable top-down 32bpp DIB we can BitBlt/PrintWindow into and read as numpy."""

    def __init__(self, width: int, height: int):
        _win_only()
        import numpy as np  # local import keeps module light on non-Windows

        self.np = np
        self.width, self.height = int(width), int(height)
        self.bmi = BITMAPINFO()
        self.bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        self.bmi.bmiHeader.biWidth = self.width
        self.bmi.bmiHeader.biHeight = -self.height  # negative => top-down
        self.bmi.bmiHeader.biPlanes = 1
        self.bmi.bmiHeader.biBitCount = 32
        self.bmi.bmiHeader.biCompression = 0  # BI_RGB
        self.bmi.bmiHeader.biSizeImage = self.width * self.height * 4

        self.hdc_screen = user32.GetDC(0)
        self.hdc_mem = gdi32.CreateCompatibleDC(self.hdc_screen)
        bits = ctypes.c_void_p()
        self.hbmp = gdi32.CreateDIBSection(
            self.hdc_mem, ctypes.byref(self.bmi), DIB_RGB_COLORS,
            ctypes.byref(bits), None, 0)
        if not self.hbmp:
            raise OSError("CreateDIBSection failed")
        self.bits = bits
        self.old_bmp = gdi32.SelectObject(self.hdc_mem, self.hbmp)
        self._nbytes = self.width * self.height * 4

    def grab_screen_region(self, x: int, y: int, w: int | None = None, h: int | None = None,
                           layered: bool = True) -> "np.ndarray":
        w = w or self.width
        h = h or self.height
        rop = SRCCOPY | (CAPTUREBLT if layered else 0)
        if not gdi32.BitBlt(self.hdc_mem, 0, 0, w, h, self.hdc_screen, x, y, rop):
            raise OSError("BitBlt failed")
        return self.to_numpy(w, h)

    def grab_window(self, hwnd) -> "np.ndarray":
        """PrintWindow (works while occluded on most DWM windows), BitBlt fallback."""
        x, y, w, h = window_rect(hwnd)
        w = max(2, min(w, self.width))
        h = max(2, min(h, self.height))
        user32 = globals()["user32"]
        pw_ok = user32.PrintWindow(hwnd, self.hdc_mem, PW_RENDERFULLCONTENT)
        if not pw_ok:
            gdi32.BitBlt(self.hdc_mem, 0, 0, w, h, self.hdc_screen, x, y,
                         SRCCOPY | CAPTUREBLT)
        return self.to_numpy(w, h)

    def to_numpy(self, w: int, h: int):
        raw = ctypes.string_at(self.bits, self._nbytes)
        arr = self.np.frombuffer(raw, dtype=self.np.uint8)[: w * h * 4]
        return arr.reshape(h, w, 4)[:, :, :3].copy()  # BGR

    def close(self):
        if getattr(self, "hdc_mem", None):
            gdi32.SelectObject(self.hdc_mem, self.old_bmp)
            gdi32.DeleteObject(self.hbmp)
            gdi32.DeleteDC(self.hdc_mem)
            user32.ReleaseDC(0, self.hdc_screen)
            self.hdc_mem = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# frame presentation (used by overlay.py)
# ---------------------------------------------------------------------------
def blit_bgr(hdc, bgr, x: int, y: int, w: int, h: int) -> None:
    """Draw a BGR numpy frame to a DC 1:1 via StretchDIBits."""
    _win_only()
    import numpy as np

    h_img, w_img = bgr.shape[:2]
    px = np.ascontiguousarray(
        np.dstack([bgr, np.full((h_img, w_img), 255, np.uint8)]))  # BGRA
    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w_img
    bmi.bmiHeader.biHeight = -h_img
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biSizeImage = w_img * h_img * 4
    gdi32.StretchDIBits(hdc, x, y, w, h, 0, 0, w_img, h_img,
                        px.ctypes.data_as(ctypes.c_void_p), ctypes.byref(bmi),
                        DIB_RGB_COLORS, SRCCOPY)


def fill_black(hdc, x: int, y: int, w: int, h: int) -> None:
    _win_only()
    gdi32.PatBlt(hdc, x, y, w, h, BLACKNESS)


# ---------------------------------------------------------------------------
# hotkeys (message-only thread; see hotkeys.py)
# ---------------------------------------------------------------------------
def register_hotkey_threadsafe(hotkey_id: int, modifiers: int, vk: int) -> None:
    _win_only()
    if not user32.RegisterHotKey(None, hotkey_id, modifiers | MOD_NOREPEAT, vk):
        raise OSError(f"RegisterHotKey failed for id={hotkey_id}")


def unregister_hotkey(hotkey_id: int) -> None:
    _win_only()
    user32.UnregisterHotKey(None, hotkey_id)
