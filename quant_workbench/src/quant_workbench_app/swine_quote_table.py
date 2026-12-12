"""Parse the public provincial quotation table."""

from html.parser import HTMLParser
import math


class QuoteTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self.rows = None
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == 'table':
            self.rows = []
        elif tag == 'tr' and self.rows is not None:
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            self.row.append(''.join(self.cell).strip())
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == 'table' and self.rows is not None:
            self.tables.append(self.rows)
            self.rows = None


def parse_quotes(content, day):
    parser = QuoteTable()
    parser.feed(content.decode('utf-8'))
    for table in parser.tables:
        if table and table[0][:2] == ['省市', day] and table[0][3:4] == ['较昨日涨跌']:
            rows = {}
            for name, price, _, change, _ in table[1:]:
                if not name or name in rows:
                    raise ValueError(f'重复或缺失省份：{name}')
                value = float(price)
                day_change = float(change)
                if not math.isfinite(value) or value <= 0 or not math.isfinite(day_change):
                    raise ValueError(f'{name}的价格或涨跌无效')
                rows[name] = {'price': value, 'day_change': day_change}
            if rows:
                return rows
    raise ValueError(f'未找到 {day} 的省级报价表')
