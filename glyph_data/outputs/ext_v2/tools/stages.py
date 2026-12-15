"""ext_v2 새 100자: 생성 결과에 채택안과 같은 후처리를 단계별로 적용하고, 글자마다 단계별 점수를 낸다 (2026-12-15).

단계 (채택안이 거친 순서와 같음, 새 글자만):
  post   = scripts/postprocess.py --no-drop
  smooth = scripts/smooth_strokes.py --slope 1.0  (smooth_v6·v7 설정)
  jamo   = scripts/fix_jamo_bars.py               (smooth_v8~v11)
  jieut  = scripts/unify_jieut_touch.py           (smooth_v12)
  siot   = fix_manual_v13.siot_heads 규칙         (smooth_v13)
점수: 검사기(check_glyph), 표준 획순(hangul-writer 11172자, compare_standard.compare), 자모 정답(jamo_answer), 글자 IoU.
usage: python3 outputs/ext_v2/tools/stages.py   (glyph_data/에서)
결과: outputs/ext_v2/<변형>/<단계>/glyphData_best.json, outputs/ext_v2/stages.json
"""
import json
import subprocess
import sys
from pathlib import Path

GD = Path(__file__).resolve().parents[3]
O = GD / 'outputs/ext_v2'
sys.path[:0] = [str(GD / 'src'), str(GD / 'scripts')]
from gungseo_strokes.checker import check_glyph  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402
import compare_standard as cs  # noqa: E402
from fix_manual_v13 import siot_heads, siot_plan, apply  # noqa: E402

CHARS = (O / 'chars.txt').read_text().strip()
HW = json.loads((O / 'hw11172.strokes.json').read_text())['glyphs']


def run(*a):
    r = subprocess.run([sys.executable, *map(str, a)], cwd=GD, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f'실패: {a}\n{r.stdout}\n{r.stderr}')


def siot(src, out):
    d = json.loads(src.read_text()); res = dict(d)
    for c in CHARS:
        hits = siot_heads(d[c])
        if hits:
            res[c] = apply(c, d[c], siot_plan(d[c], hits))
    out.mkdir(parents=True, exist_ok=True)
    (out / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))


def main():
    out = {}
    for var in ('composed', 'hw'):
        V = O / var
        if V.exists():
            sys.exit(f'{V} 이미 있음')
        V.mkdir()
        run('scripts/postprocess.py', O / f'gen_{var}/glyphData.json', V / 'post.json', '--no-drop')
        run('scripts/smooth_strokes.py', V / 'post.json', V / 'smooth', '--slope', '1.0')
        # fix_jamo_bars의 수동 편집(MANUAL)이 '됐'을 입력에 있다고 가정 → 채택안의 됐(이미 정답, 건너뜀)을 넣어 줌
        sm = json.loads((V / 'smooth/glyphData_best.json').read_text())
        sm['됐'] = json.loads((GD / 'outputs/smooth_v14/glyphData_best.json').read_text())['됐']
        (V / 'smooth_in.json').write_text(json.dumps(sm, ensure_ascii=False))
        run('scripts/fix_jamo_bars.py', V / 'smooth_in.json', V / 'jamo')
        run('scripts/unify_jieut_touch.py', V / 'jamo/glyphData_best.json', V / 'jieut')
        siot(V / 'jieut/glyphData_best.json', V / 'siot')
        stages = {'post': V / 'post.json'} | {s: V / s / 'glyphData_best.json' for s in ('smooth', 'jamo', 'jieut', 'siot')}
        for st, p in stages.items():
            d = json.loads(p.read_text())
            for c in CHARS:
                g = d[c]; status, e, r, _ = check_glyph(c, g, standard_strokes(c), None)
                std = cs.compare(HW[c], [s['p'] for s in g['s']])
                out.setdefault(c, {})[f'{var}/{st}'] = {'check': status, 'why': e + r, 'std': std[0], 'std_why': std[1],
                                                       'n': len(g['s']), 'want': standard_strokes(c)}
    (O / 'stages.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
    for k in next(iter(out.values())):
        ok = sum(v[k]['check'] == '통과' and v[k]['std'] == 'ok' for v in out.values())
        print(k, '통과', sum(v[k]['check'] == '통과' for v in out.values()), '오류', sum(v[k]['check'] == '오류' for v in out.values()),
              '표준일치', sum(v[k]['std'] == 'ok' for v in out.values()), '둘다', ok)


if __name__ == '__main__':
    main()
