"""Keep the original 96-frame mascot moving while the workbench loads."""
import time
import tkinter as tk
from itertools import accumulate
from math import ceil
from pathlib import Path

from PIL import Image, ImageTk

from .display import FONT, px
from .motion import system_motion

_FRAMES = Path(__file__).with_name("assets") / "startup_pig.png"
_FRAME_SIZE = 192
_FRAME_COLUMNS = 8
_FRAME_ENDS_MS = tuple(accumulate((150,) + (30,) * 94 + (240,)))
_BACKGROUND = "#fff2eb"


class StartupWindow(tk.Toplevel):
    def __init__(self, parent):
        # The native Tk PNG decoder is very slow on this large transparent sheet.
        # Pillow decodes it once. Only the current 192 px cell crosses into Tk.
        with Image.open(_FRAMES) as image:
            sheet = image.convert("RGBA")
        if sheet.size != (_FRAME_SIZE * _FRAME_COLUMNS, _FRAME_SIZE * 12):
            raise ValueError("启动图尺寸异常")
        super().__init__(parent, background=_BACKGROUND)
        self.sheet = sheet
        self.overrideredirect(True)
        width, height = px(336), _FRAME_SIZE + px(96)
        x = (self.winfo_screenwidth() - width) // 2
        y = (self.winfo_screenheight() - height) // 2
        self.geometry(f"{width}x{height}{x:+d}{y:+d}")
        self.frame = ImageTk.PhotoImage("RGBA", (_FRAME_SIZE, _FRAME_SIZE), master=self)
        tk.Label(self, image=self.frame, bg=_BACKGROUND, bd=0).pack(pady=(px(7), 0))
        tk.Label(self, text="猪逻辑公园", font=(FONT, 17, "bold"),
                 bg=_BACKGROUND, fg="#3d2529").pack(pady=(0, px(3)))
        tk.Label(self, text="正在打开工作台…", font=(FONT, 10),
                 bg=_BACKGROUND, fg="#785454").pack()
        self._timer = None
        self._draw_frame(0)

    def _draw_frame(self, index):
        row, column = divmod(index, _FRAME_COLUMNS)
        x, y = column * _FRAME_SIZE, row * _FRAME_SIZE
        self.frame.paste(self.sheet.crop((x, y, x + _FRAME_SIZE, y + _FRAME_SIZE)))

    def play(self):
        from bisect import bisect_right

        self.lift()
        if not getattr(self.master, 'motion_enabled', True) or not system_motion():
            return
        started = time.monotonic()

        def advance():
            elapsed = ((time.monotonic() - started) * 1000) % _FRAME_ENDS_MS[-1]
            index = bisect_right(_FRAME_ENDS_MS, elapsed)
            self._draw_frame(index)
            self._timer = self.after(max(1, ceil(_FRAME_ENDS_MS[index] - elapsed)), advance)

        self._timer = self.after(_FRAME_ENDS_MS[0], advance)

    def destroy(self):
        if self._timer:
            self.after_cancel(self._timer)
            self._timer = None
        self.sheet.close()
        super().destroy()
