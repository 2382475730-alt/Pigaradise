"""A scalable, type-first market header. All text is rendered at the window's DPI."""
import tkinter as tk
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from .display import FONT, NUMBER, px
from .motion import animate, cancel, enabled
from .workbench_theme import BASE, INK


@lru_cache(maxsize=3)
def landscape(w, h, r):
    # Wide layers are drawn at a bounded resolution, separate from the native text.
    width = min(950, w)
    height = max(2, round(h*width/w))
    y, x = np.ogrid[:height, :width]
    x = x.astype('float32')/width
    y = y.astype('float32')/height
    rgb = np.empty((height, width, 3), dtype='float32')

    def tint(c, opacity):
        rgb[:] += (np.array(c, dtype='float32') - rgb) * np.clip(opacity, 0, 1)[..., None]

    rgb[:] = (246, 227, 230)
    tint((173, 155, 199), x**3 * (1-y))
    tint((255, 187, 126), np.exp(-((x-.71)/.22)**2-((y-.39)/.56)**2))
    tint((255, 230, 166), np.exp(-((x-.72)/.15)**2-((y-.59)/.26)**2))
    distance = np.hypot((x-.723)*width, (y-.52)*height)/height
    tint((255, 250, 212), np.exp(-distance*3.4))
    tint((255, 252, 232), (.265-distance)*height+.5)
    for slope, near, far, fade in (
        (.64+.065*np.sin(x*28)+.04*np.sin(x*49)-.47*(x-.74), (232, 158, 137), (253, 204, 162), .68),
        (.61+.15*np.sin(x*15+2.25)-.14*(x-.72), (216, 127, 118), (253, 193, 149), .77),
        (.78+.12*np.sin(x*17+1.3)-.7*(x-.74), (174, 99, 126), (255, 168, 125), .95),
        (.86+.13*np.cos(x*16-1.8)-.18*(x-.78), (227, 106, 71), (255, 183, 100), 1.),
        (.97+.19*np.sin(x*18+2)-.75*(x-.86), (107, 71, 105), (203, 100, 112), 1.),
    ):
        t = y-slope
        tint(near, np.minimum(1, t*height+.5)*fade)
        tint(far, np.minimum(1, t*height+.5)*fade*np.clip(1-x+.75-t*2, 0, 1))
        tint((255, 241, 213), np.exp(-abs(t)*height*.7)*.28)
    tint((255, 250, 246), 1/(1+np.exp(17*(x-.46))))
    tint((255, 255, 255), ((1-x)**3)*.9)
    rgb += np.random.default_rng(41).normal(0, 1.15, (height, width, 1)).astype('float32')
    frame = Image.fromarray(np.clip(rgb, 0, 255).astype('uint8')).resize((w, h), Image.Resampling.LANCZOS)
    mask = Image.new('L', (w*2, h*2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w*2-1, h*2-1), radius=r*2, fill=255)
    return Image.composite(frame, Image.new('RGB', (w, h), BASE), mask.resize((w, h), Image.Resampling.LANCZOS))


class QuoteHeader(tk.Canvas):
    def __init__(self, parent):
        super().__init__(parent, width=1, height=px(112), bd=0, highlightthickness=0, bg=BASE)
        self.values = None
        self.timer = None
        self.picture = None
        self.bind('<Configure>', self.resize)

    def resize(self, event):
        if self.timer:
            self.after_cancel(self.timer)
        self.layout()
        self.timer = self.after_idle(self.paint) if self.picture is None else self.after(45, self.paint)

    def paint(self):
        self.timer = None
        w, h = self.winfo_width(), self.winfo_height()
        if w < 100 or h < 30:
            return
        self.picture = ImageTk.PhotoImage(landscape(w, h, px(21)), master=self)
        self.delete('sky')
        self.create_image(0, 0, image=self.picture, anchor='nw', tags='sky')
        self.tag_lower('sky')

    def update_price(self, *values):
        changed = self.values is not None and values != self.values
        self.values = values
        self.layout()
        if changed and enabled(self):
            last = 0

            def glide(t):
                nonlocal last
                offset = round((1-t)*px(9))
                self.move('quote', 0, offset-last)
                last = offset
            animate(self, 'quote', glide, duration=180)

    def layout(self):
        cancel(self, 'quote')
        self.delete('type')
        if not self.values:
            return
        title, amount, unit, compare, change, color = self.values
        h = self.winfo_height()
        if h < 30:
            return
        margin = px(28)
        size = max(34, min(53, int(h*100/px(100)*.317)))

        def text(x, y, value, font, fill=INK, tags=('type', 'quote')):
            item = self.create_text(x, y, text=value, font=font, fill=fill, anchor='w', tags=tags)
            return self.bbox(item)[2]

        text(margin, h*.237, title, (FONT, 11), '#5e514a', 'type')
        x = text(margin-2, h*.617, amount, (NUMBER, size, 'bold'))
        x = text(x+px(7), h*.635, unit, (FONT, 12), '#544841')
        x += px(27)
        self.create_line(x, h*.48, x, h*.784, fill='#d8cbc3', width=1, tags=('type', 'quote'))
        text(x+px(22), h*.51, compare, (FONT, 10), '#61554f')
        text(x+px(22), h*.738, change, (NUMBER, 16, 'bold'), color)
