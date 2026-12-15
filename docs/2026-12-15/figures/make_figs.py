"""12/15 시험 결과 그림 (E5 과도한 누름, 꽂기 실패 패턴). 출력: hanseokbot/docs/2026-12-15/figures/*.png"""
import csv
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

REPO = Path('/home/suhyeong/rokey2026_ros2/hanseokbot')
LOGS = REPO / 'ros2_ws/logs'
OUT = REPO / 'docs/2026-12-15/figures'
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO / 'ros2_ws/tools'))
import force_log as FL  # noqa: E402

# ---- style: reference palette (light), recessive axes
SURF, INK, INK2, GRID = '#fcfcfb', '#0b0b0b', '#52514e', '#e4e3df'
C1, C2, C3, C4 = '#2a78d6', '#eb6834', '#1baf7a', '#eda100'
for f in font_manager.findSystemFonts():
    if 'NanumSquare_ac' in f or 'NanumSquareR' in f:
        font_manager.fontManager.addfont(f)
plt.rcParams.update({
    'font.family': ['NanumSquare_ac', 'NanumSquare', 'DejaVu Sans'], 'axes.unicode_minus': False,
    'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF,
    'axes.edgecolor': GRID, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
    'axes.grid': True, 'grid.color': GRID, 'grid.linewidth': 0.8, 'axes.spines.top': False,
    'axes.spines.right': False, 'font.size': 11, 'axes.titlesize': 13, 'axes.titleweight': 'bold',
    'axes.titlecolor': INK, 'axes.titlelocation': 'left', 'lines.linewidth': 2, 'legend.frameon': False,
})


def note(fig, text):
    fig.text(0.01, 0.005, text, color=INK2, fontsize=9, ha='left', va='bottom')


# =========================== 그림 1: E5 힘-깊이 ===========================
def steps(path):
    rows = FL.read_steps(path)
    pr = [r for r in rows if r['way'] == 'press']
    return [r['depth_cmd'] for r in pr], [r['dfz'] for r in pr]


def sustained(rs, w=0.1):
    best, j = -9.0, 0
    for i in range(len(rs)):
        while rs[i]['t_s'] - rs[j]['t_s'] > w:
            j += 1
        if rs[i]['t_s'] - rs[0]['t_s'] >= w:
            best = max(best, min(r['dfz'] for r in rs[j:i + 1]))
    return best


def writing_peaks():
    runs = [('write_tilt_20261215_114536_force.csv', set(), None),
            ('write_tilt_20261215_115416_force.csv', {4, 5, 6}, '3.5'),
            ('write_tilt_20261215_120415_force.csv', set(range(4, 13)), '4.3')]
    out = {'보통 글씨': [], '0점 아래 약 3.5 mm': [], '0점 아래 4.0~4.3 mm': []}
    for f, deep, tag in runs:
        by = {}
        for r in FL.read_csv(LOGS / f):
            by.setdefault(r['stroke'], []).append(r)
        for k, rs in by.items():
            key = '보통 글씨' if k not in deep else ('0점 아래 약 3.5 mm' if tag == '3.5' else '0점 아래 4.0~4.3 mm')
            out[key].append(sustained(rs))
    return out


fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={'width_ratios': [1.25, 1]})
for path, c, mk, name in ((LOGS / 'force_steps_20261215_113747.csv', C1, 'o', '2차 (u=160)'),
                          (LOGS / 'force_steps_20261215_114346.csv', C2, 's', '3차 (u=145)')):
    x, y = steps(path)
    a1.plot(x, y, color=c, marker=mk, markersize=7, markeredgecolor=SURF, markeredgewidth=1.5, label=name)
a1.axvline(2.2, color=INK2, lw=1, ls='--')
a1.text(2.22, a1.get_ylim()[1] * 0.92 if a1.get_ylim()[1] > 0 else 4, '깊이 한계 2.2 mm', color=INK2, fontsize=9)
a1.axhline(0, color=INK2, lw=0.8)
a1.set_xlabel('깊이 (계산 0점 아래, mm)')
a1.set_ylabel('누른 힘 ΔFz (N)')
a1.set_title('① 멈춰서 누를 때: 깊이별 힘 (계단 시험)')
a1.set_xlim(-0.2, 4.0)
a1.legend(loc='upper left')

wp = writing_peaks()
cols = [C3, C2, C1]
for i, ((name, vals), c, mk) in enumerate(zip(wp.items(), cols, ('o', 's', 'D'))):
    jit = [i + ((k % 7) - 3) * 0.045 for k in range(len(vals))]
    a2.scatter(jit, vals, s=46, color=c, marker=mk, edgecolor=SURF, linewidth=1.2, zorder=3)
    a2.text(i, 3.55, f'{len(vals)}획\n{min(vals):+.2f} ~ {max(vals):+.2f} N', ha='center', va='top', color=INK2,
            fontsize=9.5)
a2.axhline(1.2, color=INK, lw=1.2, ls='--')
a2.text(-0.55, 1.27, '멈춤 문턱 +1.2 N', color=INK, fontsize=10, ha='left', va='bottom')
a2.set_xticks(range(3), [k.replace(' 아래 ', '\n아래 ') for k in wp])
a2.set_xlim(-0.6, 2.6)
a2.set_ylim(-1.2, 3.7)
a2.set_ylabel('쓰는 중 ΔFz (0.1초 이상 이어진 최대, N)')
a2.set_title('② 쓰면서 누를 때: 획별 힘')
fig.suptitle('E5 과도한 누름 — 멈춰서는 3.5 mm에 +4.5 N, 쓰면서는 같은 깊이가 +0.9 N (붓이 휘어 힘이 약 1/4)',
             x=0.01, ha='left', fontsize=14, fontweight='bold', color=INK)
note(fig, '2026-12-15 실기 · get_tool_force(관절 토크 추정) Fz · ① 점마다 공중에서 내려오며 기준 (hover 없음) · '
          '② 획마다 진입점 공중 기준, 0.1초 이상 이어진 최대값, hover 0.6 mm · 기울여 잡기 30°')
fig.tight_layout(rect=(0, 0.03, 1, 0.93))
fig.savefig(OUT / '1_e5_force_vs_depth.png', dpi=160)
plt.close(fig)

# =========================== 그림 2·3: 꽂기 시험 ===========================
trials = list(csv.DictReader(open(LOGS / 'place_trials.csv', encoding='utf-8')))
for t in trials:
    for c in ('offset_x', 'offset_y', 'stop_dz', 'travel_mm'):
        t[c] = float(t[c])


def level(t):
    if t['travel_mm'] > 15:
        return 'seated'
    return 'partial' if t['stop_dz'] < 16 else 'top'


LV = {'top': ('입구 위 3.5 mm에 얹힘 (0.5 mm만 내려감)', C2, 'X'),
      'partial': ('4.4 mm 들어가다 막힘 (가장자리)', C4, 's'),
      'seated': ('끝까지 들어감 (18.4 mm)', C3, 'o')}


def side_force(t):
    lines = [l for l in (LOGS / t['log']).read_text().splitlines() if not l.startswith('#')]
    rows = list(csv.DictReader(lines))
    r0 = rows[0]
    end = [r for r in rows if float(r['t_s']) >= float(rows[-1]['t_s']) - 0.2]
    return (sum(float(r['fx']) for r in end) / len(end) - float(r0['fx']),
            sum(float(r['fy']) for r in end) / len(end) - float(r0['fy']))


flip = [t for t in trials if t['flip'] == 'True']
fig, ax = plt.subplots(figsize=(8.6, 9.0))
groups = {}
for t in flip:
    groups.setdefault((t['offset_x'], t['offset_y']), []).append(t)
for (ox, oy), ts in groups.items():
    cnt = {}
    for t in ts:
        cnt[level(t)] = cnt.get(level(t), 0) + 1
    for j, (lv, n) in enumerate(sorted(cnt.items())):
        name, c, mk = LV[lv]
        dx = (j - (len(cnt) - 1) / 2) * 0.22
        ax.scatter(ox + dx, oy, s=170, color=c, marker=mk, edgecolor=SURF, linewidth=2, zorder=4)
        if n > 1:
            ax.text(ox + dx, oy - 0.33, f'×{n}', ha='center', va='top', color=INK2, fontsize=10)
    fx = sum(side_force(t)[0] for t in ts if level(t) != 'seated')
    fy = sum(side_force(t)[1] for t in ts if level(t) != 'seated')
    k = len([t for t in ts if level(t) != 'seated'])
    if k:
        fx, fy = fx / k, fy / k
        m = math.hypot(fx, fy)
        if m > 0.05:
            s = 0.9 / max(m, 0.3)
            ax.annotate('', xy=(ox + fx * s, oy + fy * s), xytext=(ox, oy),
                        arrowprops=dict(arrowstyle='-|>', color=INK2, lw=1.3), zorder=3)
for lv, (name, c, mk) in LV.items():
    ax.scatter([], [], s=110, color=c, marker=mk, edgecolor=SURF, linewidth=2, label=name)
ax.plot([], [], color=INK2, lw=1.3, label='화살표 = 멈출 때 옆 힘 방향 (평균)')
from matplotlib.patches import Circle
ax.add_patch(Circle((-1.0, 3.5), 1.0, fill=False, ls='--', color=C3, lw=1.4, zorder=2))
ax.annotate('들어간 곳: (−1.5, 4)·(−0.5, 3)·(−0.5, 4) 5번 중 1번\n→ 구멍 중심 약 (−1, 3.5), 들어가는 범위 약 ±1 mm',
            (-1.9, 3.9), xytext=(-3.9, 5.3), color=INK, fontsize=9.5, arrowprops=dict(arrowstyle='-', color=INK2, lw=0.8))
ax.annotate('가장자리 단계: 옆 힘이 구멍 쪽\n(1.5 mm 넘게 떨어지면 4~24° 안)', (-0.5, 1.5), xytext=(0.6, 1.6), color=INK,
            fontsize=9.5, arrowprops=dict(arrowstyle='-', color=INK2, lw=0.8))
ax.annotate('얹힘 단계: 어디서든 옆 힘 −x\n→ 방향 정보 없음 (구멍에서 3 mm 넘게)', (2.0, 4.0), xytext=(0.3, 5.6), color=INK,
            fontsize=9.5, arrowprops=dict(arrowstyle='-', color=INK2, lw=0.8))
ax.axhline(0, color=GRID, lw=1.2, zorder=1)
ax.axvline(0, color=GRID, lw=1.2, zorder=1)
ax.set_xlim(-4, 3)
ax.set_ylim(-1.2, 7.2)
ax.set_aspect('equal')
ax.set_xlabel('비킨 거리 x (mm, BASE, + = 종이 오른쪽)')
ax.set_ylabel('비킨 거리 y (mm, BASE, + = 종이 위쪽)')
ax.set_title('돌려 꽂기(180°) 시험 위치와 결과 — 위에서 본 거치대, (0,0) = 가르친 꽂는 위치')
ax.legend(loc='lower left', fontsize=9.5)
note(fig, f'2026-12-15 실기 · place --trial --flip · 돌려 꽂기 {len(flip)}회 (10 N {sum(t["force_n"] == "10.000" for t in flip)}회, 5 N 2회: (0,0)·(−0.5,1.5)) · 그냥 꽂기는 (0,0)에서 바로 들어감')
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(OUT / '2_place_flip_offset_map.png', dpi=160)
plt.close(fig)

# 그림 3: 높이 흐름
reps = [('place_20261215_123857.csv', '그냥 꽂기 (0,0) — 들어감', C1, '-'),
        ('place_20261215_124842.csv', '돌려 꽂기 (−0.5,+4) — 들어감', C3, '-'),
        ('place_20261215_124553.csv', '돌려 꽂기 (0,+1) — 4.4 mm에서 막힘', C4, '--'),
        ('place_20261215_123502.csv', '돌려 꽂기 (0,0) — 입구 위에 얹힘', C2, '--')]
fig, ax = plt.subplots(figsize=(11, 5.2))
for f, name, c, ls in reps:
    lines = [l for l in (LOGS / f).read_text().splitlines() if not l.startswith('#')]
    rows = list(csv.DictReader(lines))
    t = [float(r['t_s']) for r in rows]
    z = [float(r['dz']) for r in rows]
    ax.plot(t, z, color=c, ls=ls, label=name)
    if '들어감' not in name:
        ax.annotate(name.split(' — ')[1], (t[-1], z[-1]), xytext=(6, 0), textcoords='offset points', color=INK2,
                    fontsize=9.5, va='center')
for yv, txt in ((15, '뚜껑 입구 (잡는 높이 +15)'), (0, '잡는 높이 (다 꽂힘)')):
    ax.axhline(yv, color=INK2, lw=0.9, ls=':')
    ax.text(10.6, yv + 0.3, txt, color=INK2, fontsize=9, ha='right', va='bottom')
ax.axhspan(-4, 2, color=C3, alpha=0.06, lw=0)
ax.text(0.15, -3.6, '성공 판정 창 (−4 ~ +2 mm, 힘이 오르면 바닥)', color=INK2, fontsize=9)
ax.set_xlim(0, 10.8)
ax.set_ylim(-4.5, 20)
ax.set_xlabel('힘 제어로 누르기 시작한 뒤 시간 (s)')
ax.set_ylabel('손끝 높이 − 잡는 높이 (mm)')
ax.set_title('꽂기 중 높이 흐름 — 실패는 세 단계로 갈림: 얹힘(+18.5) · 가장자리(+13.6) · 다 꽂힘(약 0)')
ax.legend(loc='center right', bbox_to_anchor=(1.0, 0.55), fontsize=9.5)
note(fig, '2026-12-15 실기 · 미는 힘 10 N, 바닥 판정 +6 N · 실패하면 1~2초 안에 멈춤, 성공은 약 7~8초 동안 뚜껑 안으로')
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(OUT / '3_place_depth_profiles.png', dpi=160)
plt.close(fig)
print('\n'.join(str(p) for p in sorted(OUT.glob('*.png'))))
