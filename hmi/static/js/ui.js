/*
 * ui.js — 여러 화면이 같이 쓰는 작은 도우미 함수
 *
 *  HS.ui.$(sel)            document.querySelector 줄임
 *  HS.ui.esc(str)          HTML에 넣을 문자열 이스케이프 (DB 문구를 innerHTML로 넣을 때 필수)
 *  HS.ui.setPaper(el, txt) 화선지 미리보기에 글자를 넣고, 길이에 맞게 글자 크기를 조절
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
   * 화선지에 글자를 넣는다. 글자 수가 많을수록 작게 해서 한 줄에 들어가게 한다.
   * @param {HTMLElement} el   .paper 요소
   * @param {string} text
   * @param {number} maxSize   글자 최대 크기(px)
   */
  function setPaper(el, text, maxSize = 240) {
    const t = String(text || '');
    el.textContent = t;
    el.classList.toggle('empty', !t.trim());
    fitText(el, t, maxSize);
  }

  /** 상자 너비·높이에 맞춰 font-size를 정한다 (한글 한 글자 ≈ 정사각형으로 계산). */
  function fitText(el, text, maxSize = 240) {
    const len = Math.max(1, [...String(text || '')].length);
    const w = el.clientWidth || 600, h = el.clientHeight || 400;
    const size = Math.min(maxSize, h * 0.72, (w * 0.86) / len);
    el.style.fontSize = Math.max(28, Math.floor(size)) + 'px';
  }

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

  return { $, $$, esc, setPaper, fitText, toast, confirm, fitStage, nowStr, proverbKindLabel };
})();
