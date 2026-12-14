/*
 * paper.js — A5 종이 미리보기 (로봇이 실제로 쓸 위치·칸·줄을 mm 단위 그대로 그림)
 *
 *  HS.paper.layout()                 종이·여백·칸 크기와 칸 수 {paper, margin, cell, line, cols, rows, max}
 *  HS.paper.cells(text)              글자마다 놓일 칸 [{ch, row, col, x, y}] (넘치는 글자는 over: true)
 *  HS.paper.countCells(text)         띄어쓰기 포함 칸 수 (= 로봇이 차지하는 칸)
 *  HS.paper.render(el, text, opts)   .paper 요소 안에 SVG(viewBox = 종이 mm)를 그림
 *      opts.guides  'light'(관람객: 여백·칸 안내선만 연하게) | 'full'(관리자: 칸 번호·치수까지) | 'none'
 *      opts.fade    true면 글자를 흐린 밑글씨로 (작성 중 화면이 완료한 글자에 .inked를 붙임)
 *      opts.bad     빨간색으로 보일 글자 목록
 *
 * 배치 규칙은 로봇 쪽 ros2_ws/tools/write_text.py layout()·grid()와 같다.
 *   - 쓰기 영역 = 종이 − 여백(상하좌우 같음). 왼쪽 위 칸부터 오른쪽으로 채우고, 줄 끝에서 다음 줄 첫 칸으로.
 *   - 칸 수 = floor(영역 가로 / 칸), 줄 수 = floor((영역 세로 − 1.02 × 칸) / 줄 간격) + 1
 *   - 띄어쓰기도 한 칸을 비워 둔다.
 *   - 글자 위쪽(em −880)이 칸 위에 오므로 SVG 글자 기준선 = 칸 위 + 0.88 × 칸.
 * 화면 글꼴(ChosunGs)과 로봇 획 데이터는 같은 글꼴에서 나왔지만 획 굵기가 달라 위치는 근사치다.
 *
 * 값은 config.js PAPER에서 읽고, static/layout.json(ros2_ws/tools/export_layout.py가 robot.yaml로 만듦)이
 * 있으면 그 값을 우선 쓴다 → 나중에 로봇 설정 하나로 통일할 때 HMI 코드는 그대로 둔다.
 */
window.HS = window.HS || {};

HS.paper = (function () {
  const NS = 'http://www.w3.org/2000/svg';
  let fromFile = null;          // layout.json 내용 (있을 때만)

  function layout() {
    const P = HS.CONFIG.PAPER;
    const f = fromFile || {};
    const [pw, ph] = f.paper_mm || P.SIZE_MM;
    const margin = f.margin_mm ?? P.MARGIN_MM;
    const cell = f.cell_mm ?? P.CELL_MM;
    const line = f.line_mm ?? cell * P.LINE_RATIO;
    const cols = Math.max(0, Math.floor((pw - 2 * margin) / cell + 1e-9));
    const rows = Math.max(0, Math.floor((ph - 2 * margin - P.INK_BOTTOM * cell) / line + 1 + 1e-9));
    return { pw, ph, margin, cell, line, cols, rows, max: cols * rows };
  }

  const countCells = (text) => [...String(text || '')].length;

  function cells(text) {
    const L = layout();
    return [...String(text || '')].map((ch, i) => {
      const row = Math.floor(i / L.cols) + 1, col = (i % L.cols) + 1;
      return { ch, row, col, x: L.margin + (col - 1) * L.cell, y: L.margin + (row - 1) * L.line, over: row > L.rows };
    });
  }

  const el = (tag, attrs = {}, text) => {
    const e = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v));
    if (text != null) e.textContent = text;
    return e;
  };

  function render(box, text, opts = {}) {
    const { guides = 'light', fade = false, bad = [] } = opts;
    const L = layout();
    const t = String(text || '');
    box.textContent = '';
    box.classList.toggle('empty', !t.trim());
    box.classList.toggle('over', countCells(t) > L.max);
    const svg = el('svg', { viewBox: `0 0 ${L.pw} ${L.ph}`, class: `paper-svg g-${guides}${fade ? ' fade' : ''}` });

    if (guides !== 'none') {
      const g = el('g', { class: 'guides' });
      // 쓰기 영역 (여백 안쪽)
      g.appendChild(el('rect', { class: 'area', x: L.margin, y: L.margin, width: L.pw - 2 * L.margin, height: L.ph - 2 * L.margin }));
      // 칸 (줄마다)
      for (let r = 0; r < L.rows; r++) {
        for (let c = 0; c < L.cols; c++) {
          const x = L.margin + c * L.cell, y = L.margin + r * L.line;
          g.appendChild(el('rect', { class: 'cell', x, y, width: L.cell, height: L.cell }));
          if (guides === 'full') g.appendChild(el('text', { class: 'num', x: x + 1, y: y + 3.2 }, r * L.cols + c + 1));
        }
      }
      if (guides === 'full') {
        const used = L.cols * L.cell, spare = L.pw - 2 * L.margin - used;
        if (spare > 0.5) {
          g.appendChild(el('rect', { class: 'spare', x: L.margin + used, y: L.margin, width: spare, height: L.ph - 2 * L.margin }));
          g.appendChild(el('text', { class: 'dim', x: L.margin + used + spare / 2, y: L.ph / 2, 'text-anchor': 'middle' }, `빈 ${Math.round(spare)}`));
        }
        g.appendChild(el('text', { class: 'dim', x: L.pw / 2, y: L.margin - 6, 'text-anchor': 'middle' },
          `A5 ${L.pw}×${L.ph} mm · 여백 ${L.margin} mm · 칸 ${L.cell} mm · 줄 간격 ${+L.line.toFixed(2)} mm`));
        g.appendChild(el('text', { class: 'dim', x: L.pw / 2, y: L.ph - L.margin + 9, 'text-anchor': 'middle' },
          `${L.cols}칸 × ${L.rows}줄 = 최대 ${L.max}칸 (띄어쓰기 포함)`));
      }
      svg.appendChild(g);
    }

    const ink = el('g', { class: 'ink' });
    cells(t).forEach((p) => {
      if (p.over || p.ch === ' ') return;
      ink.appendChild(el('text', {
        class: 'ch' + (bad.includes(p.ch) ? ' bad' : ''),
        x: p.x + L.cell / 2, y: p.y + 0.88 * L.cell, 'font-size': L.cell, 'text-anchor': 'middle',
      }, p.ch));
    });
    svg.appendChild(ink);
    box.appendChild(svg);
  }

  /** layout.json이 있으면 읽어 둔다 (없으면 config.js 값). 읽은 뒤 화면을 다시 그리도록 콜백. */
  async function load(onChange) {
    try {
      const res = await fetch('layout.json', { cache: 'no-store' });
      if (!res.ok) return;
      fromFile = await res.json();
      console.info('[paper] layout.json 사용', fromFile);
      onChange && onChange();
    } catch (_) { /* 파일 없음: config.js 값 사용 */ }
  }

  return { layout, cells, countCells, render, load };
})();
