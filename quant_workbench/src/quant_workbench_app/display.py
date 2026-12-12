"""Use physical pixels for geometry. Tk fonts and TkAgg already use point sizes."""
import sys
from ctypes import c_void_p

from matplotlib import font_manager


def font_families(available):
    def first(*names):
        return next((v for v in names if v in available), names[-1])
    return (
        first('SF Pro SC', 'PingFang SC', 'HanHei SC', 'Noto Sans SC', 'Source Han Sans SC', 'Microsoft YaHei UI'),
        first('SF Pro Display', 'SF Pro Text', 'Helvetica Neue', 'Segoe UI Variable Display', 'Segoe UI'),
    )


FONT, NUMBER = font_families({font.name for font in font_manager.fontManager.ttflist})
_dpi = 96


def enable_native_dpi():
    """Opt in before creating a Tk window. Tk 8.6 uses one scaling factor per interpreter."""
    if sys.platform == 'win32':
        import ctypes
        user = ctypes.windll.user32
        try:
            user.SetProcessDpiAwarenessContext(c_void_p(-2))  # system DPI, no second scale on the primary display
        except AttributeError:
            user.SetProcessDPIAware()


def setup_display(root):
    global _dpi
    dpi = round(root.winfo_fpixels('1i'))
    if sys.platform == 'win32':
        import ctypes
        try:
            dpi = ctypes.windll.user32.GetDpiForWindow(c_void_p(root.winfo_id())) or dpi
        except AttributeError:
            pass
    _dpi = max(72, dpi)
    root.display_dpi = _dpi
    root.tk.call('tk', 'scaling', _dpi / 72)


def px(value):
    if isinstance(value, tuple):
        return tuple(px(v) for v in value)
    return round(value * _dpi / 96)


def geometry(width, height):
    return f'{px(width)}x{px(height)}'
