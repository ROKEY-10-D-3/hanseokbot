"""ext_v2: 글자마다 단계별 후보(stages.py 결과) 중 하나를 고른다 (2026-12-15).

순위: (1) 검사기 통과 + 표준 획순 일치 + 자모 정답 모두 맞음 (2) 판정(통과 > 검토 > 오류) (3) 표준 일치 (4) 글자 IoU.
같으면 후처리를 더 거친 단계(composed/siot 쪽)를 쓴다. --force 글자=변형/단계 로 그림 확인 뒤 지정할 수 있다.
usage: python3 outputs/ext_v2/tools/pick.py [--force 글자=composed/jamo ...]
결과: outputs/ext_v2/picked.json (새 100자 glyphData), outputs/ext_v2/picked_log.json
"""
import json
import sys
from pathlib import Path

GD = Path(__file__).resolve().parents[3]
O = GD / 'outputs/ext_v2'
sys.path[:0] = [str(GD / 'src'), str(GD / 'scripts')]
from gungseo_strokes.checker import iou_metrics  # noqa: E402
import jamo_answer as J  # noqa: E402

FONT = GD / 'data/chosun_gs/chosun.ttf'
RANK = {'통과': 0, '검토': 1, '오류': 2}
ORDER = [f'{v}/{s}' for v in ('composed', 'hw') for s in ('siot', 'jieut', 'jamo', 'smooth', 'post')]


def path(k):
    v, s = k.split('/')
    return O / v / ('post.json' if s == 'post' else f'{s}/glyphData_best.json')


def main():
    force = dict(a.split('=') for a in sys.argv[sys.argv.index('--force') + 1:]) if '--force' in sys.argv else {}
    stages = json.loads((O / 'stages.json').read_text())
    table = J.load_table() if hasattr(J, 'load_table') else json.loads((GD / 'data/jamo/answer_table.json').read_text())
    data = {k: json.loads(path(k).read_text()) for k in ORDER}
    out, log = {}, {}
    for c, by in stages.items():
        cand = []
        for k in ORDER:
            g = data[k][c]; s = by[k]
            jm = all(x[2] for x in J.check({c: g}, table)[1][c])
            io = iou_metrics([c], {c: g}, FONT)[c][0]
            good = s['check'] == '통과' and s['std'] == 'ok' and jm
            cand.append(((not good, RANK[s['check']], s['std'] != 'ok', not jm, -round(io, 3), ORDER.index(k)), k, s, jm, io))
        cand.sort(key=lambda x: x[0])
        pick = next(x for x in cand if x[1] == force[c]) if c in force else cand[0]
        _, k, s, jm, io = pick
        out[c] = data[k][c]
        log[c] = {'from': k, 'check': s['check'], 'why': s['why'], 'std': s['std'], 'std_why': s['std_why'], 'jamo_ok': jm,
                  'iou': round(io, 4), 'forced': c in force}
    (O / 'picked.json').write_text(json.dumps(out, ensure_ascii=False))
    (O / 'picked_log.json').write_text(json.dumps(log, ensure_ascii=False, indent=1))
    good = [c for c, r in log.items() if r['check'] == '통과' and r['std'] == 'ok' and r['jamo_ok']]
    print('모두 맞음', len(good), '/', len(log))
    for c, r in log.items():
        if c not in good:
            print(' ', c, r['from'], r['check'], r['why'][:2], r['std'], r['std_why'][:60], '자모', r['jamo_ok'], r['iou'])


if __name__ == '__main__':
    main()
