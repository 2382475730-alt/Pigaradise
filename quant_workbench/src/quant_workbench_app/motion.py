"""Short, interruptible visual transitions. Values and selections always commit first."""
import sys
import time
from functools import lru_cache
from tkinter import TclError


@lru_cache(maxsize=1)
def system_motion():
    if sys.platform == 'win32':
        import ctypes
        active = ctypes.c_int()
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(active), 0):
            return bool(active.value)
    return True


def enabled(widget):
    try:
        return bool(widget.winfo_ismapped() and getattr(widget.winfo_toplevel(), 'motion_enabled', True)
                    and system_motion())
    except TclError:
        return False


def cancel(widget, name):
    job = getattr(widget, '_tweens', {}).pop(name, None)
    if job:
        widget.after_cancel(job)


def animate(widget, name, draw, *, duration=200, done=None):
    """Coalesce by widget and property, skipping overdue frames instead of queuing them."""
    if not hasattr(widget, '_tweens'):
        widget._tweens = {}

        def cleanup(event):
            if event.widget is widget:
                for key in list(widget._tweens):
                    cancel(widget, key)
        widget.bind('<Destroy>', cleanup, add='+')
    cancel(widget, name)
    start = time.perf_counter()

    def frame():
        widget._tweens.pop(name, None)
        before = time.perf_counter()
        p = min(1., (before - start)*1000/duration) if duration > 0 and enabled(widget) else 1.
        if p >= 1:
            draw(1.)
            if done:
                done()
            return
        draw(1. - (1. - p)**3)
        delay = max(1, round(16 - (time.perf_counter() - before)*1000))
        widget._tweens[name] = widget.after(delay, frame)
    frame()


def finish_chart(canvas):
    """Reveal the underlying TkAgg chart without touching its data or renderer."""
    widget = canvas.get_tk_widget()
    if getattr(canvas, '_fade_cid', None) is not None:
        canvas.mpl_disconnect(canvas._fade_cid)
        canvas._fade_cid = None
    cancel(widget, 'chart')
    if getattr(canvas, '_wash_image', None) is not None:
        widget.delete('chart-wash')
        canvas._wash_image = None


def reveal_chart(canvas):
    """Reveal actual plotted values with a soft edge. Leave axes and labels visible."""
    finish_chart(canvas)
    widget = canvas.get_tk_widget()
    if not enabled(widget):
        return

    def ready(_):
        from PIL import Image, ImageTk

        canvas.mpl_disconnect(canvas._fade_cid)
        canvas._fade_cid = None
        if not enabled(widget):
            return
        width, height = widget.winfo_width(), widget.winfo_height()
        bounds = []
        # Keep only a narrow strip of translucent pixels. The remaining cover
        # is a native canvas rectangle, so there are no full-frame copies.
        canvas._wash_image = []
        for axis in canvas.figure.axes:
            x0, low, x1, high = map(round, axis.bbox.extents)
            y0, y1 = height-high, height-low
            if x1 <= x0 or y1 <= y0:
                continue
            edge = min(72, max(8, (x1 - x0) // 9))
            tile = Image.new('RGBA', (edge, 1), 'white')
            tile.putalpha(Image.frombytes('L', (edge, 1), bytes(round(255*i/(edge-1)) for i in range(edge))))
            image = ImageTk.PhotoImage(tile.resize((edge, y1-y0)), master=widget)
            canvas._wash_image.append(image)
            strip = widget.create_image(x0, y0, image=image, anchor='nw', tags='chart-wash')
            mask = widget.create_rectangle(x0+edge, y0, x1, y1, fill='white', outline='', tags='chart-wash')
            bounds.append((strip, mask, edge, x0, y0, x1, y1, tile))

        def sweep(t):
            if canvas._wash_image is None:
                return
            if t >= 1 or width != widget.winfo_width() or height != widget.winfo_height():
                widget.delete('chart-wash')
                canvas._wash_image = None
                return
            for i, (strip, mask, edge, left, top, right, bottom, tile) in enumerate(bounds):
                x = round(left+(right-left)*t)
                # Clip the feather to its own axes, including narrow subplots.
                if x >= right:
                    widget.itemconfigure(strip, state='hidden')
                    widget.itemconfigure(mask, state='hidden')
                    continue
                if right-x < edge and canvas._wash_image[i].width() != right-x:
                    clipped = tile.crop((0, 0, right-x, 1)).resize((right-x, bottom-top))
                    canvas._wash_image[i] = ImageTk.PhotoImage(clipped, master=widget)
                    widget.itemconfigure(strip, image=canvas._wash_image[i])
                widget.coords(strip, x, top)
                widget.coords(mask, min(x+edge, right), top, right, bottom)

        animate(widget, 'chart', sweep, duration=215)
    canvas._fade_cid = canvas.mpl_connect('draw_event', ready)
