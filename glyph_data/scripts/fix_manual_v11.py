"""v11 글자별 손 편집 (2026-12-14, 후보): 규칙으로 못 고친 글자의 획을 원래 점으로 자르고·뒤집고·잇고·순서를 바꾼다.

usage: python3 scripts/fix_manual_v11.py IN_glyphData.json outputs/<새 실행명>
입력: outputs/jieut_touch_v11/glyphData_best.json (smooth_v11 → order_std_v11 → jieut_touch_v11), 결과 이름 smooth_v12. 이미 고친 데이터에 다시 쓰지 않는다.

EDITS: 글자 -> 새 획 목록, 새 획 = 조각 목록, 조각 = (원래 획 번호 1부터, 시작 점, 끝 점(포함, None = 끝까지), 뒤집기).
DROP: 버리는 점 (획 번호, 점 번호) — 다른 획과 겹치는 이음점·중복 조각만. 그 밖의 원래 점은 모두 한 번 이상 써야 한다.
결과: OUT/glyphData_best.json, OUT/glyphData_best_hangul.json, OUT/RUN.txt
"""
import hashlib, json, subprocess, sys
from datetime import datetime
from pathlib import Path

N = None
R = lambda *ks: [[(k, 0, N, False)] for k in ks]
EDITS = {
    # ㅇ 한 획으로 (ㅇ이 두 획에 나뉘거나 다른 획과 이어짐 / 같은 곳을 두 번 그음)
    # 엔: 2획 = ㅔ 곁획(오른→왼) + ㅇ 왼쪽, 1획 = ㅇ 오른쪽 → [ㅇ 한 바퀴] [곁획 왼→오른]
    '엔': [[(2, 8, N, False), (1, 0, 4, True)], [(2, 0, 8, True)]] + R(3, 4, 5),
    # 웠: ㅇ이 1획(위 대부분)·3획(아래)로 나뉨, 6획 = ㅜ 세로 + 첫 ㅅ → [ㅇ][ㅡ][ㅜ 세로][ㅓ 곁획][ㅓ 기둥][ㅅ][ㅅ 파임][ㅅ][ㅅ 파임]
    '웠': [[(1, 0, N, False), (3, 1, N, False)], [(2, 0, N, False)], [(6, 0, 9, False)]] + R(4, 5)
          + [[(6, 10, N, False)]] + R(7, 8, 9),
    # 헬·홉: ㅇ을 한 바퀴 돈 뒤 위쪽을 다시 그음 → 다시 긋는 끝 점을 뺌
    '헬': [[(1, 0, N, False)], [(2, 0, N, False)], [(3, 0, 33, False)]] + R(4, 5, 6, 7, 8, 9),
    '홉': [[(1, 0, N, False)], [(2, 0, N, False)], [(3, 0, 33, False)]] + R(4, 5, 6, 7, 8, 9),
    # 혈: 5획 = ㅇ 위쪽 + ㅕ 아래 곁획, 3획 = ㅇ 아래쪽 → [ㅇ 꼭대기에서 왼쪽으로 한 바퀴] [ㅕ 위 곁획] [ㅕ 아래 곁획]
    '혈': [[(1, 0, N, False)], [(2, 0, N, False)], [(5, 0, 8, True), (3, 1, N, False), (5, 8, 16, True)],
           [(4, 0, N, False)], [(5, 17, N, False)]] + R(6, 7, 8, 9),
    # 텔: 2획 = ㅌ 가운데 가로 + ㅔ 곁획, 4획 = ㄴ 아래를 다시 긋는 조각 → [ㅌ 위][ㅌ 가운데][ㅌ ㄴ][ㅔ 곁획] …
    '텔': [[(1, 0, N, False)], [(2, 0, 7, False)], [(3, 0, N, False)], [(2, 8, N, False)]] + R(5, 6, 7, 8, 9),
    # 쇄: 머리가 파임에 붙음 → [머리 + 삐침 ↙] [이음점에서 파임 ↘]
    '쇄': [[(2, 0, 8, False), (1, 0, N, False)], [(2, 8, N, False)]] + R(3, 4, 5, 6, 7),
    # 솔: 머리가 파임에 붙고 삐침을 왼쪽 아래→위로(↗) 그음 → [머리 + 삐침 ↙(뒤집음)] [이음점에서 파임 ↘]
    '솔': [[(1, 0, 8, False), (2, 0, 9, True)], [(1, 8, N, False)]] + R(3, 4, 5, 6, 7),
    # 꾸: 2획 = 둘째 ㄱ + ㅜ 세로, 3획 = ㅡ 오른끝 조각 → [ㄱ][ㄱ][ㅡ][ㅜ 세로]
    '꾸': [[(1, 0, N, False)], [(2, 0, 18, False)], [(4, 0, N, False), (3, 1, N, False)], [(2, 18, N, False)]],
    # 늄: 4획 = ㅠ 오른 다리 + ㅁ 오른 세로(6획과 겹침), 5획 = ㅁ 왼 세로 + 아래 가로, 7획 = 왼 세로 끝 조각
    #  → [ㄴ][ㅡ][ㅠ 왼][ㅠ 오른][ㅁ 왼 세로][ㅁ ㄱ][ㅁ 아래 가로]
    '늄': [[(1, 0, N, False)], [(2, 0, N, False)], [(3, 0, N, False)], [(4, 0, 8, False)],
           [(5, 0, 6, False), (7, 0, N, False)], [(6, 0, N, False), (4, 13, N, False)], [(5, 7, N, False)]],
    # 분: ㅂ 오른 세로를 먼저 그음 → 왼 세로 먼저
    '분': R(2, 1, 3, 4, 5, 6, 7),
    # 벤: 3획 = 1획 위를 다시 긋는 조각, 4획 = ㅂ 가운데 가로(오른→왼) + 왼 세로 아래 + 아래 가로, 7획 시작 = 6획 점에서 건너뜀
    #  → [ㅂ 왼 세로][ㅂ 오른 세로][가운데 가로 왼→오른][아래 가로][ㅔ 곁획][ㅔ 기둥][ㅔ 기둥][ㄴ]
    '벤': [[(1, 0, N, False), (4, 2, 5, False)], [(2, 0, N, False)], [(4, 0, 1, True)], [(4, 5, N, False)]]
          + R(5, 6) + [[(7, 1, N, False)]] + R(8),
    # ㅉ: 두 ㅈ의 가로를 한 획으로 그음 → 가운데에서 나눠 [가로][삐침][파임] [가로][삐침][파임]
    '째': [[(3, 0, 10, False)], [(1, 0, N, False)], [(4, 0, N, False)], [(3, 11, N, False)], [(2, 0, N, False)],
           [(5, 0, N, False)]] + R(6, 7, 8),
    # 쪽: 첫 ㅈ도 파임이 가로에서 시작(준과 같은 문제) → 가로~이음점 조각을 삐침 앞으로
    '쪽': [[(2, 0, 6, False)], [(3, 0, 5, False), (1, 1, N, False)], [(3, 5, N, False)], [(2, 7, N, False)]] + R(4, 5, 6, 7),
}
DROP = {
    '쪽': [(1, 0)],                                   # = 3획 이음점
    '엔': [(1, 5)],                                   # = 2획 끝(같은 점)
    '웠': [(3, 0)],                                   # = 1획 끝
    '헬': [(3, i) for i in range(34, 42)],            # ㅇ 위쪽을 다시 긋는 조각
    '홉': [(3, i) for i in range(34, 38)],
    '혈': [(3, 0)],                                   # = 5획 시작
    '텔': [(4, i) for i in range(5)],                 # ㄴ 아래를 다시 긋는 조각(3획이 덮음)
    '솔': [(2, 10), (2, 11)],                         # 파임 시작과 겹치는 점
    '꾸': [(3, 0)],                                   # = 4획 끝
    '늄': [(4, i) for i in range(9, 13)],             # ㅁ 오른 세로 위쪽(6획이 덮음)
    '벤': [(3, i) for i in range(4)] + [(7, 0)],      # 1획 위를 다시 긋는 조각, 먹 밖으로 건너뛰는 점(6획 위)
}


def apply(c, g, plan):
    S = [q['p'] for q in g['s']]
    used = [[0] * len(p) for p in S]
    out = []
    for pieces in plan:
        pts = []
        for k, a, b, rev in pieces:
            b = len(S[k - 1]) - 1 if b is None else b
            for i in range(a, b + 1):
                used[k - 1][i] += 1
            seg = S[k - 1][a:b + 1]
            pts += list(reversed(seg)) if rev else list(seg)
        out.append({'p': [list(q) for q in pts]})
    miss = [(k + 1, i) for k, u in enumerate(used) for i, n in enumerate(u) if n == 0 and (k + 1, i) not in DROP.get(c, [])]
    if miss:
        raise SystemExit(f'{c}: 안 쓴 점 {miss}')
    bad = [(k, i) for k, i in DROP.get(c, []) if used[k - 1][i]]
    if bad:
        raise SystemExit(f'{c}: DROP인데 쓴 점 {bad}')
    return {**g, 's': out}


def main():
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    if outd.exists():
        sys.exit(f'{outd} 이미 있음 — 새 실행명을 쓰세요')
    d = json.loads(src.read_text()); res = dict(d)
    for c, plan in EDITS.items():
        res[c] = apply(c, d[c], plan)
    outd.mkdir(parents=True)
    (outd / 'glyphData_best.json').write_text(json.dumps(res, ensure_ascii=False))
    han = [c for c in res if len(c) == 1 and '가' <= c <= '힣']
    (outd / 'glyphData_best_hangul.json').write_text(json.dumps({c: res[c] for c in han}, ensure_ascii=False))
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    commit = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], capture_output=True, text=True).stdout.strip()
    (outd / 'RUN.txt').write_text(
        f'실행: {outd.name} ({datetime.now():%Y-%m-%d %H:%M}, 커밋 {commit})\n입력: {src} sha256 {sha(src)}…\n'
        f'명령: python3 scripts/fix_manual_v11.py {src} {outd}\n'
        f'설정: 손 편집 EDITS {"".join(EDITS)} (원래 점만, DROP = 이음점·중복 조각)\n'
        f'출력: glyphData_best.json sha256 {sha(outd / "glyphData_best.json")}…\n')
    print(f'{outd}: 고친 글자 {"".join(EDITS)}')


if __name__ == '__main__':
    main()
