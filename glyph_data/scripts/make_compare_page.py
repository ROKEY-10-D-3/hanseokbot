"""Build data.json for the stroke-order comparison page (outputs/compare_page_v1/).

Every version is scored again here with the current checker (src/gungseo_strokes/checker.py),
so the status of all columns uses one rule set. Reference files (.strokes.json) have no brush
width: they get a nominal width (NOMINAL_W) for the checker and for drawing.
usage: python scripts/make_compare_page.py
"""
import json, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.checker import check_glyph  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402

OUT = ROOT / 'outputs/compare_page_v1'
NOMINAL_W = 60
GH = 'https://github.com/ROKEY-10-D-3/hanseokbot/blob/main/glyph_data/'
VERSIONS = [  # key, label, kind, path, note, why (human reading of the scores below; 추정 marked)
    ('std', '인쇄체 획순 (hangul-writer)', 'ref', 'data/references/hangul-writer-650.strokes.json',
     'mirodn/hangul-writer(MIT, 커밋 cb82afa)의 자모 획순을 그 저장소 규칙으로 조합한 인쇄체. 공식 교과서 획순이 아님(ㅈ 3획·ㅊ 4획).',
     '오류 12자는 모두 ㅂ+세로 모음(바·박·비…)의 R3. 인쇄체 ㅂ의 오른쪽 세로획이 길어서 검사기가 모음 기둥으로 본 것으로 보임(추정, 검사기는 궁서체 배치에 맞춰져 있음). 붓 폭 정보가 없어 폭 60으로 가정.'),
    ('tegaki', 'Tegaki 첫 결과', 'glyph', 'data/chosun_gs/glyphData.json',
     '팀이 처음 받은 Tegaki Raster 출력 650자. 레퍼런스 없이 템플릿 획순.',
     'Raster 방식 출력이라 한 점짜리·짧은 조각 획(R8 337자)과 획 수 차이(R1)가 많고, 조각 순서가 뒤섞여 초성·모음·받침 순서(R3 505자)와 거꾸로 긋기(R2b 438자)가 대부분 걸림. 저장소에 없는 기본 설정 재생성 데이터(예전 채점 오류 429자)와는 다른 데이터.'),
    ('rokey', '팀원 레퍼런스', 'ref', 'data/references/rokey-gungseo-autofix.strokes.json',
     '팀원 제공 레퍼런스(12/11, "책" 수동 수정 규칙으로 재구성). Tegaki 입력용 중심선.',
     '사람이 정리한 중심선이라 방향 오류는 적음. 오류는 되짚기(R5)·획 수 초과(R1)가 주이고, 검토 대부분은 궁서체에서 이어 쓴 획 때문에 획 수가 기준보다 적은 것(R1 146자, 팀 미결정). 붓 폭이 없어 폭 60으로 가정.'),
    ('sujung', '팀 수동 수정', 'ref', 'data/references/sujung.strokes.json',
     '팀 수동 수정본 glyphData_sujung을 변환. 규칙 보정 없음.',
     '팀원 레퍼런스를 손으로 더 고친 것이라 획 수 초과(R1 오류)가 61→41자로 줄어 통과가 가장 많음(레퍼런스 중). 남은 오류는 되짚기(R5)·파임/삐침 순서(X2). 붓 폭이 없어 폭 60으로 가정.'),
    ('fix2', '보정 레퍼런스', 'ref', 'data/references/gungseo-sujung-fix2.strokes.json',
     'sujung으로 Tegaki를 돌린 결과에 규칙 보정 2회(build_reference.py). 12/11 이전 채택 레퍼런스.',
     'Tegaki 생성 결과의 경로를 다시 레퍼런스로 쓴 것이라 생성 과정의 잔떨림이 남아 되짚기(R5 252자)·지그재그(R6 208자)가 많이 걸림. 폭 60 가정이라 되짚기 문턱(최소 48fu)이 실제 붓 폭보다 낮게 잡혔을 수 있음(추정). 획 순서 자체는 sujung과 거의 같음.'),
    ('best', '이전 채택 (12/11)', 'glyph', 'outputs/stroke_fix_v1/glyphData_best_hangul.json',
     '글자별로 Tegaki 원본·Studio·작업 후보·수정본 중 오류가 가장 적은 것을 고르고, 그림으로 확인한 수정 137자를 고정. 653자.',
     '실제 붓 폭으로 채점. 남은 오류는 되짚기(R5 160자)·부분 역방향(R2b 102자) 같은 경로 세부 문제와, 실기에서 발견해 나중에 추가한 규칙 X3(기둥 가로지르기 23자)·X4(가로획 거꾸로 13자).'),
    ('v2', '현재 채택 (12/12)', 'glyph', 'outputs/stroke_order_v2/glyphData_best_hangul.json',
     'stroke_order_v2: 이전 채택에 HMI용 19자 추가 + 기둥 가로지르기(X3) 22자·가로획 거꾸로 꺾기(X4) 10자 고침. 로봇이 쓰는 데이터(data/adopted.json). 672자.',
     '이전 채택 대비 X3·X4 오류가 사라져 오류 203→183, 통과 411→449(19자 추가 포함). 남은 오류는 대부분 되짚기(R5 152자)·부분 역방향(R2b 98자). 검토는 지그재그(R6)와 이어 쓴 획으로 획 수가 적은 것(R1).'),
]


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0][:2], pts[-1][:2]
    dx, dy = x2 - x1, y2 - y1
    n = (dx * dx + dy * dy) ** 0.5 or 1e-9
    best, idx = -1, 0
    closed = (dx * dx + dy * dy) ** 0.5 < 1e-6  # closed loop (ㅇ): chord is a point, use distance to it
    for i in range(1, len(pts) - 1):
        if closed:
            d = ((pts[i][0] - x1) ** 2 + (pts[i][1] - y1) ** 2) ** 0.5
        else:
            d = abs(dy * (pts[i][0] - x1) - dx * (pts[i][1] - y1)) / n
        if d > best:
            best, idx = d, i
    if best <= eps:
        return [pts[0], pts[-1]]
    return rdp(pts[:idx + 1], eps)[:-1] + rdp(pts[idx:], eps)


def load(kind, path):
    raw = json.loads((ROOT / path).read_text(encoding='utf-8'))
    if kind == 'ref':
        raw = raw['glyphs']
        return {c: {'s': [{'p': [[p[0], p[1], NOMINAL_W] for p in s]} for s in g]} for c, g in raw.items()}
    return {c: g for c, g in raw.items() if len(c) == 1 and 0xAC00 <= ord(c) <= 0xD7A3}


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
            pts = rdp([p[:3] for p in s['p']], 2.5)
            flat = []
            for p in pts:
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
canon = {c: standard_strokes(c) for c in chars}
OUT.mkdir(parents=True, exist_ok=True)
(OUT / 'data.json').write_text(json.dumps({'chars': chars, 'canon': canon, 'nominalW': NOMINAL_W, 'versions': versions},
                                          ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
print('bytes', (OUT / 'data.json').stat().st_size)

# Standalone copy: data inside the HTML, so it opens by double-click (file://) or from any static host.
tpl = (OUT / 'index.html').read_text(encoding='utf-8')
blob = (OUT / 'data.json').read_text(encoding='utf-8').replace('</', '<\\/')
marker = '<dialog id="dlg">'
assert marker in tpl
single = tpl.replace(marker, f'<script type="application/json" id="embedded">{blob}</script>\n{marker}', 1)
(OUT / 'gungseo_compare.html').write_text(single, encoding='utf-8')
print('standalone bytes', (OUT / 'gungseo_compare.html').stat().st_size)
