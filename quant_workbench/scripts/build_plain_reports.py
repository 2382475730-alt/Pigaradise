"""Build editorial copies without changing research inputs, tables or results."""
from collections import Counter
from hashlib import sha256
import html
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit, quote

import mistune

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
from quant_workbench_app.reading import READING_ROOT, SWINE_REPORTS

OUT = READING_ROOT

# Exact, reviewed passages. No keyword deletion or edits to source documents.
EDITS = [
    ("# 生猪养殖：行业、经营承受力与跨周期估值研究", "# 生猪养殖研究：供给、公司现金与跨周期估值"),
    ("## 先看公司对比", "## 公司成本、现金覆盖与估值"),
    ("同列不等于同口径：", "成本与财务口径："),
    ("纳入研究不等于纳入持仓。", "公司池用于研究，持仓按所选规则计算。"),
    ("允许配套饲料和屠宰，不机械套用90%收入门槛。", "配套饲料与屠宰计入业务分析，90%收入占比仅作描述。"),
    ("## 行业周期：去化成立，盈利反转尚需证据", "## 行业周期：母猪存栏与当期供给"),
    ("母猪数不代表生产效率不变，也不能确定单一反转月份。", "产量传导还受生产效率和育肥时滞影响，母猪存栏本身无法确定反转月份。"),
    ("不能将旧目标与新目标混用。", "两项目标应按各自生效期间使用。"),
    ("这不等于对未来肉量的点预测，更不能直接当猪价涨幅。", "该情景只计算供给变化；未来肉量和猪价还受时滞、需求与库存影响。"),
    ("这些只是抽样点的极值，不能称为完整周期最高或最低点。", "极值范围限于上述抽样日期，完整周期的高低点尚需完整序列核验。"),
    ("历史图同时展示仔猪价、猪粮比和猪料比；不是月均价序列，也不是养殖利润。", "历史图采用固定周样本，同时展示仔猪价、猪粮比和猪料比。价格比尚未计入饲料转化率及其他养殖成本。"),
    ("## 估值：反算现价需要什么恢复条件", "## 估值：现价对应的盈利恢复条件"),
    ("### 把现价所需利润连接到经营条件", "### 现价对应的售价、成本与销量"),
    ("## 按成本、现金与估值分档形成当前条件权重", "## 成本、现金与估值分档"),
    ("纯度不应被屠宰收入占比机械否定。", "屠宰收入占比需结合一体化业务判断。"),
    ("不直接写入永久增长。", "长期增长假设须待这些业务兑现后再调整。"),
    ("不能只取标杆场数据。", "公司整体表现应与标杆场数据分别核对。"),
    ("高负债与净资产消耗应优先于“低股价”叙事。", "估值判断应先核查高负债和净资产消耗。"),
    ("不是当时真实可执行的前向业绩证明。", "执行可行性与收益仍需新增数据验证。"),
    ("新研究独立从零采集，不沿用已删除研究的结论。", "资料采集与模型输入独立保存。"),
    ("## 公司经营：把单位成本、利润质量和资金桥分开", "## 公司经营：成本、利润与现金"),
    ("### 逐公司判断与需要证伪的条件", "### 公司判断与重新评估条件"),
    ("## 现金承受力：把“能否等到恢复”做成压力情景", "## 现金储备与资金压力情景"),
    ("绝不是预测公司将违约", "表示该情景下需要补充的资金"),
    ("数据不足以独立校准完整FCFF、维持资本开支和资本成本，因此本版交付可复算的条件模型，而非伪精确DCF。", "完整FCFF、维持资本开支和资本成本尚缺校准数据，本版按给定盈利路径与回报要求计算条件价值。"),
    ("它是条件筛选的结果，不是建议真实账户持有该比例或只买某一家公司，也不否定跨周期研究价值。应先检验经营与估值假设，再决定是否采用。", "该比例由当前筛选条件计算；应用到真实账户前，需核查经营与估值假设，并结合账户风险预算调整。"),
    ("## 后续更新清单与使用边界", "## 数据缺口与更新事项"),
]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def protected(text):
    """Factual tokens and evidence are compared independently of prose."""
    return {
        "numbers": Counter(re.findall(r"\d+(?:[.,]\d+)*", text)),
        "tables": [line for line in text.splitlines() if line.lstrip().startswith("|")],
        "code": re.findall(r"```[\s\S]*?```|`[^`\n]+`", text),
        "urls": re.findall(r"https?://[^\s)<>]+", text),
    }


def rewrite(text):
    changes = []
    for before, after in EDITS:
        count = text.count(before)
        if count:
            text = text.replace(before, after)
            changes.append({"before": before, "after": after, "occurrences": count})
    return text, changes


def local_url(target, output):
    return quote(os.path.relpath(target, output.parent).replace('\\', '/'), safe='/')


def render_markdown(text, source, targets, output):
    class ReadingRenderer(mistune.HTMLRenderer):
        def resolve(self, url):
            parsed = urlsplit(url)
            if parsed.scheme or url.startswith("#"):
                return url
            original = (source.parent / parsed.path).resolve()
            target = targets.get(original, original)
            return local_url(target, output) + ("#" + parsed.fragment if parsed.fragment else "")

        def link(self, text, url, title=None):
            return super().link(text, self.resolve(url), title)

        def image(self, text, url, title=None):
            return super().image(text, self.resolve(url), title)

    markdown = mistune.create_markdown(renderer=ReadingRenderer(escape=True, allow_harmful_protocols=["file:"]),
                                      plugins=["table", "strikethrough"])
    return markdown(text).replace('<table>', '<div class="table"><table>').replace('</table>', '</table></div>')


def build():
    targets = {source.resolve(): OUT / source.parent.parent.name / source.name for source in SWINE_REPORTS}
    records = []
    for source in SWINE_REPORTS:
        original = source.read_text(encoding="utf-8")
        revised, changes = rewrite(original)
        assert protected(original) == protected(revised), f"Factual content changed: {source}"
        target = targets[source.resolve()]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(revised.encode("utf-8"))
        html_path = target.with_suffix(".html")
        body = render_markdown(revised, source, {k: v.with_suffix('.html') for k, v in targets.items()}, html_path)
        html_path.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + html.escape(revised.splitlines()[0].lstrip('# ')) + '</title>'
            '<style>body{font:16px/1.85 "Microsoft YaHei",sans-serif;color:#25374b;background:#f4f6f9;margin:0}'
            'main{max-width:1080px;margin:32px auto;padding:40px 48px;background:white}'
            'h1{font-size:28px;line-height:1.5}h2{margin-top:40px;font-size:22px}h3{margin-top:28px}'
            'p{margin:16px 0}.edition{color:#617488;font-size:14px}table{border-collapse:collapse;white-space:nowrap;font-size:14px}'
            'th,td{padding:10px 14px;border-bottom:1px solid #dce4ec;text-align:left}th{background:#edf3f7}'
            '.table,pre{overflow:auto}pre{padding:18px;background:#f3f6f9;line-height:1.6}img{max-width:100%}'
            'a{color:#23688c}code{font-family:Consolas,monospace}.item{margin:8px 0 8px 18px}'
            '@media(max-width:700px){main{margin:0;padding:20px}h1{font-size:24px}}</style>'
            '<main><p class="edition">文字修订：2026-10-31。数据日期与研究结论沿用原报告。 '
            '<a href="' + local_url(source, html_path) + '">查看原报告</a></p>' + body + '</main></html>', encoding="utf-8")
        records.append({"source": os.path.relpath(source, PROJECT).replace('\\', '/'),
                        "reading": target.relative_to(OUT).as_posix(), "html": html_path.relative_to(OUT).as_posix(),
                        "source_sha256": digest(source), "reading_sha256": digest(target),
                        "html_sha256": digest(html_path), "changes": changes,
                        "protected_content_verified": True})
    manifest = {"edition": "2026-10-31", "documents": records,
                "unchanged_records": "原始公告、来源回执、研究协议、系统提示词、执行日志、核验记录与计算笔记保留原文。"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    index = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>生猪研究报告</title>',
             '<style>body{font:16px/1.9 "Microsoft YaHei",sans-serif;max-width:1000px;margin:40px auto;padding:0 24px;color:#25374b}li{margin:12px 0}a{color:#23688c}</style>',
             '<h1>生猪研究报告</h1><p>文字修订于2026-10-31。数据日期见各报告。</p><ul>']
    seen = set()
    for row in records:
        if row['reading_sha256'] in seen:
            continue
        seen.add(row['reading_sha256'])
        title = (OUT / row['reading']).read_text(encoding='utf8').splitlines()[0].lstrip('# ')
        index.append('<li><a href="' + row['html'] + '">' + html.escape(title) + '</a></li>')
    index.append('</ul><p>' + manifest['unchanged_records'] + '</p></html>')
    (OUT / 'index.html').write_text('\n'.join(index), encoding='utf8')
    print(json.dumps({"documents": len(records), "edited_documents": sum(bool(r['changes']) for r in records),
                      "edited_passages": sum(sum(c['occurrences'] for c in r['changes']) for r in records),
                      "output": str(OUT)}, ensure_ascii=False))


if __name__ == "__main__":
    build()
