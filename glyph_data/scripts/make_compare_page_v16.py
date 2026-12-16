"""v15 · v16 획순 + IoU 비교 페이지 (outputs/compare_page_v6/) 만들기 (2026-12-15).

화면은 팀 비교 페이지(outputs/compare_page_v1/index.html)를 그대로 쓰고 다음만 바꾼다. v1~v5 폴더는 고치지 않는다.
- 비교 버전: 표준(hangul-writer) · v13 · v14 · 이전 채택 v15 · 채택 v16
- 글자마다 IoU(각 버전 scores/*.csv)를 표시하고, IoU가 많이 오른 글자·낮은 글자 순으로 볼 수 있다
- 회색 배경을 '획을 붓 굵기로 부풀린 모양' 대신 폰트 원본 외곽선(chosun.ttf)으로 그린다 → 못 채운 곳이 회색으로 남는다
판정은 모든 버전을 지금 검사기(src/gungseo_strokes/checker.py)로 다시 채점한 값.
usage: cd glyph_data && python3 scripts/make_compare_page_v16.py
결과: outputs/compare_page_v6/index.html(data.json을 불러오는 틀), data.json, gungseo_compare_v16.html(데이터 포함 한 파일)
"""
import csv, json, sys
from collections import Counter
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

from make_compare_page_v15 import GH, NOMINAL_W, PATCH as PATCH15, ROOT, TPL, VERSIONS as V15, load, rdp
from gungseo_strokes.checker import check_glyph
from gungseo_strokes.hangul import standard_strokes

OUT = ROOT / 'outputs/compare_page_v6'
OLD = {v[0]: v for v in V15}
for k, a, b in [  # 12/16 검사기 예외로 벤이 모든 버전에서 통과 → v15 페이지 설명의 벤 문구를 바꿈
        ('v13', '↗ 규칙(X1)에 걸림(그림상 맞음)', '↗ 규칙(X1)에 걸리던 것을 검사기 예외로 풂(12/16)'),
        ('v14', '남은 오류 벤은 폰트 ㅂ 가운데 가로가 −32°라 ↗ 규칙(X1)에 걸림(그림상 맞음)', '벤은 ↗ 규칙(X1)에 걸리던 것을 검사기 예외로 풂(12/16)'),
        ('v15', '남은 오류 벤(X1, 폰트 모양)', '벤은 검사기 예외로 풂(12/16)')]:
    assert a in OLD[k][-1], (k, a)
    OLD[k] = (*OLD[k][:-1], OLD[k][-1].replace(a, b))
VERSIONS = [
    OLD['std'], OLD['v13'], OLD['v14'], (OLD['v15'][0], '이전 채택 v15 (12/15)', *OLD['v15'][2:]),
    ('v16', '현재 채택 v16 (12/15)', 'glyph', 'outputs/smooth_v16/glyphData_best_hangul.json',
     'smooth_v16: 획 개수·순서·방향은 v15 그대로, 위치와 폭을 폰트 먹에 맞추고(v3 내접원 중심선 + 점 조정) 획 경계·시작점을 바로잡음. 772자. 로봇·HMI가 쓰는 데이터. 실기 전.',
     '판정은 v15와 같음(772자 모두). 평균 IoU 0.9597 → 0.9868, 내려간 글자 없음. 급·압·쁜의 ㅂ 머리, 됩·됐의 ㅗ 세로, 좌·죄·족·최의 삐침 시작, 에·예의 ㅇ 시작점 등을 바로잡음. 벤은 ㅂ 가운데 가로가 폰트 모양대로 33° 기울어 오류로 나오던 것을 검사기 예외로 풂(12/16).'),
]
SWAP = [  # (v15 페이지 치환 결과에서 찾을 글, 바꿀 글). 하나라도 안 맞으면 멈춤
    ('궁서체 획순 비교 — v13 · v14 · v15', '궁서체 획순 비교 — v15 · v16'),
    ('궁서체 획순 비교 · v13 → v14 → v15', '궁서체 획순·IoU 비교 · v15 → v16'),
    ("const silV=v.key==='std'?v:(V.v15.strokes[c]?V.v15:v);", "const silV=v;"),
    ("if(o.sil){", "if(o.sil&&v.key!=='std'&&D.outline[c])out+=`<path d=\"${D.outline[c]}\" fill=\"var(--sil)\"/>`;else if(o.sil){"),
    ("const a=V.v14.status[c],b=V.v15.status[c];", "const a=V.v15.status[c],b=V.v16.status[c];"),
    ("if(sp==='changed'){const a=V.v14.strokes[c],b=V.v15.strokes[c];return !a&&!!b}\n", "if(sp==='gain'||sp==='low')return !!V.v16.iou[c];\n"),
    ("  return true;\n });\n}", "  return true;\n }).sort((a,b)=>sp==='gain'?(V.v16.iou[b]-V.v15.iou[b])-(V.v16.iou[a]-V.v15.iou[a]):sp==='low'?V.v16.iou[a]-V.v16.iou[b]:0);\n}"),
    ("if(sp==='demo'){const a=V.std.strokes[c],b=V.v15.strokes[c];", "if(sp==='demo'){const a=V.std.strokes[c],b=V.v16.strokes[c];"),
    ("(V.v15.strokes[c]?'v15':", "(V.v16.strokes[c]?'v16':"),
    ("store.get('show',['std','v13','v14','v15'])", "store.get('show',['std','v15','v16'])"),
    ("$('fVer').value='v15';", "$('fVer').value='v16';"),
    ('<option value="changed">v15에서 새로 넣은 글자(100자)</option>',
     '<option value="gain">v15 → v16에서 IoU가 많이 오른 순</option>\n     <option value="low">v16 IoU가 낮은 순</option>'),
    ('v14 → v15에서 판정이 좋아진 글자', 'v15 → v16에서 판정이 좋아진 글자'),
    ('v14 → v15에서 판정이 나빠진 글자', 'v15 → v16에서 판정이 나빠진 글자'),
    ('표준 획순과 획 수가 다른 글자(v15)', '표준 획순과 획 수가 다른 글자(v16)'),
    ("` <small>(기준 ${ref})</small>`:''}</span></div>", "` <small>(기준 ${ref})</small>`:''}</span>${v.iou[c]?`<span>IoU <b>${v.iou[c].toFixed(3)}</b></span>`:''}</div>"),
    ("· 오류 ${v.count['오류']}</small></button>", "· 오류 ${v.count['오류']}${v.meanIou?` · IoU ${v.meanIou.toFixed(4)}`:''}</small></button>"),
    ('회색 = 현재 채택 데이터를 붓 폭으로 그린 모양(원본 폰트 외곽선 아님)', '회색 = 폰트 원본 글자 모양(색으로 안 덮인 회색 = 못 채운 곳)'),
    ('획 데이터의 원본 글꼴. 이 페이지에는 글꼴 파일·외곽선을 넣지 않음', '획 데이터의 원본 글꼴. 회색 배경으로 772자의 원본 외곽선을 그대로 그림(글꼴 파일은 넣지 않음)'),
    ("store.get('word','한석봇')", "store.get('word','쇼급됩')"),
    ('glyph_data/scripts/make_compare_page.py', 'glyph_data/scripts/make_compare_page_v16.py'),
    ('넓이 일치도(IoU)는 원본 폰트 파일이 저장소에 없어 빠졌습니다. 그래서 RESULTS.md의 수치와 다를 수 있습니다.',
     '표준 획순에는 IoU가 없습니다. IoU는 폰트 원본 외곽선과 획(붓 굵기)이 겹치는 비율로, 각 버전 scores/*.csv 값입니다. 화면의 획은 점을 조금 줄여 그린 것이라 계산에 쓴 점과 아주 조금 다릅니다. 종이에 쓴 글씨의 값이 아닙니다.'),
]


def outlines(chars):
    tt = TTFont(ROOT / 'data/chosun_gs/chosun.ttf'); gs, cm, k = tt.getGlyphSet(), tt.getBestCmap(), 1000 / tt['head'].unitsPerEm
    out = {}
    for c in chars:
        pen = SVGPathPen(gs, ntos=lambda v: str(round(v))); gs[cm[ord(c)]].draw(TransformPen(pen, (k, 0, 0, -k, 0, 0))); out[c] = pen.getCommands()
    return out


def main():
    versions, allchars = [], set()
    for key, label, kind, path, note, why in VERSIONS:
        strokes, status, iou = {}, {}, {}
        for c, g in load(kind, path).items():
            if not g.get('s'):
                continue
            st, e, r, _ = check_glyph(c, g, standard_strokes(c), None)
            status[c] = [st, ' | '.join(e), ' | '.join(r)]
            strokes[c] = [[round(v) for p in rdp([p[:3] for p in s['p']], 1.5) for v in (p if kind == 'glyph' else p[:2])] for s in g['s']]
        if kind == 'glyph':
            name = path.split('/')[1]
            with (ROOT / f'outputs/{name}/scores/{name}.csv').open(encoding='utf-8') as f:
                iou = {r['char']: round(float(r['iou']), 4) for r in csv.DictReader(f)}
            assert set(iou) == set(strokes), name
        allchars |= set(strokes)
        cnt = Counter(v[0] for v in status.values()); rule = {'오류': Counter(), '검토': Counter()}
        for st in status.values():
            for k, txt in (('오류', st[1]), ('검토', st[2])):
                rule[k].update({x.split()[0] for x in txt.split(' | ') if x})
        versions.append({'key': key, 'label': label, 'kind': kind, 'src': path, 'note': note, 'why': why, 'url': GH + path,
                         'rules': {k: c.most_common() for k, c in rule.items()},
                         'count': {k: cnt.get(k, 0) for k in ('통과', '검토', '오류')}, 'n': len(strokes),
                         'iou': iou, 'meanIou': sum(iou.values()) / len(iou) if iou else 0, 'strokes': strokes, 'status': status})
        print(key, len(strokes), dict(cnt), round(versions[-1]['meanIou'], 4))
    chars = sorted(allchars)
    OUT.mkdir(parents=True, exist_ok=True)
    blob = json.dumps({'chars': chars, 'canon': {c: standard_strokes(c) for c in chars}, 'nominalW': NOMINAL_W,
                       'outline': outlines(chars), 'versions': versions}, ensure_ascii=False, separators=(',', ':'))
    (OUT / 'data.json').write_text(blob, encoding='utf-8')
    tpl = TPL.read_text(encoding='utf-8')
    for a, b in PATCH15 + SWAP:
        if tpl.count(a) != 1:
            sys.exit(f'템플릿에서 못 찾음(또는 여러 번): {a[:60]}')
        tpl = tpl.replace(a, b)
    tpl = tpl.replace("'gso15:", "'gso16:")
    (OUT / 'index.html').write_text(tpl, encoding='utf-8')
    marker = '<dialog id="dlg">'
    assert tpl.count(marker) == 1
    single = tpl.replace(marker, f'<script type="application/json" id="embedded">{blob.replace("</", "<" + chr(92) + "/")}</script>\n{marker}', 1)
    (OUT / 'gungseo_compare_v16.html').write_text(single, encoding='utf-8')
    print('standalone bytes', (OUT / 'gungseo_compare_v16.html').stat().st_size)


if __name__ == '__main__':
    main()
