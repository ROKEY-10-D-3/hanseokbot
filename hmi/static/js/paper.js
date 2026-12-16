/*
 * paper.js — A5 종이 미리보기 (로봇이 실제로 쓸 위치·칸·줄을 mm 단위 그대로 그림)
 *
 *  HS.paper.layout()                  종이·여백·칸 크기와 칸 수 {pw, ph, margin, cell, line, cols, rows, max}
 *  HS.paper.arrange(text, mode)       글자 배치 → {lines, wrap, cells:[{ch, line, x, y, size}], bbox, ok, errors}
 *  HS.paper.countCells(text)          띄어쓰기 포함 칸 수 (입력 제한 기준, 최대 18칸)
 *  HS.paper.render(el, text, opts)    .paper 요소 안에 SVG(viewBox = 종이 mm)를 그림
 *  HS.paper.renderPortrait(el, job, opts)  붓 초상화 미리보기 (로봇이 그릴 획 + 오른쪽 아래 이름, hmi/portrait.py job)
 *      opts.guides  'light'(관람객: 여백·글자 칸을 연하게) | 'full'(관리자: 줄 칸·번호·치수까지) | 'none'
 *      opts.fade    true면 글자를 흐린 밑글씨로 (작성 중 화면이 완료한 글자에 .inked를 붙임)
 *      opts.bad     빨간색으로 보일 글자 목록
 *
 * ★ 배치 규칙은 로봇 쪽 ros2_ws/tools/paper_layout.py arrange()를 한 줄씩 옮긴 것이다 (2026-12-14 가운데 정렬 채택).
 *   규칙을 바꾸면 두 파일을 같이 고치고 hmi/tests/test_paper_js_matches_python.py로 좌표가 같은지 확인한다.
 *   - center(기본): 띄어쓰기(어절) 단위로 줄을 나누고, 줄 수가 가장 적으면서 줄 길이가 고른 나누기를 고른다.
 *                  각 줄은 가로 가운데, 줄 덩어리 전체는 세로 가운데. 줄 안 띄어쓰기는 반 칸.
 *                  한 줄(6칸)보다 긴 어절은 고르게 자르고, 어절 단위로 3줄을 넘으면 글자 단위(6칸씩)로 다시 나눈다.
 *   - top_left: 예전 방식 (왼쪽 위 칸부터 6칸씩, 띄어쓰기도 한 칸). 로봇 write_text.py --align top_left와 같은 배치.
 *   좌표: 종이 왼쪽 위가 원점, x 오른쪽·y 아래 [mm]. 각 칸의 x·y는 칸 왼쪽 위.
 *   글자 위쪽(em −880)이 칸 위에 오므로 SVG 글자 기준선 = 칸 위 + 0.88 × 칸.
 * 화면 글꼴(ChosunGs)과 로봇 획 데이터는 같은 글꼴에서 나왔지만 획 굵기가 달라 위치는 근사치다.
 *
 * 값은 config.js PAPER에서 읽고, static/layout.json(ros2_ws/tools/export_layout.py가 robot.yaml로 만듦)이
 * 있으면 그 값을 우선 쓴다 → 나중에 로봇 설정 하나로 통일할 때 HMI 코드는 그대로 둔다.
 */
window.HS = window.HS || {};

HS.paper = (function () {
  const NS = 'http://www.w3.org/2000/svg';
  const EPS = 1e-6;
  let fromFile = null;          // layout.json 내용 (있을 때만)

  /** 칸 설정 (paper_layout.py PaperSpec과 같은 값·같은 식) */
  function layout() {
    const P = HS.CONFIG.PAPER;
    const f = fromFile || {};
    const [pw, ph] = f.paper_mm || P.SIZE_MM;
    const margin = f.margin_mm ?? P.MARGIN_MM;
    const cell = f.cell_mm ?? P.CELL_MM;
    const line = f.line_mm ?? cell * P.LINE_RATIO;
    const inkBottom = P.INK_BOTTOM;                      // 먹이 칸 위에서 이 배수만큼 내려옴 (1.02)
    const spaceRatio = P.SPACE_RATIO ?? 0.5;             // center 줄 안 띄어쓰기 폭 = 칸 × 이 값
    const aw = pw - 2 * margin, ah = ph - 2 * margin;
    const cols = Math.max(0, Math.floor(aw / cell + 1e-9));
    const rows = Math.max(0, Math.floor((ah - inkBottom * cell) / line + 1 + 1e-9));
    return { pw, ph, margin, cell, line, inkBottom, spaceRatio, ax: margin, ay: margin, aw, ah, cols, rows, max: cols * rows };
  }

  const chars = (s) => [...String(s || '')];             // 한글 한 글자 = 한 요소 (파이썬 문자열 인덱스와 같게)
  const countCells = (text) => chars(text).length;

  /** 앞뒤 공백 제거, 연속 공백은 하나로 (paper_layout.clean) */
  const clean = (text) => String(text || '').trim().split(/\s+/).filter(Boolean).join(' ');

  /** 문자열 폭 [mm]: 글자 = 한 칸, 띄어쓰기 = 반 칸 (paper_layout._width) */
  const width = (s, L) => chars(s).reduce((a, ch) => a + L.cell * (ch === ' ' ? L.spaceRatio : 1), 0);

  /** 한 줄(n칸)보다 긴 어절은 고르게 자른 조각으로 (8자 → 4+4, 18자 → 6+6+6) */
  function splitLong(words, n) {
    const out = [];
    for (const w of words) {
      const c = chars(w);
      const size = c.length ? Math.ceil(c.length / Math.ceil(c.length / n)) : 1;
      if (!c.length) { out.push(''); continue; }
      for (let i = 0; i < c.length; i += size) out.push(c.slice(i, i + size).join(''));
    }
    return out;
  }

  /** (줄 수, 가장 긴 줄, 줄 폭 제곱합) 순서로 작은 것이 좋은 나누기 — 파이썬 튜플 비교와 같음 */
  const less = (a, b) => a[0] !== b[0] ? a[0] < b[0] : a[1] !== b[1] ? a[1] < b[1] : a[2] < b[2];

  /**
   * 어절 단위 줄 나누기 (paper_layout._wrap_words). 뒤에서부터 "i번째 어절부터 끝까지"의 최선 나누기를 구한다(동적 계획법).
   * 줄 수가 가장 적은 것 중 가장 긴 줄이 가장 짧고 줄 폭이 고른 것을 고른다
   * → '하늘과 / 바람과 별과 / 시'처럼 마지막 줄에 한 글자만 남지 않는다.
   */
  function wrapWords(text, L) {
    const aw = L.aw + EPS;
    const words = splitLong(text.split(' '), Math.max(1, L.cols));
    const n = words.length;
    const best = { [n]: [0, 0, 0, null] };
    for (let i = n - 1; i >= 0; i--) {
      let cand = null;
      for (let j = i + 1; j <= n; j++) {
        const w = width(words.slice(i, j).join(' '), L);
        if (w > aw && j > i + 1) break;                  // 한 줄에 안 들어감 (어절 하나는 늘 허용)
        const [k, mx, sq] = best[j];
        const key = [k + 1, Math.max(mx, w), sq + w * w];
        if (cand === null || less(key, cand)) cand = [...key, j];
      }
      best[i] = cand;
    }
    const lines = [];
    for (let i = 0; i < n; i = best[i][3]) lines.push(words.slice(i, best[i][3]).join(' '));
    return lines;
  }

  /** 글자 단위로 cols칸씩 (줄 처음·끝의 띄어쓰기는 버림) (paper_layout._wrap_chars) */
  function wrapChars(text, L) {
    const n = Math.max(1, L.cols), c = chars(text), out = [];
    for (let i = 0; i < c.length; i += n) {
      const s = c.slice(i, i + n).join('').replace(/^ +| +$/g, '');
      if (s) out.push(s);
    }
    return out;
  }

  /** center 줄 나누기: 어절 단위 → 줄 수를 넘으면 글자 단위 */
  function wrap(text, L) {
    const t = clean(text);
    if (!t) return [[], 'word'];
    const lines = wrapWords(t, L);
    return lines.length <= L.rows ? [lines, 'word'] : [wrapChars(t, L), 'char'];
  }

  /**
   * 문구의 칸 배치 (paper_layout.arrange와 같은 결과).
   * @param {string} text
   * @param {'center'|'top_left'} mode  기본 center (config.PAPER.ALIGN으로 바꿀 수 있음)
   * @returns {{mode, text, lines, wrap, cells:{ch,line,x,y,size}[], bbox, ok, errors}}
   *   cells에는 띄어쓰기가 없다 (칸을 비우므로). 순서는 쓰는 순서 = 작성 중 화면의 진행률 순서.
   */
  function arrange(text, mode) {
    const L = layout();
    mode = mode || HS.CONFIG.PAPER.ALIGN || 'center';
    const { ax, ay, aw, ah, cell } = L;
    let lines, how, cells = [];
    if (mode === 'top_left') {
      const raw = chars(text);                           // 입력 그대로 (공백도 칸), write_text.layout()과 같음
      lines = [];
      for (let i = 0; i < raw.length; i += L.cols) lines.push(raw.slice(i, i + L.cols).join(''));
      how = 'cell';
      lines.forEach((s, i) => chars(s).forEach((ch, j) => {
        if (ch !== ' ') cells.push({ ch, line: i + 1, x: ax + j * cell, y: ay + i * L.line, size: cell });
      }));
    } else {
      [lines, how] = wrap(text, L);
      const th = lines.length ? (lines.length - 1) * L.line + L.inkBottom * cell : 0;   // 줄 덩어리 높이 (마지막 줄은 먹 아래끝까지)
      const top = ay + (ah - th) / 2;                                                    // 세로 가운데
      lines.forEach((s, i) => {
        let x = ax + (aw - width(s, L)) / 2;                                              // 줄마다 가로 가운데
        for (const ch of chars(s)) {
          if (ch !== ' ') cells.push({ ch, line: i + 1, x, y: top + i * L.line, size: cell });
          x += cell * (ch === ' ' ? L.spaceRatio : 1);
        }
      });
    }
    const errors = [];
    if (!clean(text)) errors.push('문구가 비어 있음');
    if (lines.length > L.rows) errors.push(`문구가 ${lines.length}줄: 최대 ${L.rows}줄 (띄어쓰기 포함 최대 ${L.max}칸)`);
    for (const c of cells) {
      const x1 = c.x + c.size, y1 = c.y + L.inkBottom * c.size;
      if (c.x < ax - EPS || c.y < ay - EPS || x1 > ax + aw + EPS || y1 > ay + ah + EPS) {
        errors.push(`${c.ch}(${c.line}줄)이 쓰기 영역 밖`);
        break;
      }
    }
    const bbox = cells.length ? [Math.min(...cells.map((c) => c.x)), Math.min(...cells.map((c) => c.y)),
      Math.max(...cells.map((c) => c.x + c.size)), Math.max(...cells.map((c) => c.y + L.inkBottom * c.size))] : null;
    return { mode, text: String(text || ''), lines, wrap: how, cells, bbox, ok: !errors.length, errors };
  }

  const el = (tag, attrs = {}, text) => {
    const e = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v));
    if (text != null) e.textContent = text;
    return e;
  };

  /** 획 하나(점마다 폭이 다름)를 선분들로. 폭 0 = 붓이 떠 있는 구간이라 그리지 않음 */
  function addSegments(g, st) {
    for (let i = 1; i < st.length; i++) {
      const w = (st[i - 1][2] + st[i][2]) / 2;
      if (w <= 0) continue;
      g.appendChild(el('line', { x1: st[i - 1][0], y1: st[i - 1][1], x2: st[i][0], y2: st[i][1], 'stroke-width': w.toFixed(2) }));
    }
  }

  /**
   * 흐린 밑글씨: 먹 묶음을 복사한다. 투명도는 묶음 전체에 한 번만 (base.css .ghost).
   */
  function ghostOf(ink, kind = '') {
    const g = ink.cloneNode(true);
    g.setAttribute('class', `ghost ${kind}`.trim());
    g.querySelectorAll('[class]').forEach((e) => e.removeAttribute('class'));   // 진행 표시(.pst 찾기)에 안 걸리게
    return g;
  }

  /** 획 묶음의 길이 [mm] */
  const strokeLength = (g) => segments(g).total;
  function segments(g) {
    if (!g._segs) {
      let total = 0;
      const list = [...g.querySelectorAll('line')].map((e) => {
        const [x1, y1, x2, y2] = ['x1', 'y1', 'x2', 'y2'].map((k) => Number(e.getAttribute(k)));
        const s = { e, x1, y1, x2, y2, from: total, len: Math.hypot(x2 - x1, y2 - y1) };
        total += s.len;
        return s;
      });
      g._segs = { list, total };
    }
    return g._segs;
  }

  /** 획을 시작점부터 frac(0~1)만큼만 보인다 (작성 중 화면: 로봇이 긋는 중인 획) */
  function drawPart(g, frac) {
    const { list, total } = segments(g);
    const at = total * Math.max(0, Math.min(1, frac));
    list.forEach((s) => {
      const k = frac >= 1 ? 1 : s.len ? Math.min(1, (at - s.from) / s.len) : (at > s.from ? 1 : 0);
      s.e.style.display = k > 0 ? '' : 'none';
      if (k > 0) {
        s.e.setAttribute('x2', s.x1 + (s.x2 - s.x1) * k);
        s.e.setAttribute('y2', s.y1 + (s.y2 - s.y1) * k);
      }
    });
  }

  function render(box, text, opts = {}) {
    const { guides = 'light', fade = false, bad = [] } = opts;
    const L = layout();
    const t = String(text || '');
    const r = arrange(t);
    box.textContent = '';
    box.classList.toggle('empty', !t.trim());
    box.classList.toggle('over', countCells(t) > L.max || !!(t.trim() && !r.ok));
    const svg = el('svg', { viewBox: `0 0 ${L.pw} ${L.ph}`, class: `paper-svg g-${guides}${fade ? ' fade' : ''}` });

    if (guides !== 'none') {
      const g = el('g', { class: 'guides' });
      // 쓰기 영역 (여백 2.5 cm 안쪽, 12/15 20 → 25 mm)
      g.appendChild(el('rect', { class: 'area', x: L.ax, y: L.ay, width: L.aw, height: L.ah }));
      if (guides === 'full') {
        // 관리자: 줄마다 높이 띠(줄 간격)와 가운데 세로선 → 줄 나눔·가운데 정렬이 눈에 보이게
        r.lines.forEach((_, i) => {
          const c0 = r.cells.find((c) => c.line === i + 1);
          if (c0) g.appendChild(el('rect', { class: 'band', x: L.ax, y: c0.y, width: L.aw, height: L.cell }));
        });
        g.appendChild(el('line', { class: 'mid', x1: L.pw / 2, y1: L.ay, x2: L.pw / 2, y2: L.ph - L.ay }));
        g.appendChild(el('text', { class: 'dim', x: L.pw / 2, y: L.ay - 6, 'text-anchor': 'middle' },
          `A5 ${L.pw}×${L.ph} mm · 여백 ${L.margin} mm · 칸 ${L.cell} mm · 줄 간격 ${+L.line.toFixed(2)} mm · 가운데 정렬`));
        g.appendChild(el('text', { class: 'dim', x: L.pw / 2, y: L.ph - L.margin + 9, 'text-anchor': 'middle' },
          `최대 ${L.rows}줄 · 띄어쓰기 포함 최대 ${L.max}칸 · 띄어쓰기 기준 줄 나눔`));
      }
      // 글자가 놓일 칸 (관람객: 연하게, 관리자: 점선 + 번호)
      r.cells.forEach((c, i) => {
        g.appendChild(el('rect', { class: 'cell', x: c.x, y: c.y, width: c.size, height: c.size }));
        if (guides === 'full') g.appendChild(el('text', { class: 'num', x: c.x + 1, y: c.y + 3.2 }, i + 1));
      });
      svg.appendChild(g);
    }

    const ink = el('g', { class: 'ink' });
    // opts.strokes: 로봇이 쓸 먹을 글자별·획별로 (서버 /api/text-preview, 12/15 작성 중 화면 획 단위).
    // 글자 하나 = <g class="chg">, 획 하나 = <g class="pst"> (선분마다 실제 폭). 글자 수가 안 맞으면 글꼴로.
    const strokes = opts.strokes;
    if (strokes && strokes.length === r.cells.filter((c) => c.ch !== ' ').length) {
      strokes.forEach((chr) => {
        const cg = el('g', { class: 'chg' });
        chr.forEach((st) => {
          const g = el('g', { class: 'pst' });
          addSegments(g, st);
          cg.appendChild(g);
        });
        ink.appendChild(cg);
      });
      if (fade) svg.appendChild(ghostOf(ink, 'fill'));       // 아직 안 쓴 글자: 옅은 한 가지 색, 외곽선 없음 (12/16)
      svg.appendChild(ink);
      box.appendChild(svg);
      return;
    }
    r.cells.forEach((c) => {
      ink.appendChild(el('text', {
        class: 'ch' + (bad.includes(c.ch) ? ' bad' : ''),
        x: c.x + c.size / 2, y: c.y + 0.88 * c.size, 'font-size': c.size, 'text-anchor': 'middle',
      }, c.ch));
    });
    svg.appendChild(ink);
    box.appendChild(svg);
  }

  /**
   * 붓 초상화 미리보기: 로봇이 그릴 획(job.portrait.strokes, 종이 mm·굵기 mm) + 오른쪽 아래 이름 (hmi/portrait.py).
   * 획 하나 = .pst polyline (굵기 = 그 획 점 굵기 평균), 이름 글자 = .ch. 진행률 순서 = 획 순서 → 이름 순서.
   * @param {HTMLElement} box   .paper 요소
   * @param {object} job        portrait.py convert() 결과 (없으면 빈 종이)
   * @param {object} opts       {fade: 흐린 밑그림(작성 중), guides: 'light'|'none'}
   */
  function renderPortrait(box, job, opts = {}) {
    const { fade = false, guides = 'light' } = opts;
    const L = layout();
    box.textContent = '';
    box.classList.toggle('empty', !job);
    box.classList.remove('over');
    const svg = el('svg', { viewBox: `0 0 ${L.pw} ${L.ph}`, class: `paper-svg portrait-svg g-${guides}${fade ? ' fade' : ''}` });
    if (guides !== 'none') {
      const g = el('g', { class: 'guides' });
      g.appendChild(el('rect', { class: 'area', x: L.ax, y: L.ay, width: L.aw, height: L.ah }));
      if (job && job.portrait.box && !job.portrait.strokes.length) {   // 사진 전: 초상화가 들어갈 칸
        const [bx, by, bs] = job.portrait.box;
        g.appendChild(el('rect', { class: 'cell pbox', x: bx, y: by, width: bs, height: bs }));
      }
      (job ? job.name.cells : []).forEach((c) => g.appendChild(el('rect', { class: 'cell', x: c.x, y: c.y, width: c.size, height: c.size })));
      svg.appendChild(g);
    }
    if (job) {
      const ink = el('g', { class: 'ink' });
      if (job.preview && job.preview.length === job.portrait.strokes.length + job.name.cells.length) {
        // 실제로 그려지는 먹 (서버가 로봇과 같은 계획으로 만든 것, 12/15): 묶음 하나 = 진행률 한 칸, 선분마다 실제 폭
        job.preview.forEach((group) => {
          const g = el('g', { class: 'pst' });
          group.forEach((st) => {
            addSegments(g, st);
          });
          ink.appendChild(g);
        });
        if (fade) svg.appendChild(ghostOf(ink));
        svg.appendChild(ink);
        box.appendChild(svg);
        return;
      }
      job.portrait.strokes.forEach((st) => {
        const w = st.reduce((a, p) => a + p[2], 0) / st.length;
        ink.appendChild(el('polyline', { class: 'pst', points: st.map((p) => `${p[0]},${p[1]}`).join(' '), 'stroke-width': w.toFixed(2) }));
      });
      if (fade) svg.appendChild(ghostOf(ink));              // 이름 글자(.ch)는 글꼴이라 CSS로 흐리게
      job.name.cells.forEach((c) => ink.appendChild(el('text', {
        class: 'ch', x: c.x + c.size / 2, y: c.y + 0.88 * c.size, 'font-size': c.size, 'text-anchor': 'middle',
      }, c.ch)));
      svg.appendChild(ink);
    }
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

  return { layout, arrange, countCells, clean, render, renderPortrait, load, drawPart, strokeLength };
})();
