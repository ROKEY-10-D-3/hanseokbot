/*
 * ui.js — 여러 화면이 같이 쓰는 작은 도우미 함수
 *
 *  HS.ui.$(sel)            document.querySelector 줄임
 *  HS.ui.esc(str)          HTML에 넣을 문자열 이스케이프 (DB 문구를 innerHTML로 넣을 때 필수)
 *  HS.ui.setPaper(el, txt) 화선지 미리보기에 글자를 넣고, 길이에 맞게 글자 크기·줄 수(1~3줄)를 조절
 *  HS.ui.toast(msg)        화면 아래에 잠깐 뜨는 안내
 *  HS.ui.confirm(...)      화면 안 확인 창 (삭제·리셋 전에). await 하면 true/false
 *  HS.ui.fitStage()        1600×900 무대를 창 크기에 맞춰 확대·축소 (16:9 유지, 스크롤 없음)
 */
window.HS = window.HS || {};

HS.ui = (function () {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /**
   * 화선지에 글자를 넣는다. 화선지 크기에 맞게 글자 크기와 줄 수(1~3줄)를 정한다.
   * @param {HTMLElement} el   .paper 요소
   * @param {string} text
   * @param {number} maxSize   글자 최대 크기(px)
   */
  function setPaper(el, text, maxSize = 240) {
    const t = String(text || '');
    el.textContent = '';
    if (t) {
      const inner = document.createElement('div');
      inner.className = 'paper-in';
      inner.textContent = t;
      el.appendChild(inner);
    }
    el.classList.toggle('empty', !t.trim());
    fitText(el, t, maxSize);
  }

  const LINE_H = 1.15;      // 여러 줄일 때 줄 높이 (CSS .paper-in과 같게)
  const MAX_LINES = 3;

  /**
   * 화선지(el) 안의 글자(.paper-in 또는 .write-text)를 화선지에 다 들어가게 맞춘다.
   *  1) 지금 글꼴로 한 줄 폭을 재서 글자 하나의 평균 폭(em)을 구한다.
   *  2) 1~3줄 중 글자가 가장 크게 들어가는 줄 수를 고른다(한 줄을 우선).
   *  3) 줄마다 같은 글자 수가 되게 폭을 정하고, 그래도 넘치면 조금씩 줄인다.
   * 화면이 안 보일 때(관리자 화면 등)는 크기를 잴 수 없으므로 refitAll()이 다시 맞춘다.
   */
  function fitText(el, text, maxSize = 240) {
    el._fit = { text: String(text || ''), maxSize };
    const inner = el.querySelector('.paper-in, .write-text');
    const len = Math.max(1, [...String(text || '')].length);
    const boxW = el.clientWidth, boxH = el.clientHeight;
    if (!inner) return;
    if (!boxW || !boxH) { inner.style.fontSize = '40px'; return; }   // 안 보이는 중: 나중에 refitAll
    const W = boxW * 0.88, H = boxH * 0.82;

    // 1) 한 줄일 때 글자당 폭(em)
    Object.assign(inner.style, { fontSize: '100px', whiteSpace: 'nowrap', width: 'auto', wordBreak: 'normal', lineHeight: '1' });
    const em = (inner.scrollWidth / 100) / len || 1;

    // 2) 줄 수 고르기: 더 크게 들어갈 때만(15% 이상) 줄을 늘린다
    let best = null;
    for (let lines = 1; lines <= MAX_LINES; lines++) {
      const per = Math.ceil(len / lines);
      const size = Math.min(maxSize, W / (per * em), H / (lines === 1 ? 1 : lines * LINE_H));
      if (!best || size > best.size * 1.15) best = { lines, per, size };
      if (per === 1) break;
    }

    // 3) 적용하고, 넘치면 줄이기
    let size = Math.floor(best.size);
    const apply = () => {
      inner.style.fontSize = size + 'px';
      if (best.lines > 1) {
        Object.assign(inner.style, { whiteSpace: 'normal', wordBreak: 'break-all', lineHeight: String(LINE_H),
          width: Math.ceil(best.per * em * size + 2) + 'px' });
      }
    };
    apply();
    while (size > 14 && (inner.scrollWidth > boxW || inner.scrollHeight > boxH)) { size = Math.floor(size * 0.93); apply(); }
  }

  /** 보이지 않을 때 맞춘 화선지를 다시 맞춘다 (관리자에서 돌아올 때, 글꼴을 다 받았을 때, 창 크기 바뀔 때). */
  function refitAll() {
    document.querySelectorAll('.paper').forEach((el) => { if (el._fit) fitText(el, el._fit.text, el._fit.maxSize); });
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(refitAll);

  let toastTimer = null;
  function toast(msg, kind = '') {
    const el = $('#toast');
    el.textContent = msg;
    el.className = 'toast show ' + kind;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = 'toast'; }, 3500);
  }

  /**
   * 확인 창을 띄우고 사용자가 고른 결과를 돌려준다 (브라우저 기본 confirm 대신 디자인에 맞춘 창).
   * @param {string} title   예: '이 항목을 삭제할까요?'
   * @param {string} msg     설명 (글자로만 표시)
   * @param {string} okLabel 확인 버튼 글자 (예: '삭제')
   * @returns {Promise<boolean>}
   */
  function confirm(title, msg = '', okLabel = '확인') {
    return new Promise((resolve) => {
      const m = $('#confirmModal'), yes = $('#confirmYes'), no = $('#confirmNo');
      $('#confirmTitle').textContent = title;
      $('#confirmMsg').textContent = msg;
      yes.textContent = okLabel;
      m.hidden = false;
      const done = (v) => {
        m.hidden = true;
        yes.onclick = no.onclick = null;
        document.removeEventListener('keydown', onKey, true);
        resolve(v);
      };
      const onKey = (e) => {
        if (e.key === 'Escape') { e.stopPropagation(); done(false); }
        // Enter는 포커스된 버튼이 처리 (기본 포커스 = 취소). 버튼 밖에서 Enter면 아무 일도 안 함
        if (e.key === 'Enter' && !e.target.closest('#confirmModal button')) { e.preventDefault(); e.stopPropagation(); }
      };
      yes.onclick = () => done(true);
      no.onclick = () => done(false);
      document.addEventListener('keydown', onKey, true);
      setTimeout(() => no.focus(), 30);
    });
  }

  /** 1600×900 기준으로 만든 화면을 창 크기에 맞춰 비율 그대로 확대·축소한다. */
  function fitStage() {
    const stage = $('#stage');
    const s = Math.min(window.innerWidth / 1600, window.innerHeight / 900);
    stage.style.transform = `translate(-50%, -50%) scale(${s})`;
  }

  /** 오늘 날짜 'YYYY-MM-DD HH:MM:SS' 문자열 (DB와 같은 현지 시각 형식) */
  /** 속담 종류 → 속담 아래 출처 줄 ('— 한국 속담 · Korean proverb' / '— 사자성어 · Four-character idiom') */
  function proverbKindLabel(kind) {
    return kind === '사자성어' ? '— 사자성어 · Four-character idiom' : '— 한국 속담 · Korean proverb';
  }

  function nowStr() {
    const d = new Date(), p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }

  return { $, $$, esc, setPaper, fitText, refitAll, toast, confirm, fitStage, nowStr, proverbKindLabel };
})();
