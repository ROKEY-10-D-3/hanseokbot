"""12/15 그림 4: 그리퍼 고무 사이 폭 하나로 E2·E6·E18을 판단하는 구간 (robot.yaml gripper 값, 실측 점)."""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

OUT = Path('/home/suhyeong/rokey2026_ros2/hanseokbot/docs/2026-12-15/figures')
SURF, INK, INK2, GRID = '#fcfcfb', '#0b0b0b', '#52514e', '#e4e3df'
C1, C2, C3, C4 = '#2a78d6', '#eb6834', '#1baf7a', '#eda100'
for f in font_manager.findSystemFonts():
    if 'NanumSquare_ac' in f or 'NanumSquareR' in f:
        font_manager.fontManager.addfont(f)
plt.rcParams.update({'font.family': ['NanumSquare_ac', 'NanumSquare', 'DejaVu Sans'], 'axes.unicode_minus': False,
                     'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF, 'font.size': 11})

fig, ax = plt.subplots(figsize=(11, 3.6))
zones = [(0, 4.0, C1, '빈 채로 닫힘\n≤ 4 mm'), (4.0, 6.5, '#b9b8b3', '다른\n물체'),
         (6.5, 13.0, C3, '붓펜 쥠\n6.5 ~ 13 mm'), (13.0, 40.0, '#b9b8b3', '다른 물체'),
         (40.0, 56.0, C4, '열림\n≥ 40 mm')]
for a, b, c, t in zones:
    ax.axvspan(a, b, ymin=0.38, ymax=0.62, color=c, alpha=0.9 if c != '#b9b8b3' else 0.45, lw=0)
    ax.text((a + b) / 2, 0.5, t, ha='center', va='center', fontsize=10,
            color='white' if c in (C1, C3) else INK, fontweight='bold')
for v, t in ((2.7, '빈손 닫기\n2.7 실측'), (9.4, '기울여 잡은 붓펜\n9.4 실측'), (52.1, '열림\n52.1 실측')):
    ax.plot([v, v], [0.62, 0.74], color=INK, lw=1.2)
    ax.plot(v, 0.74, 'v', color=INK, ms=7)
    ax.text(v, 0.79, t, ha='center', va='bottom', fontsize=9.5, color=INK)
rules = [(2.0, 'E2 쓰기·꽂기 전: 붓펜 구간이 아니면 거부\n(폭을 못 읽으면 상태 기록 held/empty로)'),
         (16.5, 'E6 쓰는 중: 쥔 채 폭이 붓펜 구간을 벗어나면\n멈춤 → 위로 빼기 → 홈'),
         (34.0, 'E18 매핑 전: 붓펜이면 꽂고 시작, 열림이면 닫고 시작,\n다른 물체면 매핑 안 함')]
for x, t in rules:
    ax.text(x, 0.2, t, ha='left', va='top', fontsize=9.5, color=INK2)
ax.set_xlim(0, 56)
ax.set_ylim(-0.12, 1.05)
ax.set_yticks([])
for s in ('left', 'right', 'top'):
    ax.spines[s].set_visible(False)
ax.spines['bottom'].set_position(('axes', 0.38))
ax.spines['bottom'].set_color(GRID)
ax.tick_params(axis='x', colors=INK2)
ax.set_xticks([0, 4, 6.5, 13, 20, 30, 40, 50])
ax.set_xticklabels(['0', '4', '6.5', '13', '20', '30', '40', '50 mm'])
ax.set_title('그리퍼 고무 사이 폭 하나로 붓펜 상태 판단 — E2 · E6 · E18 공통', loc='left', fontsize=13,
             fontweight='bold', color=INK)
fig.text(0.01, 0.01, '2026-12-15 · RG2 /onrobot_joint_states → 고무 사이 폭 (robot.yaml gripper) · 실측 12/12·12/15',
         fontsize=9, color=INK2)
fig.tight_layout()
fig.savefig(OUT / '4_gripper_gap_zones.png', dpi=160)
print(OUT / '4_gripper_gap_zones.png')
