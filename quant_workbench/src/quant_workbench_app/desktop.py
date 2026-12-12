"""The swine research workbench in a native Tk window."""
import logging
import os
import tkinter as tk
import traceback
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import messagebox, ttk

import matplotlib

from .display import FONT, enable_native_dpi, geometry, px, setup_display
from .paths import LIBRARY, PROJECT, RUNTIME, read_json, save_state

matplotlib.use("TkAgg")
matplotlib.rcParams["font.sans-serif"] = [FONT, "Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False


class Workbench(tk.Tk):
    def __init__(self, state_path=None, *, show_startup=False, track_market=False):
        enable_native_dpi()
        super().__init__()
        setup_display(self)
        if show_startup:
            self.withdraw()
        self.title("猪逻辑公园")
        self.state_path = state_path or RUNTIME / "ui_state.json"
        self.saved = read_json(self.state_path, {}) or {}
        self.panel = None
        self.errors = []
        self.track_market = track_market
        width = min(px(1420), self.winfo_screenwidth() - px(50))
        height = min(px(940), self.winfo_screenheight() - px(80))
        self.geometry(f"{width}x{height}+18+18")
        self.minsize(min(px(1100), width), min(px(700), height))
        self.motion_enabled = self.saved.get('motion', True) is not False
        self.splash = None
        self.show_startup = show_startup
        self.market_timer = None
        self.market_busy = False
        self.container = ttk.Frame(self)
        self.container.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Configure>", self.resize_labels, add="+")
        if show_startup:
            self.start_with_animation()
        else:
            self.build_shell()
            self.after_idle(self.load_swine)

    def build_shell(self):
        from .workbench_theme import app_bar, apply_theme

        apply_theme(self)
        self.container.pack_forget()
        self.navigation = app_bar(self, getattr(self.splash, 'sheet', None))
        self.container.pack(fill='both', expand=True)

    def start_with_animation(self):
        from .startup import StartupWindow

        try:
            self.splash = StartupWindow(self)
        except (tk.TclError, OSError, ValueError):
            self.build_shell()
            self.after_idle(self.load_swine)
            return
        self.splash.play()
        self.splash.protocol('WM_DELETE_WINDOW', self.close)
        self.after(1, self.prepare_startup)

    def prepare_startup(self):
        from concurrent.futures import Future

        prepared = Future()
        track_market = self.track_market

        def prepare():
            try:
                from .live_data import LiveData
                from .pork import PorkPanel

                cached = LiveData.read_cache() if track_market else {}
                prepared.set_result((cached, PorkPanel.prepare()))
            except Exception as exc:  # noqa: BLE001 - propagate startup errors to the Tk handler
                prepared.set_exception(exc)

        def receive():
            if not prepared.done():
                self.after(12, receive)
                return
            self.load_swine(*prepared.result())

        Thread(target=prepare, name='swine_prepare', daemon=True).start()
        self.build_shell()
        receive()

    def load_swine(self, cache=None, prepared=None):
        from .live_data import LiveData
        from .pork import PorkPanel

        self.live = LiveData(self, cache)
        panel = PorkPanel(self.container, prepared)
        if prepared is None:
            self.finish_swine(panel)
            return
        steps = panel.build_steps()

        def step():
            try:
                next(steps)
            except StopIteration:
                self.finish_swine(panel)
                return
            self.after(1, step)
        step()

    def finish_swine(self, panel):
        from .ui_presentation import style_panel

        self.live.update_cycle(panel)
        prefs = self.saved.get("panels", {}).get("pork", {})
        if prefs.get("version") in ("swine_v2", "swine_v3"):
            panel.restore(prefs)
            tab = prefs.get("tab")
            if isinstance(tab, int) and 0 <= tab < len(panel.pages.tabs()):
                panel.pages.select(tab)
        panel.pack(fill="both", expand=True)
        from .workbench_theme import attach_tabs
        self.panel = panel
        attach_tabs(self.navigation, panel.pages)
        self.after_idle(self.resize_labels)
        style_panel(panel)
        if self.track_market:
            self.after_idle(self.live.start)
        if self.splash is not None:
            self.bind('<Map>', self.end_opening, add='+')
        if self.show_startup:
            self.deiconify()

    def end_opening(self, event):
        if event.widget is self and self.splash is not None:
            self.splash.destroy()
            self.splash = None

    def open_live(self, page='status', code=None):
        from .data_drawer import DataDrawer

        if not self.panel:
            return
        if not getattr(self, 'drawer', None) or not self.drawer.winfo_exists():
            self.drawer = DataDrawer(self)
        self.drawer.show(page, code)
        return self.drawer

    def paint_quote(self, label, code):
        from .ui_presentation import change_color

        label.quote_code = code
        quote = (self.live.data.get('equities') or {}).get('quotes', {}).get(code)
        if quote:
            diff = quote['change_pct']
            label.configure(text=f"股价  {quote['price']:.2f} 元   {diff:+.2f}%    {quote['as_of'][5:16]}",
                            fg=change_color(diff))
        else:
            label.configure(text='')

    def check_market(self):
        from .swine_market_quotes import refresh_market

        if self.market_busy:
            return
        if self.market_timer:
            self.after_cancel(self.market_timer)
            self.market_timer = None
        self.market_busy = True
        self.panel.refresh_button.state(['disabled'])
        self.panel.update_overview_market(None, "正在检查")
        self.live.render()
        results = SimpleQueue()
        def fetch():
            try:
                results.put(refresh_market())
            except Exception as exc:  # noqa: BLE001 - always unblock the UI queue, without logging request details
                logging.getLogger(__name__).error("行情检查异常 · %s", type(exc).__name__)
                results.put((None, "行情检查异常"))

        Thread(target=fetch, daemon=True).start()
        self.after(250, self.receive_market, results)

    def receive_market(self, results):
        from .swine_market_quotes import INTERVAL_MS

        try:
            snapshot, status = results.get_nowait()
        except Empty:
            self.after(250, self.receive_market, results)
            return
        self.market_busy = False
        self.panel.refresh_button.state(['!disabled'])
        self.panel.update_overview_market(snapshot, status)
        self.live.render()
        if self.track_market:
            self.market_timer = self.after(INTERVAL_MS, self.check_market)

    def resize_labels(self, event=None):
        if event is not None and event.widget is not self:
            return
        def visit(widget):
            if isinstance(widget, ttk.Label) and int(float(widget.cget("wraplength") or 0)) > 0:
                widget.configure(wraplength=max(100, min(widget.winfo_width(), widget.master.winfo_width()) - 10))
            for child in widget.winfo_children():
                visit(child)
        if self.panel is not None:
            visit(self.panel)

    def document(self, title, content, source=None):
        from .widgets import text_panel

        window = tk.Toplevel(self)
        window.title(title)
        window.geometry(geometry(980, 720))
        text_panel(window, content, report=content.startswith('# '), source=source)
        return window

    def open_guide(self):
        self.document("工作台使用与目录说明", (PROJECT / "README.md").read_text(encoding="utf-8"), source=PROJECT / "README.md")

    def open_reports(self):
        from .reading import read_report
        from .swine_deep_panel import DEEP

        path = DEEP / "report/research.md"
        return self.document("生猪研究报告", read_report(path), source=path)

    def open_data(self):
        report = read_json(RUNTIME / "verification.json", {})
        content = ("共享研究资料库\n\n" + str(LIBRARY) + "\n\n"
                   "页面读取本地行情与财报快照，日期见各页。\n"
                   "生猪研究资料和新增记录保存在当前应用 runtime。\n\n"
                   f"最近结构核验：{report.get('status', '尚未运行')}\n"
                   f"迁移文件核验数：{report.get('migration_files_verified', '未知')}\n"
                   f"核验时间：{report.get('checked_at', '未知')}\n\n"
                   "终端复核：在 quant_workbench 目录运行 .venv\\Scripts\\python.exe scripts\\verify.py\n"
                   "此项核验检查文件完整性。数据口径、模型假设和策略局限见研究报告。")
        self.document("数据与核验", content)

    def open_exports(self):
        folder = RUNTIME / "exports"
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def save(self):
        if self.panel is None:
            return
        panels = self.saved.get("panels", {}).copy()
        panels["pork"] = self.panel.state()
        self.saved = {"active": "pork", "panels": panels, "motion": self.motion_enabled}
        save_state(self.saved, self.state_path)

    def close(self):
        self.save()
        self.destroy()

    def destroy(self):
        # A closed interpreter can still have queued TkAgg draws and layouts
        # when another workbench starts processing events on this thread.
        for job in self.tk.splitlist(self.tk.call("after", "info")):
            self.tk.call("after", "cancel", job)
        super().destroy()

    def report_callback_exception(self, exc, value, tb):
        startup_failed = self.show_startup and not self.winfo_ismapped() and self.panel is None
        if startup_failed and self.splash is not None:
            self.splash.destroy()
            self.splash = None
        self.errors.append(str(value))
        RUNTIME.mkdir(exist_ok=True)
        with (RUNTIME / "desktop_errors.log").open("a", encoding="utf-8") as file:
            traceback.print_exception(exc, value, tb, file=file)
        messagebox.showerror("页面加载失败", str(value) + "\n详情已保存到 runtime/desktop_errors.log。", parent=self)
        if startup_failed:
            self.destroy()


def main():
    Workbench(show_startup=True, track_market=True).mainloop()


if __name__ == "__main__":
    main()
