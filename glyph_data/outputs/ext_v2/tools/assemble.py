"""ext_v2 → smooth_v15: 채택안 smooth_v14에 새 100자를 더한다 (2026-12-15). 기존 글자는 바꾸지 않는다.

새 글자 = hand.json(손 편집 18자)이 있으면 그것, 없으면 picked.json(자동 후보 중 고른 것).
마지막에 새 글자에도 ㅅ·ㅈ·ㅊ 머리 규칙(fix_manual_v13.siot_heads)을 다시 건다: pick.py가 검사를 다 통과한 후보 중
IoU가 조금 높은 '규칙 전 단계'(post 등)를 고르면 머리가 파임에 붙어 삐침이 중간에서 시작한다(셨 등, 사용자 지적).
검사기·표준·자모 정답이 못 잡는 차이라 고른 뒤에 규칙을 건다. 고친 글자는 검사기·표준 획순·자모 정답을 다시 확인한다.
usage: python3 outputs/ext_v2/tools/assemble.py outputs/smooth_v15
결과: OUT/glyphData_best.json(로봇용, 문장부호 포함), OUT/glyphData_best_hangul.json, OUT/new_chars.json(글자별 출처·ㅅ 머리), OUT/RUN.txt
"""
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

GD = Path(__file__).resolve().parents[3]
O = GD / 'outputs/ext_v2'
BASE = GD / 'outputs/smooth_v14/glyphData_best.json'
sys.path[:0] = [str(GD / 'src'), str(GD / 'scripts')]
from fix_manual_v13 import siot_heads, siot_plan, apply  # noqa: E402
from gungseo_strokes.checker import check_glyph  # noqa: E402
from gungseo_strokes.hangul import standard_strokes  # noqa: E402
import compare_standard as cs  # noqa: E402
import jamo_answer as J  # noqa: E402


def siot_fix(c, g, hw, table):
    """ㅅ 머리가 앞 획 중간에 붙어 있으면 고쳐서 (글자, 설명)을, 없으면 (g, None)을 돌려준다."""
    hits = siot_heads(g)
    if not hits:
        return g, None
    g2 = apply(c, g, siot_plan(g, hits))
    st = check_glyph(c, g2, standard_strokes(c), None)[0]
    sd = cs.compare(hw[c], [s['p'] for s in g2['s']])[0]
    jm = all(x[2] for x in J.check({c: g2}, table)[1][c])
    if not (st == '통과' and sd == 'ok' and jm):
        sys.exit(f'{c}: ㅅ 머리 규칙 뒤 검사 실패 ({st}, 표준 {sd}, 자모 {jm})')
    return g2, f'ㅅ 머리 {[(i + 1, j + 1, k) for i, j, k in hits]}'


def main():
    outd = Path(sys.argv[1])
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    chars = (O / 'chars.txt').read_text().strip()
    picked = json.loads((O / 'picked.json').read_text()); hand = json.loads((O / 'hand.json').read_text())
    log = json.loads((O / 'picked_log.json').read_text())
    base = json.loads(BASE.read_text())
    clash = [c for c in chars if c in base]
    if clash:
        sys.exit(f'이미 있는 글자: {"".join(clash)}')
    hw = json.loads((O / 'hw_772.strokes.json').read_text())['glyphs']
    table = json.loads((GD / 'data/jamo/answer_table.json').read_text())
    res = dict(base); src = {}; siot = []
    for c in chars:
        g = hand[c] if c in hand else picked[c]
        src[c] = f'손 편집 (바탕 {log[c]["from"]})' if c in hand else f'자동 {log[c]["from"]}'
        res[c], note = siot_fix(c, g, hw, table)
        if note:
            src[c] += f' + {note}'; siot.append(c)
    outd.mkdir(parents=True)
    (outd / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))
    han = {c: g for c, g in res.items() if len(c) == 1 and '가' <= c <= '힣'}
    (outd / 'glyphData_best_hangul.json').write_text(json.dumps(han, ensure_ascii=False))
    (outd / 'new_chars.json').write_text(json.dumps(src, ensure_ascii=False, indent=1))
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True, cwd=GD).stdout.strip()
    (outd / 'RUN.txt').write_text(
        f'실행: {outd.name} ({datetime.now():%Y-%m-%d %H:%M}, 커밋 {commit})\n'
        f'입력: {BASE.relative_to(GD)} sha256 {sha(BASE)}… + outputs/ext_v2 (새 100자: picked.json sha256 {sha(O / "picked.json")}…, '
        f'hand.json sha256 {sha(O / "hand.json")}…)\n'
        f'명령: python3 outputs/ext_v2/tools/assemble.py {outd}\n'
        f'설정: 새 글자 {len(chars)}자 {chars} (손 편집 {len(hand)}자 {"".join(hand)}, '
        f'ㅅ·ㅈ·ㅊ 머리 규칙 {len(siot)}자 {"".join(siot)}), 기존 {len(base)}항목은 그대로\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}… ({len(res)}항목, 한글 {len(han)})\n')
    print(f'{outd}: {len(res)}항목, 한글 {len(han)} (새 {len(chars)}자, 손 편집 {len(hand)}자, ㅅ 머리 {len(siot)}자 {"".join(siot)})')


if __name__ == '__main__':
    main()
