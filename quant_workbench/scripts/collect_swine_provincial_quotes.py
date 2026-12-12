"""Archive two dated provincial quote tables and the map used to display them."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'src'))
from quant_workbench_app.swine_quote_table import parse_quotes

MAP_URL = 'https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json'


def fetch(url):
    return subprocess.check_output(['curl.exe', '-fsSL', '--max-time', '40', url])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('date', type=date.fromisoformat)
    parser.add_argument('--pork', required=True, help='猪好多网白条猪肉报价原文')
    parser.add_argument('--hog', required=True, help='猪好多网外三元生猪报价原文')
    args = parser.parse_args()
    day = args.date.isoformat()
    destination = PROJECT / 'runtime/research' / f"swine_provincial_quotes_{day.replace('-', '')}"
    if destination.exists():
        raise FileExistsError(destination)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        bundle = Path(tmp) / 'snapshot'
        bundle.mkdir()
        snapshots = {}
        for key, label, url in [('pork', '白条猪肉批发均价', args.pork), ('hog', '外三元生猪报价', args.hog)]:
            content = fetch(url)
            name = f'{key}.html'
            rows = parse_quotes(content, day)
            (bundle / name).write_bytes(content)
            snapshots[key] = {'label': label, 'url': url, 'archive': name, 'prices': rows,
                              'sha256': hashlib.sha256(content).hexdigest()}
        map_data = fetch(MAP_URL)
        if len(json.loads(map_data)['features']) < 34:
            raise ValueError('省级地图数据不完整')
        (bundle / 'provinces.geojson').write_bytes(map_data)
        (bundle / 'quotes.json').write_text(json.dumps({
            'date': day, 'provider': '猪好多数据', 'unit': '元/公斤', 'quotes': snapshots,
            'map_url': MAP_URL, 'map_sha256': hashlib.sha256(map_data).hexdigest(),
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        bundle.rename(destination)
    print(day, {key: len(series['prices']) for key, series in snapshots.items()}, destination)


if __name__ == '__main__':
    main()
