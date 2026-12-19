"""12/14 잡는 위치 변경(수직 위쪽 → 30° 기울여 깊게) 전후 갈고리 비교 그림 (2026-12-15 작성).
출력: docs/2026-12-14/img/grip_*.png
  grip_lever.png      잡는 위치와 지레팔 L (89.7 → 37.2 mm), 모멘트 M = F·L
  grip_ratio.png      잡는 위치 변경 효과 (전 = 1): 모멘트·고무 회전·회전으로 인한 붓 끝 이동·저장 탄성에너지·붓펜 휨
  grip_photos.png     같은 문장 전후 사진 + 같은 끝처리(D1 현침) 전후 사진
사진 원본은 사용자 보관(카카오톡 받은 파일, 노션 사진 및 영상 12/14) — 저장소에는 결과 그림만.
사용: python3 make_grip_hook_figs.py [사진 폴더]  (기본 이 폴더/photos_src. 사진 폴더에
  KakaoTalk_20261214_152049441.jpg · after_doldari.jpg · vtest_사_8칸_1214.jpg · jil_r90.jpg를 모아 둔다)
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyArrowPatch, Rectangle, Polygon
from PIL import Image

OUT = Path(__file__).resolve().parent
SURF, INK, INK2, GRID = '#fcfcfb', '#0b0b0b', '#52514e', '#e4e3df'
C1, C2, C3, C4 = '#2a78d6', '#eb6834', '#1baf7a', '#eda100'
for f in font_manager.findSystemFonts():
    if 'NanumSquare_ac' in f or 'NanumSquareR' in f:
        font_manager.fontManager.addfont(f)
plt.rcParams.update({
    'font.family': ['NanumSquare_ac', 'NanumSquare', 'DejaVu Sans'], 'axes.unicode_minus': False,
    'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF,
    'axes.edgecolor': GRID, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
    'font.size': 11, 'axes.titlesize': 13, 'axes.titleweight': 'bold', 'axes.titlecolor': INK,
    'axes.titlelocation': 'left', 'axes.spines.top': False, 'axes.spines.right': False,
})

L_OLD, L_NEW = 89.7, 37.2            # 손끝(고무 중심) 아래 붓펜 길이 [mm] — 12/14 사례 ④ (L_NEW는 계산값)
N_RANGE = (0.8, 1.5)                 # 깊이 2 mm에서 누르는 힘 [N] — 12/15 계단 시험 2·3차 (기울여 잡기)
MU_RANGE = (0.3, 0.6)                # 붓털–종이 마찰계수 [가정]


# ------------------------------------------------------------------ 1. 지레팔 그림
def pen(ax, x0, L, title, color, grip_note):
    paper_y = 0.0
    ax.add_patch(Rectangle((x0 - 40, paper_y - 6), 80, 6, color='#e9e6dc', lw=0))
    ax.text(x0 + 38, paper_y - 3, '종이', ha='right', va='center', fontsize=9, color=INK2)
    tip = paper_y
    body_top = tip + L + 45
    ax.add_patch(Polygon([[x0 - 2.2, tip + 2], [x0 + 2.2, tip + 2], [x0 + 0.4, tip - 0.2], [x0 - 0.4, tip - 0.2]],
                         color=INK, lw=0))                                  # 붓털
    ax.add_patch(Rectangle((x0 - 4.5, tip + 2), 9, body_top - tip - 2, color='#3a3a38', lw=0))   # 붓펜 몸통
    gy = tip + L                                                            # 고무 중심 높이
    for s in (-1, 1):
        ax.add_patch(Rectangle((x0 + s * 4.5 - (8 if s < 0 else 0), gy - 6), 8, 12, color=color, lw=0, alpha=0.9))
        ax.add_patch(Rectangle((x0 + s * 12.5 - (14 if s < 0 else 0), gy - 9), 14, 18, color='#b9b8b3', lw=0))
    ax.plot(x0, gy, 'o', color='white', ms=5, mec=INK, mew=1.2, zorder=5)
    ax.annotate('', xy=(x0 + 22, gy), xytext=(x0 + 22, tip), arrowprops=dict(arrowstyle='<->', color=INK, lw=1.2))
    ax.text(x0 + 25, (gy + tip) / 2, f'L = {L:g} mm', va='center', fontsize=12, fontweight='bold', color=INK)
    ax.add_patch(FancyArrowPatch((x0 - 2, tip + 1), (x0 - 20, tip + 1), arrowstyle='-|>', mutation_scale=14,
                                 color=C2, lw=2))
    ax.text(x0 - 21, tip + 4.5, '마찰 F', ha='right', fontsize=10, color=INK)
    ax.add_patch(FancyArrowPatch((x0 + 9, gy + 13), (x0 - 9, gy + 13), connectionstyle='arc3,rad=0.5',
                                 arrowstyle='-|>', mutation_scale=12, color=C2, lw=1.6))
    ax.text(x0 - 14, gy + 19, 'M = F · L', ha='right', fontsize=10, color=INK)
    ax.text(x0, -16, title, ha='center', fontsize=12, fontweight='bold', color=INK)
    ax.text(x0, -23, grip_note, ha='center', fontsize=9.5, color=INK2)


fig, ax = plt.subplots(figsize=(10, 6.2))
pen(ax, 0, L_OLD, '바꾸기 전: 수직으로 윗부분 잡기', C1, '12/14 15:47까지 · D2 시험이 이 상태에서 이뤄짐')
pen(ax, 120, L_NEW, '바꾼 뒤: 30° 기울여 깊게 잡기', C3, '12/14 16:47부터 · 쓸 때 붓펜은 수직 그대로')
ax.text(-45, 150, '고무 중심(○)이 돌아가는 축 → 붓 끝 마찰 F가 만드는 모멘트 M = F·L이 고무를 누르고 비튼다',
        fontsize=10, color=INK2)
ax.set_xlim(-60, 185)
ax.set_ylim(-28, 158)
ax.set_aspect('equal')
ax.axis('off')
ax.set_title('잡는 위치 = 지레팔 길이 — 손끝 아래 붓펜 89.7 mm → 37.2 mm (0.41배)', pad=4)
fig.text(0.01, 0.01, '그림은 축척 대략. L 37.2 mm는 잡는 z 105.87 − 거치대 붓 끝 68.7로 계산한 값(실측 전). '
         '기울인 자세에서도 붓펜 축은 수직이라 L은 붓펜을 따라 잰 길이', fontsize=8.5, color=INK2)
fig.tight_layout()
fig.savefig(OUT / 'grip_lever.png', dpi=160)
plt.close(fig)

# ------------------------------------------------------------------ 2. 비율 + 모멘트 범위
r = L_NEW / L_OLD
items = [('모멘트 M = F·L', r, '고무를 비트는 힘'),
         ('고무 회전각 θ = M / k', r, '같은 고무 → M에 비례'),
         ('저장 탄성에너지 M²/2k', r ** 2, '들 때 풀려 나오는 양'),
         ('회전으로 붓 끝이 옆으로 감 θ·L', r ** 2, '갈고리 크기에 직결'),
         ('붓펜 몸통 휨 F·L³/3EI', r ** 3, '외팔보')]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(12.5, 4.8), gridspec_kw={'width_ratios': [1.35, 1]})
ys = list(range(len(items)))[::-1]
a1.barh(ys, [1] * len(items), color=GRID, height=0.62)
a1.barh(ys, [v for _, v, _ in items], color=C3, height=0.62)
for y, (name, v, why) in zip(ys, items):
    a1.text(v + 0.02, y, f'{v:.2f}배  (−{(1 - v) * 100:.0f}%)', va='center', fontsize=10.5, color=INK, fontweight='bold')
    a1.text(1.0, y - 0.42, why, ha='right', va='center', fontsize=8.5, color=INK2)
a1.set_yticks(ys)
a1.set_yticklabels([n for n, _, _ in items], fontsize=10.5)
a1.set_xlim(0, 1.05)
a1.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
a1.set_xlabel('바꾸기 전 = 1 (회색 막대)')
a1.grid(axis='x', color=GRID)
a1.set_axisbelow(True)
a1.set_title('같은 마찰 F에서 잡는 위치만 바꾼 효과 (L 비율로 계산)')

F_lo, F_hi = MU_RANGE[0] * N_RANGE[0], MU_RANGE[1] * N_RANGE[1]
F_mid = 0.5
for i, (L, c, lab) in enumerate(((L_OLD, C1, '바꾸기 전\nL 89.7'), (L_NEW, C3, '바꾼 뒤\nL 37.2'))):
    lo, hi, mid = F_lo * L, F_hi * L, F_mid * L
    a2.plot([i, i], [lo, hi], color=c, lw=10, solid_capstyle='round', alpha=0.35)
    a2.plot(i, mid, 'o', color=c, ms=11, mec='white', mew=2)
    a2.text(i + 0.12, mid, f'{mid:.0f} N·mm', va='center', fontsize=11, fontweight='bold', color=INK)
    a2.text(i + 0.12, hi, f'{hi:.0f}', va='center', fontsize=9, color=INK2)
    a2.text(i + 0.12, lo, f'{lo:.0f}', va='center', fontsize=9, color=INK2)
a2.set_xticks([0, 1])
a2.set_xticklabels(['바꾸기 전\nL 89.7 mm', '바꾼 뒤\nL 37.2 mm'])
a2.set_xlim(-0.5, 1.7)
a2.set_ylabel('고무 중심에 걸리는 모멘트 M [N·mm]')
a2.grid(axis='y', color=GRID)
a2.set_axisbelow(True)
a2.set_title('모멘트 크기 (추정)')
fig.text(0.01, 0.01, f'추정: F = μ·N, N {N_RANGE[0]}~{N_RANGE[1]} N(12/15 계단 시험, 깊이 2 mm), μ {MU_RANGE[0]}~{MU_RANGE[1]}(가정) → '
         f'F {F_lo:.2f}~{F_hi:.2f} N, 점 = F 0.5 N. 쓰는 중 옆 힘은 로봇 관절 토크 추정이 움직임 마찰에 묻혀 직접 못 잼. '
         '비율(왼쪽)은 F·k와 무관하게 L만으로 정해짐', fontsize=8.3, color=INK2)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(OUT / 'grip_ratio.png', dpi=160)
plt.close(fig)

# ------------------------------------------------------------------ 3. 사진 비교
P = K = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT / 'photos_src'   # 사진 원본 폴더 (저장소 밖, 사용자 보관)
before = Image.open(K / 'KakaoTalk_20261214_152049441.jpg').convert('RGB')
after = Image.open(P / 'after_doldari.jpg').convert('RGB')
vt = Image.open(P / 'vtest_사_8칸_1214.jpg').convert('RGB')
w, h = vt.size
d1_old = vt.crop((0, h // 2 + 75, w // 4, h))                               # 5 D1 (수직 잡기)
d2_old = vt.crop((w // 4, h // 2 + 75, w // 2, h))                          # 6 D2 (수직 잡기)
base_old = vt.crop((0, 60, w // 4, h // 2))                                 # 1 기준 (수직 잡기)
jil = Image.open(P / 'jil_r90.jpg').convert('RGB').crop((170, 160, 940, 1040))   # 질웃벤 3줄, D1 현침 (기울여 잡기)

fig = plt.figure(figsize=(13, 10.4))
gs = fig.add_gridspec(2, 4, height_ratios=[1, 1.05], hspace=0.28, wspace=0.08)
ax = fig.add_subplot(gs[0, :2]); ax.imshow(before); ax.axis('off')
ax.set_title('① 바꾸기 전 (15:20) — 수직 위쪽 잡기, 끝처리 없음', fontsize=11.5)
ax.text(0.01, -0.06, '다·리·두·너·라 세로획 끝이 옆으로 휨 (갈고리)', transform=ax.transAxes, fontsize=10, color=C2)
ax = fig.add_subplot(gs[0, 2:]); ax.imshow(after); ax.axis('off')
ax.set_title('② 바꾼 뒤 (17:34) — 30° 기울여 깊게 잡기 + D2, hover 0.8', fontsize=11.5)
ax.text(0.01, -0.06, '세로획 끝이 곧게 끝남. 단, D2가 켜져 있어 잡기 효과만 따로 본 것은 아님',
        transform=ax.transAxes, fontsize=10, color=INK2)
for j, (img, t, c) in enumerate(((base_old, '③ 전: 기준', C2), (d1_old, '④ 전: D1 현침', C2),
                                 (d2_old, '⑤ 전: D2 수로', C3))):
    ax = fig.add_subplot(gs[1, j]); ax.imshow(img); ax.axis('off')
    ax.set_title(t, fontsize=11)
    ax.text(0.02, -0.05, ('갈고리' if j < 2 else '둥근 끝, 갈고리 없음') + ' (12/14 15:47 시험 1)',
            transform=ax.transAxes, fontsize=9, color=c)
ax = fig.add_subplot(gs[1, 3]); ax.imshow(jil); ax.axis('off')
ax.set_title('⑥ 뒤: D1 현침 (17:59~18:03)', fontsize=11)
ax.text(0.02, -0.05, '움직이며 드는데도 ㅣ 끝에 뚜렷한 갈고리 없음', transform=ax.transAxes, fontsize=9, color=C3)
fig.suptitle('잡는 위치 변경 전후 세로획 끝 — 같은 문장(①②), 같은 끝처리 D1(④⑥)', x=0.01, ha='left',
             fontsize=14, fontweight='bold')
fig.text(0.01, 0.01, '사진 판단(정량 아님). ③~⑤는 \'사\', ⑥은 \'질웃벤\'으로 글자가 다름. 바꾼 뒤 「끝처리 끔(기준)」 시험은 아직 없음 → D2 필요 여부는 재시험 필요',
         fontsize=9, color=INK2)
fig.savefig(OUT / 'grip_photos.png', dpi=130, bbox_inches='tight')
plt.close(fig)
print('ok')
