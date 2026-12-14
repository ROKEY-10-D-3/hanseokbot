"""자모 획순 정답표(data/jamo/answer_table.json)와 glyphData 대조.

usage: python3 scripts/jamo_answer.py outputs/<새 실행명> [glyphData.json]   (기본: 채택안 data/adopted.json)

글자마다 획을 초성·중성·받침 영역으로 나눠(근사, outputs/jamo_v1/tools/jamo_survey.py와 같은 기준) 각 자모의
획 수와 획별 방향 부호가 정답과 맞는지 본다. 자모·자리별로 정답과 같은 글자 비율, 다르게 쓰는 방식 상위,
예시 글자를 OUT/check.json, OUT/RESULTS.md에 쓰고 docs/JAMO_ANSWER.md(정답표 + 대조 요약)를 다시 만든다.
영역 나누기는 근사다(획이 이어지거나 자모가 겹치면 섞임). 정답의 근거는 표의 basis이고, 대조는 데이터 확인용이다.
"""
import csv, hashlib, json, re, subprocess, sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.checker import check_glyph, resample  # noqa: E402
from gungseo_strokes.hangul import decompose, standard_strokes, VERT, HORI  # noqa: E402

TABLE = ROOT / 'data/jamo/answer_table.json'
ARROW = '→↓←↑'


SHORT = 200.0   # 이보다 짧은 획(점·곁획)은 시작→끝 한 방향으로 읽음 (12/13: ㅗ·ㅚ 점 ↘ 사선이 '→'·'↓→↓'로 읽히던 문제)


def code(p, min_run=60.0):
    q = resample(np.asarray(p, float)[:, :2], 10.0)
    if len(q) < 2:
        return '·'
    L = float(np.linalg.norm(np.diff(q, axis=0), axis=1).sum())
    if min_run <= L < SHORT:          # a short stroke has one direction: the chord's main axis
        dx, dy = q[-1] - q[0]
        if np.hypot(dx, dy) < 0.5 * L:
            return '·'                    # a hook that comes back on itself: no direction
        return ARROW[(0 if dx >= 0 else 2) if abs(dx) >= abs(dy) else (1 if dy >= 0 else 3)]
    d = np.diff(q, axis=0)
    k = np.where(np.abs(d[:, 0]) >= np.abs(d[:, 1]), np.where(d[:, 0] >= 0, 0, 2), np.where(d[:, 1] >= 0, 1, 3))
    runs = []
    for v, s in zip(k, np.linalg.norm(d, axis=1)):
        if runs and runs[-1][0] == v: runs[-1][1] += s
        else: runs.append([v, s])
    out = []
    for v, s in runs:
        if s >= min_run and (not out or out[-1] != v): out.append(v)
    return ''.join(ARROW[v] for v in out) or '·'


def expand(table):
    """자모 → 획 정답 목록 (조합 자모는 풀어서)."""
    ent = {**table['consonants'], **table['vowels']}
    def strokes(j):
        e = ent[j]
        return [s for k in e['compose'] for s in strokes(k)] if 'compose' in e else e['strokes']
    return {j: strokes(j) for j in ent}, ent


def regions(c, g, counts):
    """(초성 획, 중성 획, 받침 획), 나눈 방법. 획 수가 정답과 같으면 쓰는 순서대로 정답 획 수만큼 자름(순서 대조),
    다르면 획 중심 위치로 나눔(근사)."""
    S = [s['p'] for s in g['s']]
    if len(S) == sum(counts):
        a, b = counts[0], counts[0] + counts[1]
        return [S[:a], S[a:b], S[b:]], '순서'
    return _geo(c, S), '위치'


def _geo(c, S):
    pts = np.concatenate([np.asarray(p, float)[:, :2] for p in S]); lo = pts.min(0); sz = np.maximum(pts.max(0) - lo, 1)
    cen = [(np.asarray(p, float)[:, :2].mean(0) - lo) / sz for p in S]
    ini, vow, fin = decompose(c)
    F = [i for i in range(len(S)) if fin and cen[i][1] > 0.62]
    rest = [i for i in range(len(S)) if i not in F]
    if vow in VERT: I = [i for i in rest if cen[i][0] < 0.45]
    elif vow in HORI: I = [i for i in rest if cen[i][1] < 0.45]
    else: I = [i for i in rest if cen[i][0] < 0.5 and cen[i][1] < 0.45]
    V = [i for i in rest if i not in I]
    return [[S[i] for i in X] for X in (I, V, F)]


def stroke_ok(a, s):
    """획 하나. 세로 계열(↓↙↘) 획은 머리의 → 하나(궁서체 기필 모양)를 허용한다. 가로획 머리 가시(←)는 허용하지 않음."""
    return bool(re.fullmatch(a['re'], s) or (a['show'][0] in '↓↙↘' and s[:1] == '→' and re.fullmatch(a['re'], s[1:])))


def match(strokes, answer):
    sig = [code(p) for p in strokes]
    ok = len(sig) == len(answer) and all(stroke_ok(a, s) for a, s in zip(answer, sig))
    return ok, ' | '.join(sig)


def check(data, table):
    """(자모·자리별 집계 rows, 글자별 [자모, 자리, 맞음, 부호, 나눈 방법] 목록, 검사기 판정)."""
    ans, ent = expand(table)
    verdict = {c: check_glyph(c, g, standard_strokes(c), None)[0] for c, g in data.items()}
    stat = defaultdict(lambda: {'n': 0, 'ok': 0, 'ok_pass': 0, 'n_pass': 0, 'bad': Counter(), 'bad_ex': defaultdict(list), 'ok_ex': []})
    per_char = {}
    for c, g in data.items():
        ini, vow, fin = decompose(c)
        parts, how = regions(c, g, [len(ans[j]) if j else 0 for j in (ini, vow, fin)])
        vk = '세로' if vow in VERT else '가로' if vow in HORI else '섞임'
        res = []
        for (j, pos), st in zip(((ini, f'초성·{vk}모음'), (vow, '중성'), (fin, '받침')), parts):
            if not j: continue
            ok, sig = match(st, ans[j])
            s = stat[(j, pos)]; s['n'] += 1; s['ok'] += ok
            if verdict[c] == '통과': s['n_pass'] += 1; s['ok_pass'] += ok
            if ok: s['ok_ex'].append(c)
            else: s['bad'][sig] += 1; s['bad_ex'][sig].append(c)
            res.append([j, pos, ok, sig, how])
        per_char[c] = res

    rows = []
    for (j, pos), s in sorted(stat.items(), key=lambda kv: (list(ent).index(kv[0][0]), kv[0][1])):
        rows.append({'jamo': j, 'pos': pos, 'n': s['n'], 'ok': s['ok'], 'n_pass': s['n_pass'], 'ok_pass': s['ok_pass'],
                     'ok_ex': ''.join(s['ok_ex']),
                     'bad': [[sig, k, ''.join(s['bad_ex'][sig])] for sig, k in s['bad'].most_common()]})
    return rows, per_char, verdict


def main(argv):
    if not argv:
        sys.exit(__doc__)
    out = ROOT / argv[0]
    if out.exists():
        sys.exit(f'이미 있음: {out}')
    adopted = json.loads((ROOT / 'data/adopted.json').read_text())
    gpath = ROOT / (argv[1] if len(argv) > 1 else adopted['glyphs'])
    table = json.loads(TABLE.read_text())
    data = {c: g for c, g in json.loads(gpath.read_text()).items() if len(c) == 1 and '가' <= c <= '힣'}
    rows, per_char, verdict = check(data, table)
    full = sum(all(r[2] for r in v) for v in per_char.values())
    summary = {'glyphs': str(gpath.relative_to(ROOT) if gpath.is_relative_to(ROOT) else gpath), 'n': len(data), 'all_jamo_ok': full,
               'passed': sum(v == '통과' for v in verdict.values()),
               'passed_and_ok': sum(verdict[c] == '통과' and all(r[2] for r in v) for c, v in per_char.items())}
    ans, ent = expand(table)
    out.mkdir(parents=True)
    (out / 'check.json').write_text(json.dumps({'summary': summary, 'rows': rows, 'per_char': per_char}, ensure_ascii=False, separators=(',', ':')))


    def pct(a, b): return f'{a}/{b} ({100 * a / b:.0f}%)' if b else '-'
    md = ['# 자모 정답 대조 결과', '', f'입력 `{summary["glyphs"]}` {summary["n"]}자, 정답 `data/jamo/answer_table.json`.',
          f'- 모든 자모가 정답과 같은 글자: {pct(full, len(data))}',
          f'- 검사기 통과 {summary["passed"]}자 중 모든 자모가 정답과 같은 글자: {summary["passed_and_ok"]}',
          '- 영역 나누기는 근사라 "다름"에는 영역이 섞인 경우도 들어 있다(그림 확인 필요).', '',
          '| 자모 | 자리 | 정답과 같음 | 통과 글자 중 같음 | 다르게 쓰는 방식 상위 (부호 · 글자 수 · 예) |', '|---|---|---|---|---|']
    for r in rows:
        bad = '<br>'.join(f'`{b[0]}` · {b[1]} · {b[2][:6]}' for b in r['bad'][:3])
        md.append(f"| {r['jamo']} | {r['pos']} | {pct(r['ok'], r['n'])} | {pct(r['ok_pass'], r['n_pass'])} | {bad} |")
    (out / 'RESULTS.md').write_text('\n'.join(md) + '\n')

    # 사람용 정답표 문서
    doc = ['# 궁서체 자모 획순 정답표', '', '> 자동 생성: `python3 scripts/jamo_answer.py outputs/<실행명>` (원본 `data/jamo/answer_table.json`, 고칠 때는 json을 고치고 다시 만든다).', '',
           f"- 기준: {table['basis']}", f"- {table['order']}", f"- {table['code']} 200 fu 미만의 짧은 획(점·곁획)은 시작→끝을 잇는 방향 하나로 읽는다(12/13). 세로 계열(↓↙↘) 획은 머리의 → 하나(궁서체 기필 모양)를 허용하고, 획 수가 정답과 같은 글자는 쓰는 순서대로 초성·중성·받침 획 수만큼 잘라 비교한다(다르면 위치로 근사).", '',
           '근거: ' + ' / '.join(f'**{k}** {v}' for k, v in table['basis_tags'].items()), '']
    agg = defaultdict(lambda: [0, 0])
    for r in rows: agg[r['jamo']][0] += r['ok']; agg[r['jamo']][1] += r['n']
    for title, group in (('자음', table['consonants']), ('모음', table['vowels'])):
        doc += [f'## {title}', '', '| 자모 | 획 | 순서·방향 | 근거 | 지금 데이터가 정답과 같은 비율 | 메모 |', '|---|---|---|---|---|---|']
        for j, e in group.items():
            st = ans[j]
            seq = ' → '.join(f"{i + 1}. {s['desc']} {s['show']}" for i, s in enumerate(st)) if 'compose' not in e else f"{' + '.join(e['compose'])} ({len(st)}획)"
            ok, n = agg.get(j, [0, 0])
            doc.append(f"| {j} | {len(st)} | {seq} | {e['basis']} | {pct(ok, n)} | {e.get('note', '')} |")
        doc.append('')
    doc += [f"대조 입력: `{summary['glyphs']}` ({summary['n']}자), 결과 `{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}/RESULTS.md`. 자리별 수치·예시는 그 파일과 뷰어 '정답표'.", '']
    (ROOT / 'docs/JAMO_ANSWER.md').write_text('\n'.join(doc))

    sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    (out / 'RUN.txt').write_text(f"command: python3 scripts/jamo_answer.py {' '.join(argv)}\ndate: {datetime.now():%Y-%m-%d %H:%M}\ncommit: {commit}\n"
                                 f"inputs (sha256):\n  {summary['glyphs']} {sha(gpath)}\n  data/jamo/answer_table.json {sha(TABLE)}\n"
                                 f"  src/gungseo_strokes/checker.py {sha(ROOT / 'src/gungseo_strokes/checker.py')}\n")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main(sys.argv[1:])
