"""v14 손 편집 (2026-12-14): smooth_v13의 웃 받침 ㅅ을 것의 받침 ㅅ처럼 다시 놓는다.

usage: python3 scripts/fix_manual_v14.py outputs/smooth_v13/glyphData_best.json outputs/smooth_v14
조각·DROP 형식과 apply()는 fix_manual_v13.py와 같다(원래 점만 자르기·잇기·순서 변경).
결과: OUT/glyphData_best.json, OUT/glyphData_best_hangul.json, OUT/fixes.json, OUT/RUN.txt
"""
import hashlib, json, subprocess, sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fix_manual_v13 import apply  # noqa: E402

N = None
EDITS = {
    # 웃 (v13): 3획 = ㅜ 세로(끝이 ㅅ 꼭대기에 이어짐), 4획 = 삐침(꼭대기에서 ↙), 5획 = 파임인데 왼쪽 위 혹(점 0~4)에서 시작
    #  → 것의 ㅅ처럼 [ㅜ 세로] [혹 = 삐침 머리 → 삐침 ↙] [삐침 중간 이음점(5획 점 5)에서 파임 ↘]
    '웃': [[(1, 0, N, False)], [(2, 0, N, False)], [(3, 0, N, False), (4, 1, 1, False)],
           [(5, 0, 5, False), (4, 2, N, False)], [(5, 5, N, False)]],
}
DROP = {
    '웃': [(4, 0)],  # = 3획 끝(같은 점)
}


def main():
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    d = json.loads(src.read_text()); res = dict(d); fixes = {}
    for c, plan in EDITS.items():
        res[c] = apply(c, d[c], plan, DROP.get(c, ())); fixes[c] = '손 편집 (받침 ㅅ: 혹 = 삐침 머리, 파임은 삐침 중간에서)'
    outd.mkdir(parents=True)
    (outd / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))
    han = [c for c in res if len(c) == 1 and '가' <= c <= '힣']
    (outd / 'glyphData_best_hangul.json').write_text(json.dumps({c: res[c] for c in han}, ensure_ascii=False))
    (outd / 'fixes.json').write_text(json.dumps(fixes, ensure_ascii=False, indent=1))
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    (outd / 'RUN.txt').write_text(
        f'실행: {outd.name} ({datetime.now():%Y-%m-%d %H:%M}, 커밋 {commit})\n입력: {src} sha256 {sha(src)}…\n'
        f'명령: python3 scripts/fix_manual_v14.py {src} {outd}\n'
        f'설정: 손 편집 {len(EDITS)}자 {"".join(EDITS)} (원래 점만, DROP = 이음점)\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}…\n')
    print(f'{outd}: 손 편집 {"".join(EDITS)}')


if __name__ == '__main__':
    main()
