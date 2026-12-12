"""Schedule independent feeds on workers. Only the UI thread publishes results to Tk."""
import logging
from datetime import datetime
from queue import Empty, SimpleQueue
from threading import Thread

from . import swine_live_equities as equities
from . import swine_updates
from .swine_live_sales import load_history, load_sales, refresh_sales
from .swine_market_quotes import INTERVAL_MS, SHANGHAI

FREQUENCIES = {'equities': equities.INTERVAL_MS, 'filings': 15 * 60000,
               'industry': 3 * 3600000, 'valuation': 3600000}


class LiveData:
    @staticmethod
    def read_cache():
        data = {k: swine_updates.load_update(k) for k in swine_updates.GETTERS}
        data['sales'] = load_sales()
        if data['sales']:
            data['sales']['history'] = load_history()
        data['equities'] = equities.load_equities()
        return data

    def __init__(self, root, cache=None):
        self.root = root
        self.jobs = {}
        self.status = {}
        self.busy = set()
        self.results = SimpleQueue()
        self.poll = None
        self.data = cache if cache is not None else (self.read_cache() if root.track_market else {})

    def start(self):
        self.publish()
        self.root.check_market()
        for key in FREQUENCIES:
            self.check(key)

    def check(self, key, force=False):
        if key in self.busy:
            return
        if key in self.jobs:
            self.root.after_cancel(self.jobs.pop(key))
        self.busy.add(key)

        filings = self.data.get('filings')

        def fetch():
            try:
                if key == 'sales':
                    result = refresh_sales(filings)
                    if result[0]:
                        result[0]['history'] = load_history()
                elif key == 'equities':
                    result = equities.refresh_equities(force=force)
                else:
                    result = swine_updates.refresh_update(key)
            except Exception as exc:  # noqa: BLE001 - keep provider details out of worker error messages
                logging.getLogger(__name__).error('%s · %s', key, type(exc).__name__)
                result = (None, '接口检查异常')
            self.results.put((key, *result))

        Thread(target=fetch, name='swine_' + key, daemon=True).start()
        if self.poll is None:
            self.poll = self.root.after(150, self.receive)
        self.render()

    def receive(self):
        while True:
            try:
                key, result, status = self.results.get_nowait()
            except Empty:
                break
            self.busy.remove(key)
            old = self.data.get(key)
            if result is not None:
                self.data[key] = result
            self.status[key] = status
            if key == 'filings':
                if result or (self.data.get('filings') and not self.data.get('sales')):
                    self.check('sales')
                else:
                    self.status['sales'] = '公告访问失败，暂未更新'
            if self.root.track_market and key in FREQUENCIES:
                interval = FREQUENCIES[key] if result else min(FREQUENCIES[key], INTERVAL_MS)
                self.jobs[key] = self.root.after(interval, self.check, key)
            if result and (not old or any(result.get(k) != old.get(k) for k in ('date', 'items', 'quotes', 'history', 'observed'))):
                self.publish(key)
        self.poll = None
        self.render()
        if self.busy:
            self.poll = self.root.after(200, self.receive)

    def publish(self, key=None):
        panel = self.root.panel
        if key in (None, 'valuation') and self.data.get('valuation'):
            panel.live_valuation = self.data['valuation']
            panel.draw_valuation()
        if key in (None, 'industry') and self.data.get('industry'):
            panel.show_current_week(self.data['industry'])
        if key in (None, 'sales') and self.data.get('sales'):
            panel.apply_months(self.data['sales']['history'])
        if key in ('sales', 'industry'):
            self.update_cycle(panel)
        if key in (None, 'equities'):
            for label in (getattr(panel, 'company_quote_label', None), getattr(panel, 'equity_quote', None)):
                if label is not None and label.winfo_exists() and getattr(label, 'quote_code', None):
                    self.root.paint_quote(label, label.quote_code)

    def update_cycle(self, panel):
        if self.data and hasattr(panel, 'apply_cycle_updates'):
            panel.apply_cycle_updates(self.data.get('industry'), (self.data.get('sales') or {}).get('history'))

    def render(self):
        failures = any('失败' in value or '异常' in value or '未通过' in value or '超时' in value
                       or '滞后' in value or '待核' in value or (not self.data.get(key) and key not in self.busy)
                       for key, value in self.status.items())
        failures = failures or bool(self.root.panel.market_board.warning.winfo_manager())
        self.root.live_button.configure(text='数据更新' + ('  !' if failures else ''))
        drawer = getattr(self.root, 'drawer', None)
        if drawer and drawer.winfo_exists():
            drawer.refresh()

    def info(self, key):
        if key == 'market':
            return self.root.panel.market_status_text
        data = self.data.get(key)
        raw = (data or {}).get('checked_at') or (data or {}).get('fetched_at')
        stamp = ('    获取 ' + datetime.fromisoformat(raw).astimezone(SHANGHAI).strftime('%m-%d %H:%M')) if raw else ''
        status = '检查中…' if key in self.busy else self.status.get(key, '本地快照' if data else '尚无数据')
        if raw and key not in ('equities', 'sales') and status not in ('已核对', '检查中…', '本地快照'):
            status += '，沿用缓存'
        return status + stamp
