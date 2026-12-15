#!/usr/bin/env python3
"""docs/LIBRARY.html(문서 모음)을 만든다: git에 올라간 .md·.html 전부를 구역별 표로.

  python3 docs/make_library.py      # 저장소 어디서든. 문서를 추가·삭제·제목 변경한 뒤 다시 돌린다

- 제목: .md는 첫 '# ' 줄, .html은 <title>. 없으면 파일 이름.
- 링크는 실제 파일 경로(로컬·Live Server에서 그대로 열림). 문서 사이트(github.io)에서는 페이지 안 스크립트가
  .md → .html, 하위 폴더 README.md → 폴더 주소, 루트 README → GitHub 저장소 첫 화면으로 바꾼다(허브와 같은 규칙).
"""
from __future__ import annotations

import html
import re
import subprocess
from pathlib import Path

ROOT = Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], text=True).strip())
OUT = ROOT / 'docs' / 'LIBRARY.html'

# 목록에서 뺄 것: 루트 index.html(허브로 넘기는 입구), 데이터가 git에 없는 틀, 생성기 틀
SKIP = {
    'index.html',
    'docs/LIBRARY.html',
    'glyph_data/outputs/compare_page_v1/index.html',
    'glyph_data/scripts/viewer_page.html',
}

# (구역 이름, 경로 앞부분). 위에서부터 처음 맞는 구역에 넣는다
AREAS = [
    ('프로젝트 문서 (docs/)', 'docs/'),
    ('글자 데이터 · 문서 (glyph_data/)', 'glyph_data/docs/'),
    ('글자 데이터 · 실행 결과 (glyph_data/outputs/)', 'glyph_data/outputs/'),
    ('글자 데이터 · 기타 (glyph_data/)', 'glyph_data/'),
    ('로봇 실행 (ros2_ws/)', 'ros2_ws/'),
    ('붓펜 측정 (brush_lut/)', 'brush_lut/'),
    ('HMI 웹앱 (hmi/)', 'hmi/'),
    ('저장소 공통', ''),
]

# 기본으로 접어 둘 구역 (실행 폴더마다 RESULTS.md가 쌓임)
FOLD = {'글자 데이터 · 실행 결과 (glyph_data/outputs/)'}


def title_of(path: Path) -> str:
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return path.name
    if path.suffix == '.md':
        m = re.search(r'^#\s+(.+?)\s*#*\s*$', text, re.M)
    else:
        m = re.search(r'<title>(.*?)</title>', text, re.S | re.I)
    t = re.sub(r'\s+', ' ', m.group(1)).strip() if m else ''
    t = re.sub(r'[`*]', '', t)
    return html.unescape(t) or path.name


def main() -> None:
    files = subprocess.check_output(['git', 'ls-files', '-z', '*.md', '*.html'], cwd=ROOT, text=True).rstrip('\0').split('\0')
    files = sorted(f for f in files if f not in SKIP)
    groups: dict[str, list[tuple[str, str]]] = {name: [] for name, _ in AREAS}
    for f in files:
        area = next(name for name, pre in AREAS if f.startswith(pre))
        groups[area].append((f, title_of(ROOT / f)))

    # 같은 구역에 제목이 같은 문서가 여럿이면(실행마다 같은 제목) 폴더 이름을 붙여 구별
    for rows in groups.values():
        seen = [t for _, t in rows]
        rows[:] = [(f, f'{t} · {Path(f).parent.name}' if seen.count(t) > 1 else t) for f, t in rows]

    sections, nav = [], []
    for i, (name, rows) in enumerate((n, r) for n, r in groups.items() if r):
        sid = f'g{i}'
        nav.append(f'<a href="#{sid}">{html.escape(name.split(" (")[0])} <span class="n">{len(rows)}</span></a>')
        trs = []
        for f, t in rows:
            href = html.escape('../' + f if not f.startswith('docs/') else f[len('docs/'):], quote=True)
            kind = 'HTML' if f.endswith('.html') else 'MD'
            trs.append(f'<tr data-q="{html.escape((t + " " + f).lower(), quote=True)}"><td><a href="{href}">{html.escape(t)}</a></td>'
                       f'<td><code>{html.escape(f)}</code></td><td><span class="k k{kind}">{kind}</span></td></tr>')
        table = (f'<table class="stack"><thead><tr><th>제목</th><th>경로</th><th>종류</th></tr></thead>'
                 f'<tbody>{"".join(trs)}</tbody></table>')
        if name in FOLD:   # 실행마다 생기는 결과 설명은 접어 둔다 (검색하면 펼침)
            table = f'<details><summary>실행 결과 설명 {len(rows)}개 펼치기</summary>{table}</details>'
        sections.append(f'<section id="{sid}"><h2>{html.escape(name)}</h2>{table}</section>')

    page = TEMPLATE.replace('{{NAV}}', ''.join(nav)).replace('{{SECTIONS}}', '\n'.join(sections)) \
                   .replace('{{COUNT}}', str(len(files)))
    OUT.write_text(page, encoding='utf-8')
    print(f'{OUT.relative_to(ROOT)}: {len(files)}개')


TEMPLATE = '''<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>한석봇 문서 모음</title>
<meta name="description" content="한석봇 저장소의 md·HTML 문서 전체를 구역별로 모은 목록. docs/make_library.py가 만든다.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Gowun+Batang:wght@700&family=Noto+Sans+KR:wght@400;600;700&display=swap" rel="stylesheet">
<style>
/* 이 파일은 docs/make_library.py가 만든다. 직접 고치지 말고 스크립트를 고친 뒤 다시 돌린다 */
:root{color-scheme:light;--bg:#fff;--ink:#151515;--sub:#5b5b5b;--line:#e2e0db;--panel:#f4f3f0;--red:#c8102e;--blue:#24407a}
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:110px;background:var(--bg)}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 "Noto Sans KR",system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}
h1,h2{font-family:"Gowun Batang","Noto Serif KR",serif;line-height:1.25;margin:0 0 .5em}
h1{font-size:clamp(30px,4.6vw,44px)}h2{font-size:22px;margin-top:8px}
a{color:var(--blue)}
code{font-size:.85em;background:var(--panel);padding:1px 5px;border-radius:4px}
.wrap{max-width:1180px;margin:0 auto;padding:0 max(5vw,16px)}
header{padding:clamp(28px,4vw,44px) 0 8px}
.seal{display:inline-block;color:#fff;background:var(--red);font-family:"Gowun Batang",serif;padding:2px 8px;border-radius:4px;font-size:14px;margin-bottom:10px}
.sub{color:var(--sub);max-width:72ch}
nav{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line)}
nav .wrap{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center;padding-block:8px}
@media(max-width:900px){nav{position:static}}
nav a{flex:none;color:var(--ink);text-decoration:none;padding:5px 10px;border-radius:8px;font-size:15px}
nav a:hover,nav a:focus-visible{background:var(--panel);outline:none}
.n{color:var(--sub);font-size:13px}
#q{flex:1 1 220px;max-width:340px;font:inherit;font-size:16px;padding:7px 12px;border:1px solid var(--line);border-radius:8px;margin-left:auto}
#q:focus-visible{outline:2px solid var(--blue);outline-offset:1px}
section{padding:20px 0 8px}
table{width:100%;border-collapse:collapse;font-size:14.5px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;background:var(--panel)}
th:nth-child(3),td:nth-child(3){width:5.5em}
.k{display:inline-block;white-space:nowrap;font-size:12px;padding:0 7px;border-radius:99px;border:1px solid currentColor}
.kHTML{color:var(--red)}.kMD{color:var(--blue)}
summary{cursor:pointer;color:var(--blue);padding:6px 0;font-size:15px}
.none{display:none;color:var(--sub);padding:16px 0}
footer{padding:24px 0 40px;color:var(--sub);font-size:13px;border-top:1px solid var(--line);margin-top:24px}
@media(max-width:600px){table{font-size:13px}.stack thead{display:none}.stack tr{display:grid;padding-block:8px;border-bottom:1px solid var(--line)}.stack td{display:flow-root;border:0;padding:2px 0;width:auto!important}}
</style>
</head>
<body>
<header><div class="wrap">
<span class="seal">한석봇 · 문서 모음</span>
<h1>저장소의 문서 {{COUNT}}개</h1>
<p class="sub">git에 올라간 md·HTML 전부를 구역별로 모았습니다. 처음이면 <a href="index.html">프로젝트 허브</a>부터 보세요. 문서를 추가하거나 제목을 바꾸면 <code>python3 docs/make_library.py</code>로 이 페이지를 다시 만듭니다.</p>
</div></header>
<nav><div class="wrap"><a href="index.html">← 허브</a>{{NAV}}<input id="q" type="search" placeholder="제목·경로 검색" aria-label="문서 검색"></div></nav>
<main class="wrap">
{{SECTIONS}}
<p class="none" id="none">찾는 문서가 없습니다.</p>
</main>
<footer><div class="wrap">만든 스크립트: <code>docs/make_library.py</code>. 뺀 것: 루트 <code>index.html</code>(허브로 넘기는 입구), 데이터가 git에 없는 <code>compare_page_v1/index.html</code>(같은 폴더 <code>gungseo_compare.html</code>을 쓰세요), 뷰어 생성기 틀 <code>viewer_page.html</code>.</div></footer>
<script>
{
/* 문서 사이트(github.io)에서만 .md 링크를 변환된 페이지로 (허브와 같은 규칙) */
if(location.hostname.endsWith('github.io')){for(const a of document.querySelectorAll('main a[href$=".md"]')){const h=a.getAttribute('href');if(h==='../README.md'){a.setAttribute('href','https://github.com/ROKEY-10-D-3/hanseokbot#readme');continue}a.setAttribute('href',h.replace(/(^|\\/)README\\.md$/,'$1').replace(/\\.md$/,'.html'))}}
const q=document.getElementById('q'),none=document.getElementById('none');
q.addEventListener('input',()=>{const v=q.value.trim().toLowerCase();let shown=0;
for(const d of document.querySelectorAll('main details'))d.open=!!v;
for(const s of document.querySelectorAll('main section')){let n=0;for(const r of s.querySelectorAll('tbody tr')){const ok=!v||r.dataset.q.includes(v);r.hidden=!ok;if(ok)n++}s.hidden=n===0;shown+=n}
none.style.display=shown?'none':'block'});
}
</script>
</body>
</html>
'''

if __name__ == '__main__':
    main()
