import ctypes
import ctypes.wintypes

from PySide6.QtCore import Qt

from shade.ui.main_window import MainWindow

GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_APPWINDOW = 0x00040000
WS_EX_TOPMOST = 0x00000008
GW_HWNDNEXT = 2
DWMWA_CLOAKED = 14


def test_window_has_program_icon(qtbot):
    w = MainWindow()
    qtbot.addWidget(w)
    assert not w.windowIcon().isNull()


def test_window_is_owned_so_it_stays_off_the_taskbar(qtbot):
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    hwnd = int(w.winId())
    user32 = ctypes.windll.user32
    assert user32.GetWindow(hwnd, GW_OWNER) != 0
    assert not user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_APPWINDOW


def test_window_keeps_min_max_close_buttons(qtbot):
    w = MainWindow()
    qtbot.addWidget(w)
    for hint in (
        Qt.WindowType.WindowMinimizeButtonHint,
        Qt.WindowType.WindowMaximizeButtonHint,
        Qt.WindowType.WindowCloseButtonHint,
    ):
        assert w.windowFlags() & hint


def test_minimize_hides_to_tray(qtbot):
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    w.showMinimized()
    qtbot.waitUntil(lambda: not w.isVisible(), timeout=2000)
    w.show()
    assert not w.isMinimized()


def test_restore_after_minimize_brings_window_to_front(qtbot):
    user32 = ctypes.windll.user32
    w = MainWindow()
    qtbot.addWidget(w)
    w.bring_to_front()
    qtbot.waitUntil(lambda: w.isVisible(), timeout=2000)
    hwnd = int(w.winId())
    user32.PostMessageW(hwnd, 0x0112, 0xF020, 0)  # WM_SYSCOMMAND / SC_MINIMIZE, like the title-bar button
    qtbot.waitUntil(lambda: not w.isVisible(), timeout=2000)
    w.bring_to_front()
    qtbot.waitUntil(lambda: w.isVisible(), timeout=2000)
    assert not user32.IsIconic(hwnd)
    # On top of the normal windows: only always-on-top ones (other apps', say) may be above it.
    # Windows doesn't let a process that got no input (this test) cover the window the user
    # is working in; a click on the tray icon, a hotkey or a second start give Shade that
    # right. So while another app has the foreground, only that window may stay above.
    foreground = user32.GetForegroundWindow()
    allowed = [] if foreground == hwnd else [foreground]
    assert [w for w in _visible_windows_above(hwnd, user32) if w not in allowed] == []


def _visible_windows_above(hwnd, user32):
    """Shown, uncloaked windows above `hwnd` in the z-order that are not always-on-top."""
    dwm = ctypes.windll.dwmapi
    above = []
    w = user32.GetTopWindow(None)
    while w and w != hwnd:
        cloaked = ctypes.c_int(0)
        dwm.DwmGetWindowAttribute(w, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        topmost = user32.GetWindowLongW(w, GWL_EXSTYLE) & WS_EX_TOPMOST
        if user32.IsWindowVisible(w) and not cloaked.value and not topmost:
            above.append(w)
        w = user32.GetWindow(w, GW_HWNDNEXT)
    return above
