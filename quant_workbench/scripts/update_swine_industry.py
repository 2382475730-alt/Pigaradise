"""Create a dated industry-only snapshot from verified government publications."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

import httpx
from collect_overview_official import plain, dump

PROJECT = Path(__file__).resolve().parents[1]
BASE = PROJECT / 'runtime/research/swine_overview_20261029'
ROOT = PROJECT / 'runtime/research/swine_overview_20261105'
ASOF = '2026-11-05'


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    shutil.copytree(BASE / 'sources', ROOT / 'sources', dirs_exist_ok=True)
    data = json.loads((BASE / 'overview.json').read_text(encoding='utf8'))
    sources = json.loads((BASE / 'sources.json').read_text(encoding='utf8'))
    receipts = []

    def fetch(sid, url, title, publisher, published=None, required=True):
        try:
            response = httpx.get(url, follow_redirects=True, timeout=40)
        except httpx.ConnectError:
            # Windows curl uses the system TLS stack; keep certificate verification.
            content = subprocess.check_output(['curl.exe', '--fail', '--silent', '--show-error',
                                              '--location', '--max-time', '40', url])
            response = httpx.Response(200, content=content, request=httpx.Request('GET', url))
        path = ROOT / 'sources' / (sid + '.html')
        path.write_bytes(response.content)
        response.encoding = 'gb18030' if re.search(rb'charset\s*=\s*["\x27]?GB', response.content, re.I) else 'utf8'
        text = plain(response.text)
        path.with_suffix('.txt').write_text(text, encoding='utf8')
        item = dict(id=sid, url=url, title=title, publisher=publisher,
                    published_date=published, retrieved_at=datetime.now(timezone.utc).isoformat(),
                    local_path=str(path.relative_to(ROOT)), sha256=hashlib.sha256(response.content).hexdigest(),
                    http_status=response.status_code)
        receipts.append(item)
        if required:
            response.raise_for_status()
            sources.append(item)
        return text

    text = fetch('MOFCOM_MOA_PRICE_20261104',
        'https://cif.mofcom.gov.cn/newsite/html/shenzhen/html/24454065/2026/11/4/1793757938412.html',
        '10月第4周畜产品和饲料集贸市场价格情况',
        '商务部商务预报／深圳市商务局转载农业农村部畜牧兽医局', '2026-11-04')
    assert '采集日为10月29日' in text and '2026-11-04' in text
    metrics = {}
    for key, token in [('hog', '生猪'), ('piglet', '仔猪'), ('pork', '猪肉'),
                       ('corn', '玉米'), ('soymeal', '豆粕'), ('feed', '育肥猪配合饲料')]:
        match = re.search(r'全国' + token + r'平均价格([\d.]+)元/公斤，比前一周下跌([\d.]+)%', text)
        if not match and key == 'feed':
            match = re.search(token + r'平均价格([\d.]+)元/公斤，比前一周下跌([\d.]+)%', text)
        assert match, token
        metrics[key] = dict(value=float(match[1]), wow_pct=-float(match[2]), unit='元/公斤')
    cross = fetch('HUNAN_NATIONAL_PRICE_20261103',
        'https://agri.hunan.gov.cn/agri/tslm/njnqx/202611/t20261103_34093452.html',
        '10月第5周生猪和猪肉价格有所下跌', '湖南省农业农村厅（引述农业农村部全国监测）', '2026-11-03')
    assert '全国活猪价格为10.41' in cross and '环比跌2.8%' in cross
    topic = fetch('MOA_MONTH_RECHECK_202609',
        'https://www.moa.gov.cn/ztzl/szcpxx/jdsj/2026/202609/',
        '2026年9月生猪产品数据（本轮复查）', '农业农村部')
    for value in ('3602', '42533', '53739', '4508'):
        assert value in topic.replace(',', ''), value
    fetch('MOA_MONTH_CHECK_202610', 'https://www.moa.gov.cn/ztzl/szcpxx/jdsj/2026/202610/',
          '2026年10月生猪产品数据访问检查', '农业农村部', required=False)
    latest = dict(source='MOFCOM_MOA_PRICE_20261104', hog=metrics['hog']['value'],
                  published_date='2026-11-04', observation_date='2026-10-29',
                  wow_pct=metrics['hog']['wow_pct'], yoy_pct=-18.4)
    assert latest['hog'] == 10.41 and latest['wow_pct'] == -2.8
    assert round((latest['hog'] / data['latest_price']['hog'] - 1) * 100, 1) == latest['wow_pct']
    data.update(version='swine_overview_20261105', as_of=ASOF, latest_price=latest,
                weekly_products=metrics, previous_snapshot=data['version'])
    data['price_comparison'].append(latest)
    # One observation per month: retain prior history, use latest disclosed October week.
    data['price_history'][-1] = dict(period='2026-10', **latest)
    data['notes'].append('2026-11-05行业更新：猪价及饲料采集日10/29；来源为商务部转载农业农村部周报。产能与累计产量沿用9月/前三季度统计，公司数据与研究模型未更新。')
    for source in sources:
        assert not source.get('published_date') or source['published_date'] <= ASOF
        assert hashlib.sha256((ROOT / source['local_path']).read_bytes()).hexdigest() == source['sha256']
    dump(ROOT / 'overview.json', data)
    dump(ROOT / 'sources.json', sources)
    dump(ROOT / 'update_receipts.json', receipts)
    dump(ROOT / 'protocol.json', dict(as_of=ASOF, scope='industry only', base=str(BASE.relative_to(PROJECT)),
         price_basis='全国500县集贸市场周样本；商务部官方转载，省农业农村厅全国数据交叉核对',
         unchanged=['company financials/cost/PB', 'historical models', 'PSY sample'],
         gaps=['10月全国产能页返回404；保留9月实测，不插值', 'PSY全国官方均值未取得']))
    report = '''# 生猪行业更新 · 2026-11-05

## 猪价继续回落

10月29日全国生猪集贸市场均价10.41元/公斤，较前周下跌2.8%，同比下跌18.4%。全国30个监测省份生猪价格全部下跌。

同期仔猪17.88元/公斤（周跌3.1%），猪肉20.35元/公斤（周跌1.2%）。玉米2.41元/公斤（周跌0.4%）、豆粕3.41元/公斤（周跌0.3%）、育肥猪配合饲料3.36元/公斤（周跌0.3%）。这些是不同产品的价格，不能直接用猪价减饲料单价估算完全养殖利润。

## 产能与供给

本轮复查9月官方专题页：能繁母猪3602万头；三季度末生猪存栏42533万头；前三季度出栏53739万头，猪肉产量4508万吨。10月产能专题地址返回404，本版保留原统计期。

按当前公开调控规则，3602万头仍在绿色区间3450—3862.5万头。此处为规则计算状态，未核实具体调控措施是否启动。

## 更新范围

公司现金、成本、资产负债率、PB及历史模型保留各自原日期。PSY仍为2025年行业样本，不能当作最新全国官方均值。

## 来源

- [农业农村部周报：商务部官方转载，11月4日发布](https://cif.mofcom.gov.cn/newsite/html/shenzhen/html/24454065/2026/11/4/1793757938412.html)
- [湖南省农业农村厅：全国周监测交叉核对](https://agri.hunan.gov.cn/agri/tslm/njnqx/202611/t20261103_34093452.html)
- [农业农村部9月生猪产品数据](https://www.moa.gov.cn/ztzl/szcpxx/jdsj/2026/202609/)
'''
    (ROOT / 'industry_update.md').write_text(report, encoding='utf8')
    print(json.dumps(dict(as_of=ASOF, price=latest, source_count=len(sources)), ensure_ascii=False))


if __name__ == '__main__':
    main()
