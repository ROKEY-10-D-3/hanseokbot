"""v13 · v14 · v15 획순 비교 페이지 (outputs/compare_page_v5/) 만들기 (2026-12-14).

팀 비교 페이지(outputs/compare_page_v1, scripts/make_compare_page.py)의 화면(index.html)을 그대로 쓰고,
비교 버전만 표준(hangul-writer) · v2 · smooth_v11 · smooth_v12 · smooth_v13 · smooth_v14 · 채택 smooth_v15(772자)로 바꾼다. 표준은 772자 전부(hangul-writer 부분집합). v1~v4 폴더는 고치지 않는다.
단어를 입력하면 글자마다 버전별 획 순서·방향(색·번호·화살표)과 판정을 나란히 보여 준다.
판정은 모든 버전을 지금 검사기(src/gungseo_strokes/checker.py)로 다시 채점한 값.
usage: cd glyph_data && python3 scripts/make_compare_page_v15.py
결과: outputs/compare_page_v5/index.html(data.json을 불러오는 틀), data.json, gungseo_compare_v15.html(데이터 포함 한 파일)
12/19 정리: 결과 폴더(compare_page_v2~v5)와 v12~v14 스크립트는 저장소에서 지움(archive/pre-refactor-1218 브랜치에 있음).
이 파일은 make_compare_page_v16.py가 GH·VERSIONS·load 등을 가져다 써서 남겨 둔다.
"""
import json, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.checker import check_glyph  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402

TPL = ROOT / 'outputs/compare_page_v1/index.html'
OUT = ROOT / 'outputs/compare_page_v5'
NOMINAL_W = 60
GH = 'https://github.com/ROKEY-10-D-3/hanseokbot/blob/main/glyph_data/'
VERSIONS = [  # key, label, kind, path, note, why — 템플릿이 키 std·v2를 씀
    ('std', '표준 획순 (hangul-writer)', 'ref', 'outputs/ext_v2/hw_772.strokes.json',
     'mirodn/hangul-writer(MIT)의 자모 획순을 그 저장소 규칙으로 조합한 인쇄체. 공식 교과서 획순이 아님(ㅈ 3획·ㅊ 4획). v12~v15의 순서·방향 비교 기준. 772자(저장소 650자 표준 + 새 글자, 같은 규칙으로 만든 것).',
     '오류는 ㅂ+세로 모음의 R3(인쇄체 ㅂ 오른 세로가 길어 기둥으로 보임, 추정). 붓 폭 정보가 없어 폭 60으로 가정.'),
    ('v2', '옛 채택 v2 (12/12~12/14)', 'glyph', 'outputs/stroke_order_v2/glyphData_best_hangul.json',
     'stroke_order_v2: 12/12~12/14 로봇이 쓰던 데이터. 672자.',
     '되짚기(R5)·부분 역방향(R2b)이 많이 남음. 표준 획순과 순서·방향이 같은 글자 486/653.'),
    ('v11', 'smooth_v11 (12/13)', 'glyph', 'outputs/smooth_v11/glyphData_best_hangul.json',
     'smooth_v11: 획 다듬기 + 자모 단위 자르기·뒤집기·다시 놓기 108자. 672자.',
     '검사기 오류는 크게 줄었지만 같은 방향 획끼리 바뀐 것(ㅂ 왼/오른 세로, ㅕ 위/아래 곁획)이 38자 남음 — 검사기·자모 정답표가 못 잡음. 표준 일치 603/653.'),
    ('v12', '이전 채택 v12 (12/14)', 'glyph', 'outputs/smooth_v12/glyphData_best_hangul.json',
     'smooth_v12: v11 + 표준 획순 31자 · ㅈ·ㅊ 삐침이 가로에서 시작 19자 · ㅇ 한 획·손 편집 14자. 672자.',
     '표준 일치 641/653. 기둥이 받침 ㄱ까지 내려감(렉 학 획 먹), 겹받침·ㅁ·ㅂ 순서(값 없 웹 면), ㅅ 머리가 파임에 붙음(쓰 갔) 등이 남음.'),
    ('v13', '이전 채택 v13 (12/14)', 'glyph', 'outputs/smooth_v13/glyphData_best_hangul.json',
     'smooth_v13: v12 + ㅅ 머리를 삐침 앞으로 20자 · 기둥/받침 ㄱ 나누기 7자 · 겹받침·ㅁ·ㅂ·ㅇ 등 손 편집 28자. 672자.',
     '표준 일치 653/653. 웃은 파임이 왼쪽 위 혹에서 시작(검토 R7). 벤은 폰트 ㅂ 가운데 가로가 −32°라 ↗ 규칙(X1)에 걸림(그림상 맞음). '),
    ('v14', '이전 채택 v14 (12/14)', 'glyph', 'outputs/smooth_v14/glyphData_best_hangul.json',
     'smooth_v14: v13 + 웃 받침 ㅅ을 것처럼(혹 = 삐침 머리, 파임은 삐침 중간에서). 672자.',
     '표준 일치 653/653, 검토 0. 남은 오류 벤은 폰트 ㅂ 가운데 가로가 −32°라 ↗ 규칙(X1)에 걸림(그림상 맞음).'),
    ('v15', '현재 채택 v15 (12/15)', 'glyph', 'outputs/smooth_v15/glyphData_best_hangul.json',
     'smooth_v15: v14 + 자주 쓰는 글자 100자(일상 단어 = 드라마·영화 대사 빈도 상위, 82자 자동 · 18자 손 편집 · 7자 ㅅ 머리 규칙). 로봇이 쓰는 데이터(data/adopted.json). 772자.',
     '새 100자 모두 검사기 통과·표준 획순·자모 정답. 기존 672자는 v14와 같음. 남은 오류 벤(X1, 폰트 모양).'),
]
# 템플릿(v1)이 v2·best를 '현재/이전 채택'으로 쓰는 곳을 v12·v11로 바꾼다. 하나라도 안 맞으면 멈춤(템플릿이 바뀐 것).
PATCH = [
    ('<title>궁서체 획순 비교</title>', '<title>궁서체 획순 비교 — v13 · v14 · v15</title>'),
    ('<h1>궁서체 획순 비교<span class="seal">石</span></h1>', '<h1>궁서체 획순 비교 · v13 → v14 → v15<span class="seal">石</span></h1>'),
    ("localStorage.getItem('gso:'+k)", "localStorage.getItem('gso15:'+k)"),
    ("localStorage.setItem('gso:'+k,", "localStorage.setItem('gso15:'+k,"),
    ("localStorage.getItem('gso:whySeen')==null){$('why').open=true;localStorage.setItem('gso:whySeen','1')",
     "localStorage.getItem('gso15:whySeen')==null){$('why').open=true;localStorage.setItem('gso15:whySeen','1')"),
    ("const silV=v.key==='std'?v:(V.v2.strokes[c]?V.v2:v);", "const silV=v.key==='std'?v:(V.v15.strokes[c]?V.v15:v);"),
    ("const a=V.best.status[c],b=V.v2.status[c];", "const a=V.v14.status[c],b=V.v15.status[c];"),
    ("if(sp==='diffn'){", "if(sp==='changed'){const a=V.v14.strokes[c],b=V.v15.strokes[c];return !a&&!!b}\n  if(sp==='diffn'){"),
    ("if(sp==='demo'){const a=V.std.strokes[c],b=V.v2.strokes[c];", "if(sp==='demo'){const a=V.std.strokes[c],b=V.v15.strokes[c];"),
    ("(V.v2.strokes[c]?'v2':", "(V.v15.strokes[c]?'v15':"),
    ("store.get('show',['std','tegaki','sujung','best','v2'])", "store.get('show',['std','v13','v14','v15'])"),
    ("$('fVer').value='v2';", "$('fVer').value='v15';"),
    ('<option value="better">이전 채택 → 현재 채택에서 좋아진 글자</option>',
     '<option value="changed">v15에서 새로 넣은 글자(100자)</option>\n     <option value="better">v14 → v15에서 판정이 좋아진 글자</option>'),
    ('<option value="worse">이전 채택 → 현재 채택에서 나빠진 글자</option>', '<option value="worse">v14 → v15에서 판정이 나빠진 글자</option>'),
    ('<option value="demo">표준 획순과 획 수가 다른 글자(현재 채택)</option>', '<option value="demo">표준 획순과 획 수가 다른 글자(v15)</option>'),
]


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0][:2], pts[-1][:2]
    dx, dy = x2 - x1, y2 - y1
    n = (dx * dx + dy * dy) ** 0.5 or 1e-9
    closed = n < 1e-6
    best, idx = -1, 0
    for i in range(1, len(pts) - 1):
        d = (((pts[i][0] - x1) ** 2 + (pts[i][1] - y1) ** 2) ** 0.5 if closed
             else abs(dy * (pts[i][0] - x1) - dx * (pts[i][1] - y1)) / n)
        if d > best:
            best, idx = d, i
    if best <= eps:
        return [pts[0], pts[-1]]
    return rdp(pts[:idx + 1], eps)[:-1] + rdp(pts[idx:], eps)


def load(kind, path):
    raw = json.loads((ROOT / path).read_text(encoding='utf-8'))
    if kind == 'ref':
        return {c: {'s': [{'p': [[p[0], p[1], NOMINAL_W] for p in s]} for s in g]} for c, g in raw['glyphs'].items()}
    return {c: g for c, g in raw.items() if len(c) == 1 and 0xAC00 <= ord(c) <= 0xD7A3}


def main():
    versions, allchars = [], set()
    for key, label, kind, path, note, why in VERSIONS:
        data = load(kind, path)
        strokes, status = {}, {}
        for c, g in data.items():
            if not g.get('s'):
                continue
            st, e, r, _ = check_glyph(c, g, standard_strokes(c), None)
            status[c] = [st, ' | '.join(e), ' | '.join(r)]
            out = []
            for s in g['s']:
                flat = []
                for p in rdp([p[:3] for p in s['p']], 2.5):
                    flat += [round(p[0]), round(p[1])] + ([round(p[2])] if kind == 'glyph' else [])
                out.append(flat)
            strokes[c] = out
        allchars |= set(strokes)
        cnt = Counter(v[0] for v in status.values())
        rule = {'오류': Counter(), '검토': Counter()}
        for st in status.values():
            for k, txt in (('오류', st[1]), ('검토', st[2])):
                for code in {x.split()[0] for x in txt.split(' | ') if x}:
                    rule[k][code] += 1
        versions.append({'key': key, 'label': label, 'kind': kind, 'src': path, 'note': note, 'why': why, 'url': GH + path,
                         'rules': {k: c.most_common() for k, c in rule.items()},
                         'count': {k: cnt.get(k, 0) for k in ('통과', '검토', '오류')}, 'n': len(strokes),
                         'strokes': strokes, 'status': status})
        print(key, len(strokes), dict(cnt))
    chars = sorted(allchars)
    OUT.mkdir(parents=True, exist_ok=True)
    blob = json.dumps({'chars': chars, 'canon': {c: standard_strokes(c) for c in chars}, 'nominalW': NOMINAL_W,
                       'versions': versions}, ensure_ascii=False, separators=(',', ':'))
    (OUT / 'data.json').write_text(blob, encoding='utf-8')
    tpl = TPL.read_text(encoding='utf-8')
    for a, b in PATCH:
        if tpl.count(a) != 1:
            sys.exit(f'템플릿에서 못 찾음(또는 여러 번): {a[:60]}')
        tpl = tpl.replace(a, b)
    (OUT / 'index.html').write_text(tpl, encoding='utf-8')
    marker = '<dialog id="dlg">'
    single = tpl.replace(marker, f'<script type="application/json" id="embedded">{blob.replace("</", "<\\/")}</script>\n{marker}', 1)
    (OUT / 'gungseo_compare_v15.html').write_text(single, encoding='utf-8')
    print('standalone bytes', (OUT / 'gungseo_compare_v15.html').stat().st_size)


if __name__ == '__main__':
    main()
