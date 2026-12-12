"""Display archived provincial quotations on an independent Tk map."""

import json
import tkinter as tk
from tkinter import ttk
import webbrowser

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.collections import PolyCollection
from matplotlib.figure import Figure

from .display import geometry, px
from .ui_presentation import change_color
from .swine_market_quotes import SERIES

MAP_BORDER = '#aaaab0'
NO_QUOTE = '#efeff1'
QUOTE_FILL = '#e7e6e9'
# Coastal cities and the smallest provinces need space away from their neighbours.
LABEL_POSITIONS = {
    '甘肃': (99, 38.4), '宁夏': (105.4, 40.1), '内蒙古': (111, 44.0),
    '北京': (118.1, 42.9), '天津': (127.4, 37.7), '河北': (116.0, 37.7),
    '山西': (111.6, 37.7), '辽宁': (123.4, 41.0), '山东': (119.4, 35.9), '江苏': (122.0, 33.1),
    '上海': (126.0, 31.4), '浙江': (122.6, 28.6), '安徽': (117.2, 32.0),
    '湖南': (111.25, 27.6), '江西': (115.55, 27.9), '福建': (118.9, 25.8),
    '重庆': (108.4, 30.4), '香港': (118.0, 20.2), '澳门': (113.0, 18.8),
    '台湾': (124.4, 24.3), '海南': (108.7, 18.6),
}
LEADER_LINES = {'北京', '天津', '上海', '香港', '澳门', '台湾', '浙江', '宁夏', '福建'}


def province_name(full_name):
    for suffix in ('特别行政区', '维吾尔自治区', '壮族自治区', '回族自治区', '自治区', '省', '市'):
        if full_name.endswith(suffix):
            return full_name.removesuffix(suffix)
    return full_name


def province_shapes(features, quotes):
    shapes, colors = [], []
    limit = max((abs(q['day_change']) for q in quotes.values()), default=0) or 1
    def fill(name):
        if name not in quotes:
            return NO_QUOTE
        change = quotes[name]['day_change']
        if not change:
            return QUOTE_FILL
        tint = (240, 128, 135) if change > 0 else (66, 182, 142)
        ratio = .10 + .22 * abs(change) / limit
        return tuple(1 - (1 - channel / 255)*ratio for channel in tint)
    for feature in features:
        geometry = feature['geometry']
        name = province_name(feature['properties']['name'])
        coordinates = geometry['coordinates']
        polygons = [coordinates] if geometry['type'] == 'Polygon' else coordinates
        for polygon in polygons:
            shapes.append(polygon[0])
            colors.append(fill(name))
    return shapes, colors


class ProvincialQuoteMap(tk.Toplevel):
    def __init__(self, parent, snapshot, boundary_path):
        super().__init__(parent)
        self.title('省份报价地图')
        self.geometry(geometry(1050, 655))
        self.minsize(px(900), px(530))
        self.snapshot = None
        self.features = json.loads(boundary_path.read_bytes())['features']
        self.series = tk.StringVar(self, 'hog')

        header = ttk.Frame(self, padding=(18, 12, 18, 5))
        header.pack(fill='x')
        self.buttons = {}
        for key in ('hog', 'pork', 'corn', 'soymeal'):
            button = ttk.Radiobutton(header, style='Segment.TRadiobutton', text=SERIES[key][1], variable=self.series, value=key,
                                     command=self.refresh)
            button.pack(side='left', padx=(0, 16))
            self.buttons[key] = button
        ttk.Button(header, text='查看报价原文', command=self.open_source).pack(side='right')
        self.caption = ttk.Label(self, padding=(18, 4))
        self.caption.pack(fill='x')
        self.market_status = ttk.Label(self, padding=(18, 0, 18, 4))
        self.market_status.pack(fill='x')
        self.market_status.bind('<Configure>', lambda event: self.market_status.configure(
            wraplength=max(100, event.width - 36)))
        footer = ttk.Label(self, padding=(18, 5, 18, 9),
                           text='红涨绿跌（较昨日）   — 原表未报   ·   底图来源 阿里云 DataV.GeoAtlas')
        footer.pack(side='bottom', fill='x')
        self.figure = Figure(facecolor='#ffffff')
        self.figure.subplots_adjust(left=.02, right=.98, top=.99, bottom=.02)
        self.ax = self.figure.add_subplot()
        self.inset = self.figure.add_axes((.042, .055, .13, .22))
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.canvas.get_tk_widget().pack(fill='both', expand=True, padx=18, pady=(5, 0))
        self.set_snapshot(snapshot)

    def set_snapshot(self, snapshot):
        redraw = self.snapshot is None or (
            (self.snapshot['date'], self.snapshot['quotes']) != (snapshot['date'], snapshot['quotes']))
        self.snapshot = snapshot
        if redraw:
            for key, button in self.buttons.items():
                button.state(['!disabled'] if key in snapshot['quotes'] else ['disabled'])
            self.refresh()

    def refresh(self):
        data = self.snapshot['quotes'][self.series.get()]
        quotes = data['prices']
        unit = data.get('unit') or self.snapshot['unit']
        self.caption.configure(text=f"{data['label']}　{self.snapshot['date']}　"
                                    f"{unit}　·　{self.snapshot['provider']}（{len(quotes)}个省区市）")
        shapes, colors = province_shapes(self.features, quotes)
        for axis, extent, line_width in [
            (self.ax, (72, 136, 16.5, 54), .52),
            (self.inset, (105, 123, 3, 22), .38),
        ]:
            axis.clear()
            axis.set_facecolor('#ffffff')
            axis.add_collection(PolyCollection(shapes, facecolors=colors, edgecolors=MAP_BORDER,
                                               linewidths=line_width))
            axis.set_xlim(extent[:2])
            axis.set_ylim(extent[2:])
            axis.set_xticks([])
            axis.set_yticks([])
        self.ax.set_axis_off()
        self.inset.set_title('南海诸岛', fontsize=8, color='#535356', pad=3)
        for spine in self.inset.spines.values():
            spine.set_color(MAP_BORDER)
        for feature in self.features:
            props = feature['properties']
            name = province_name(props['name'])
            anchor = props.get('centroid') or props.get('center')
            if not name or not anchor:
                continue
            x, y = LABEL_POSITIONS.get(name, anchor)
            quote = quotes.get(name)
            if name in LEADER_LINES:
                self.ax.plot([anchor[0], x], [anchor[1], y], color=MAP_BORDER, lw=.6, zorder=2)
            self.ax.annotate(name, (x, y), xytext=(0, 5), textcoords='offset points',
                             ha='center', va='center', fontsize=8, color='#363639', zorder=3)
            price, change = '—', None
            if quote:
                change = quote['day_change']
                direction = '↑' if change > 0 else '↓' if change < 0 else ''
                decimals = 0 if unit == '元/吨' else 2
                price = f"{quote['price']:.{decimals}f}{direction}"
            self.ax.annotate(price, (x, y),
                             xytext=(0, -6), textcoords='offset points',
                             ha='center', va='center', fontsize=9, fontweight='bold',
                             color=change_color(change), zorder=3)
        self.canvas.draw_idle()

    def open_source(self):
        webbrowser.open_new_tab(self.snapshot['quotes'][self.series.get()]['url'])
