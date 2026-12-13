"""획 레퍼런스·glyphData 비교 웹 뷰어 만들기 (정적 파일, 브라우저에서 글자·후보를 골라 봄).

usage: python3 scripts/make_viewer.py outputs/<새 실행명> [이름=glyphData.json ...]

- data/references/*.strokes.json 전부 + 현재 채택안(data/adopted.json)의 로봇 입력 + 아래 GLYPHS 목록을 자동으로 넣는다.
- 인자로 이름=경로(glyphData 또는 .strokes.json)를 주면 후보로 더 넣는다.
- 모든 후보를 지금 검사기(src/gungseo_strokes/checker.py)로 채점해 글자별 판정·규칙을 붙인다(개발 탭).
  레퍼런스(.strokes.json)는 폭이 없어 NOMINAL_W로 채점한다(make_compare_page.py와 같은 가정).
- 결과: OUT/site/index.html + OUT/site/data/*.json, OUT/RUN.txt. 기존 폴더는 덮어쓰지 않는다.
"""
import hashlib, json, subprocess, sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.checker import check_glyph  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402
sys.path.insert(0, str(ROOT / 'scripts'))
import jamo_answer  # noqa: E402
NOMINAL_W = 60
PAGE = ROOT / 'scripts/viewer_page.html'
# (이름, 경로, 설명) — 채택안 이력. 없으면 건너뛴다.
GLYPHS = [
    ('tegaki-원본', 'data/chosun_gs/glyphData.json', '팀이 처음 받은 Tegaki 출력 650자 (기준선)'),
    ('stroke_fix_v1', 'outputs/stroke_fix_v1/glyphData_best.json', '이전 채택 (12/11, 653자)'),
    ('hangul_ext_v1', 'outputs/hangul_ext_v1/glyphData_best.json', '이전 채택 (12/11, 672자)'),
    ('stroke_order_v1', 'outputs/stroke_order_v1/glyphData_best.json', 'X3 고침 후보 (12/11)'),
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load(path):
    """글자 → [[x, y, w, x, y, w, ...] 획마다]. 레퍼런스는 w = 0."""
    d = json.loads(Path(path).read_text())
    if d.get('format') == 'tegaki-stroke-order':
        return {c: [[v for p in s for v in (round(p[0]), round(p[1]), 0)] for s in st]
                for c, st in d['glyphs'].items()}, d.get('description', '')
    return {c: [[v for p in s['p'] for v in (round(p[0]), round(p[1]), round(p[2]))] for s in g['s']]
            for c, g in d.items() if isinstance(g, dict) and 's' in g}, ''


def score(path):
    """글자 → [판정, 오류, 검토] (지금 검사기). 한글 완성형만."""
    d = json.loads(Path(path).read_text())
    if d.get('format') == 'tegaki-stroke-order':
        d = {c: {'s': [{'p': [[p[0], p[1], NOMINAL_W] for p in s]} for s in st]} for c, st in d['glyphs'].items()}
    out = {}
    for c, g in d.items():
        if len(c) == 1 and 0xAC00 <= ord(c) <= 0xD7A3 and isinstance(g, dict) and g.get('s'):
            st, e, r, _ = check_glyph(c, g, standard_strokes(c), None)
            out[c] = [st, ' | '.join(e), ' | '.join(x for x in r if not x.startswith('R10'))]
    return out


def main(argv):
    if not argv:
        sys.exit(__doc__)
    out = Path(argv[0]) if Path(argv[0]).is_absolute() else ROOT / argv[0]
    if out.exists():
        sys.exit(f'이미 있음: {out} (새 실행명을 쓰세요)')
    adopted = json.loads((ROOT / 'data/adopted.json').read_text())
    adopted_ref = Path(adopted['reference']).name

    specs = []  # (id, 이름, 종류, 경로, 설명)
    specs.append(('adopted', f"채택 로봇 입력 ({adopted['glyphs'].split('/')[1]})", 'glyph',
                  adopted['robot_glyphs'], adopted['name']))
    for p in sorted((ROOT / 'data/references').glob('*.strokes.json'), key=lambda p: (p.name != adopted_ref, p.name)):
        name = p.name.removesuffix('.strokes.json')
        label = name + (' ★채택' if p.name == adopted_ref else '')
        specs.append(('ref-' + name, label, 'ref', str(p.relative_to(ROOT)), ''))
    for name, path, desc in GLYPHS:
        if (ROOT / path).exists():
            specs.append(('g-' + name.replace('-원본', '-orig'), name, 'glyph', path, desc))
    for a in argv[1:]:
        name, path = a.split('=', 1)
        specs.append(('x-' + name, name, 'extra', path, '명령줄 추가'))

    site = out / 'site'; (site / 'data/src').mkdir(parents=True)
    chars, sources, hashes, scores = set(), [], {}, {}
    for sid, label, kind, path, desc in specs:
        full = ROOT / path if not Path(path).is_absolute() else Path(path)
        glyphs, desc2 = load(full)
        chars |= set(glyphs)
        fname = f'data/src/{sid}.json'
        (site / fname).write_text(json.dumps(glyphs, ensure_ascii=False, separators=(',', ':')))
        hashes[path] = sha(full)
        scores[sid] = sc = score(full)
        hits = Counter(x.split()[0] for v in sc.values() for x in (v[1] + ' | ' + v[2]).split(' | ') if x)
        sources.append({'id': sid, 'label': label, 'kind': kind, 'path': path, 'desc': desc or desc2[:200],
                        'count': len(glyphs), 'file': fname,
                        'adopted': sid == 'adopted' or label.endswith('★채택'),
                        'kb': round((site / fname).stat().st_size / 1024),
                        'scored': len(sc), 'counts': {k: sum(v[0] == k for v in sc.values()) for k in ('통과', '검토', '오류')},
                        'hits': dict(hits.most_common())})

    (site / 'data/scores.json').write_text(json.dumps(scores, ensure_ascii=False, separators=(',', ':')))
    canon = {c: standard_strokes(c) for c in chars if len(c) == 1 and 0xAC00 <= ord(c) <= 0xD7A3}
    checker = ROOT / 'src/gungseo_strokes/checker.py'
    # 자모 획순 정답표 + 채택안 대조 (scripts/jamo_answer.py와 같은 계산)
    table = json.loads(jamo_answer.TABLE.read_text()); ans, ent = jamo_answer.expand(table)
    han = lambda d: {c: g for c, g in d.items() if len(c) == 1 and '가' <= c <= '힣'}
    by_src = {}
    rows, per_char, _ = jamo_answer.check(han(json.loads((ROOT / adopted['glyphs']).read_text())), table)
    by_src['adopted'] = {'rows': rows, 'per_char': per_char}
    for sid, label, kind, path, _d in specs:                   # extra candidates (명령줄) are checked too
        if kind == 'extra':
            full = ROOT / path if not Path(path).is_absolute() else Path(path)
            r2, p2, _ = jamo_answer.check(han(json.loads(full.read_text())), table)
            by_src[sid] = {'rows': r2, 'per_char': p2}
    answer = {'basis': table['basis'], 'order': table['order'], 'tags': table['basis_tags'],
              'entries': [{'jamo': j, 'kind': '자음' if j in table['consonants'] else '모음', 'basis': e['basis'],
                           'note': e.get('note', ''), 'compose': e.get('compose', ''),
                           'strokes': [[s['desc'], s['show']] for s in ans[j]]} for j, e in ent.items()],
              'by_src': by_src}
    (site / 'data/answer.json').write_text(json.dumps(answer, ensure_ascii=False, separators=(',', ':')))

    font = TTFont(ROOT / 'data/chosun_gs/chosun.ttf'); gs = font.getGlyphSet(); cm = font.getBestCmap()
    outline = {}
    for c in sorted(chars):
        if len(c) == 1 and ord(c) in cm:
            pen = SVGPathPen(gs, ntos=lambda v: str(round(v))); gs[cm[ord(c)]].draw(pen)
            outline[c] = pen.getCommands()
    (site / 'data/outline.json').write_text(json.dumps(outline, ensure_ascii=False, separators=(',', ':')))

    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    index = {'generated': datetime.now().strftime('%Y-%m-%d %H:%M'), 'commit': commit,
             'adopted': {'name': adopted['name'], 'commit': adopted.get('commit'), 'scores': adopted['scores']},
             'sources': sources, 'status': {c: v for c, v in scores['adopted'].items()}, 'canon': canon,
             'checker_sha': sha(checker)[:12], 'nominal_w': NOMINAL_W}
    (site / 'data/index.json').write_text(json.dumps(index, ensure_ascii=False, separators=(',', ':')))
    (site / 'index.html').write_text(PAGE.read_text())

    (out / 'RUN.txt').write_text('\n'.join([
        f'command: python3 scripts/make_viewer.py {" ".join(argv)}', f'date: {index["generated"]}', f'commit: {commit}',
        f'page: scripts/viewer_page.html {sha(PAGE)}', 'inputs (sha256):',
        *[f'  {p} {h}' for p, h in hashes.items()], f'  src/gungseo_strokes/checker.py {sha(checker)}', f'  data/jamo/answer_table.json {sha(jamo_answer.TABLE)}', '']))
    total = sum(f.stat().st_size for f in site.rglob('*') if f.is_file())
    print(f'{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}: 후보 {len(sources)}개, 글자 {len(chars)}, {total / 1e6:.1f} MB')


if __name__ == '__main__':
    main(sys.argv[1:])
