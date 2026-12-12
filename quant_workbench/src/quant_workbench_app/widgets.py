import tkinter as tk
from tkinter import ttk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from .display import FONT, px
from .report_text import set_report_text
from .ui_presentation import color_text, style_figure, style_tree


def text_panel(parent, content="", report=False, source=None):
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True)
    text = tk.Text(frame, wrap="word", font=(FONT, 10), bg="white",
                   fg="#272729", relief="flat", padx=18, pady=14, spacing1=3, spacing3=5)
    scroll = ttk.Scrollbar(frame, command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    if report:
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=text.xview)
        text.configure(xscrollcommand=horizontal.set)
        horizontal.pack(side='bottom', fill='x')
    text.pack(fill="both", expand=True)
    if report:
        set_report_text(text, content, source)
    else:
        set_text(text, content)
    return text


def set_text(widget, content):
    widget.configure(state="normal")
    widget.delete("1.0", "end")
    widget.insert("1.0", content)
    color_text(widget)
    widget.configure(state="disabled")


def table(parent, headings, height=5):
    frame = ttk.Frame(parent)
    frame.pack(fill="x", pady=6)
    tree = ttk.Treeview(frame, columns=[str(i) for i in range(len(headings))],
                        show="headings", height=height)
    for i, (label, width) in enumerate(headings):
        anchor = "w" if i == 0 else "center" if label in {"公布日", "公布日期", "采集日", "类型", "渠道"} else "e"
        tree.heading(str(i), text=label, anchor=anchor)
        tree.column(str(i), width=px(width), minwidth=px(65), anchor=anchor)
    horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    vertical = ttk.Scrollbar(frame, command=tree.yview)
    def sync(scroll, first, last):
        scroll.set(first, last)
        if float(first) <= 0 and float(last) >= .9999:
            scroll.pack_forget()
        elif not scroll.winfo_manager():
            if scroll is horizontal:
                scroll.pack(fill="x")
            else:
                scroll.pack(side="right", fill="y", before=tree)
    tree.pack(fill="x")
    tree.configure(xscrollcommand=lambda a, b: sync(horizontal, a, b),
                   yscrollcommand=lambda a, b: sync(vertical, a, b))
    style_tree(tree)
    return tree


def chart(parent, height=300):
    height = px(height)
    figure = Figure(figsize=(10, 3.5), dpi=100, facecolor="#f5f5f7")
    canvas = FigureCanvasTkAgg(figure, master=parent)
    canvas.get_tk_widget().configure(height=height)
    canvas.get_tk_widget().pack(fill="both", expand=True, pady=8)
    pending = None
    def adapt():
        nonlocal pending
        pending = None
        if not parent.winfo_exists() or parent.winfo_height() < 100: return
        reserved = 16
        if isinstance(parent, ttk.Frame):
            raw = parent.cget('padding')
            values = raw if isinstance(raw, (tuple, list)) else parent.tk.splitlist(str(raw))
            values = [parent.winfo_pixels(str(v)) for v in values]
            if values:
                reserved += 2 * int(values[0] if len(values) == 1 else values[1]) if len(values) < 4 else int(values[1]) + int(values[3])
        for child in parent.pack_slaves():
            if child is canvas.get_tk_widget(): continue
            info = child.pack_info()
            if info.get('side') in ('top', 'bottom'):
                raw_padding = info.get('pady', 0)
                padding = raw_padding if isinstance(raw_padding, (tuple, list)) else str(raw_padding).split()
                padding = [parent.winfo_pixels(str(v)) for v in padding]
                reserved += child.winfo_reqheight() + (sum(padding) if len(padding) == 2 else 2 * padding[0])
        target = max(px(120), min(height, parent.winfo_height() - reserved))
        if int(canvas.get_tk_widget().cget('height')) != target:
            canvas.get_tk_widget().configure(height=target)
    def schedule(event=None):
        nonlocal pending
        if pending is None:
            pending = parent.after_idle(adapt)

    def dispose(event):
        nonlocal pending
        if pending is not None:
            parent.after_cancel(pending)
            pending = None
        # An embedded TkAgg canvas has no FigureManager to cancel its last draw.
        if getattr(canvas, '_idle_draw_id', None):
            event.widget.after_cancel(canvas._idle_draw_id)
            canvas._idle_draw_id = None

    parent.bind('<Configure>', schedule, add='+')
    canvas.get_tk_widget().bind('<Configure>', schedule, add='+')
    canvas.get_tk_widget().bind('<Destroy>', dispose, add='+')
    canvas.mpl_connect('resize_event',lambda event: figure.set_layout_engine('tight',pad=.7))
    style_figure(figure)
    return figure, canvas
