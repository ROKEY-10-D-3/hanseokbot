"""Write docs/DEMO_GLYPHS.md: auto-check status of the demo characters under the adopted candidate.

Run again whenever the adopted candidate (data/adopted.json) or the demo list (data/demo/demo_words.txt) changes:
  python3 scripts/demo_status.py            # table only
  python3 scripts/demo_status.py --plot     # + docs/demo_errors.png (needs the adopted glyphData locally)
Manual visual confirmation is recorded in data/demo/confirmed.txt (one char per line, '# ' comments allowed).
"""
import csv
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gungseo_strokes.hangul import decompose  # noqa: E402


def jieut_note(c, r):
    """R1-only errors in glyphs with ㅈ/ㅊ: check the stroke count against the 3·4 convention (EVALUATION.md §0)."""
    js = [j for j in decompose(c) if j]  # empty final '' would match any 'in' test
    n = sum(j in 'ㅈㅊ' for j in js) + 2 * sum(j == 'ㅉ' for j in js)
    errs = [e for e in r['errors'].split(' | ') if e]
    if n and errs and all(e.startswith('R1 ') for e in errs):
        over = int(r['strokes']) - int(r['ref'])
        return 'ㅈ·ㅊ 획 수 확인' if over <= n else 'ㅈ·ㅊ 외 획 수도 확인'
    return ''


def read_list(path):
    if not path.exists():
        return []
    return [ln.split('#')[0].strip() for ln in path.read_text().splitlines() if ln.split('#')[0].strip()]


def status_rows(csv_path):
    rows = {}
    for g in csv.DictReader(csv_path.open()):
        rv = [x for x in g['reviews'].split(' | ') if x and not x.startswith('R10')]  # same as score_all.py
        st = '오류' if g['errors'] else ('검토' if rv else '통과')
        rows[g['char']] = {'status': st, 'errors': g['errors'], 'reviews': ' | '.join(rv),
                           'strokes': g['strokes'], 'ref': g['ref']}
    return rows


def main():
    adopted = json.loads((ROOT / 'data/adopted.json').read_text())
    words = read_list(ROOT / 'data/demo/demo_words.txt')
    confirmed = set(read_list(ROOT / 'data/demo/confirmed.txt'))
    rows = status_rows(ROOT / adopted['scores'])
    chars = sorted(set(''.join(words)))
    used_in = {c: [w for w in words if c in w] for c in chars}
    missing = [c for c in chars if c not in rows]
    by = {k: [c for c in chars if c in rows and rows[c]['status'] == k] for k in ('오류', '검토', '통과')}
    ok = [c for c in chars if c in confirmed and c in rows and rows[c]['status'] != '오류']

    L = [
        '# 시연 글자 상태',
        '',
        f"자동 생성 문서 — 고치지 말고 `python3 scripts/demo_status.py`로 다시 만든다. 갱신: {date.today()}",
        f"채택안: `{adopted['name']}` (레퍼런스 `{adopted['reference']}`, 커밋 {adopted.get('commit', '?')}). "
        "시연 목록: `data/demo/demo_words.txt` (Notion \"UI 초기 디자인\"), 육안 확인: `data/demo/confirmed.txt`.",
        '',
        '정식 사용 조건: 자동 검사 오류 0 + 육안 확인 (docs/EVALUATION.md §5). 자동 통과도 육안 확인 전에는 미확정.',
        '',
        '| 구분 | 글자 수 | 글자 |',
        '|---|---|---|',
        f"| 전체 | {len(chars)} | {''.join(chars)} |",
        f"| **채택 {len(rows)}자 세트에 없음 (생성 필요)** | {len(missing)} | {''.join(missing)} |",
        f"| **자동 검사 오류 (수정 필요)** | {len(by['오류'])} | {''.join(by['오류'])} |",
        f"| 검토 | {len(by['검토'])} | {''.join(by['검토'])} |",
        f"| 자동 통과 | {len(by['통과'])} | {''.join(by['통과'])} |",
        f"| 육안 확인 완료 (정식) | {len(ok)} | {''.join(ok)} |",
        '',
        '## 수정이 필요한 글자',
        '',
        '| 글자 | 쓰이는 단어 | 획 수(결과/기준) | 오류 | 검토 | 참고 |',
        '|---|---|---|---|---|---|',
    ]
    for c in by['오류'] + by['검토']:
        r = rows[c]
        cell = lambda t: t.replace(' | ', '<br>') or '-'
        L.append(f"| {c} | {', '.join(used_in[c])} | {r['strokes']}/{r['ref']} | {cell(r['errors'])} | {cell(r['reviews'])} | {jieut_note(c, r)} |")
    for c in missing:
        L.append(f"| {c} | {', '.join(used_in[c])} | - | 채택 {len(rows)}자 세트에 없음 | - | Tegaki로 추가 생성 |")
    jn = [c for c in by['오류'] if jieut_note(c, rows[c]) == 'ㅈ·ㅊ 획 수 확인']
    L += ['', f"- 획 수 초과(R1)만 걸린 ㅈ·ㅊ 글자 {len(jn)}자{'(' + ''.join(jn) + ')' if jn else ''}: 기준은 ㅈ 3획·ㅊ 4획(2026-12-11 결정, "
          "docs/EVALUATION.md §0). 그림으로 획 수를 확인한다.",
          '- 규칙 코드 뜻은 docs/EVALUATION.md §1. 그림: `docs/demo_errors.png` (`--plot`으로 생성).', '']
    out = ROOT / 'docs/DEMO_GLYPHS.md'
    out.write_text('\n'.join(L))
    print('wrote', out, '| 오류', len(by['오류']), '검토', len(by['검토']), '통과', len(by['통과']), '없음', len(missing))

    if '--plot' in sys.argv:
        g = ROOT / adopted['glyphs']
        if not g.exists():
            sys.exit(f'{g} 없음: 채택안 glyphData를 먼저 생성 (README "실행" 참고)')
        todo = ''.join(by['오류'] + by['검토'])
        png = ROOT / 'docs/demo_errors.png'
        if not todo:            # 고칠 글자가 없으면 그릴 것도 없음 — 이전 채택안의 그림은 지움
            png.unlink(missing_ok=True)
            print('수정·검토할 시연 글자 없음:', png.name, '지움')
            return
        subprocess.run([sys.executable, str(ROOT / 'scripts/plot_glyphs.py'), str(ROOT / 'docs/demo_errors.png'),
                        todo, f"{adopted['name']}={g}"], check=True)


if __name__ == '__main__':
    main()
