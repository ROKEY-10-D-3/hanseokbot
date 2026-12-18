/*
 * ui.js — 여러 화면이 같이 쓰는 작은 도우미 함수
 *
 *  HS.ui.$(sel)            document.querySelector 줄임
 *  HS.ui.esc(str)          HTML에 넣을 문자열 이스케이프 (DB 문구를 innerHTML로 넣을 때 필수)
 *  HS.ui.setPaper(el, txt) 화선지(A5) 미리보기에 로봇이 쓸 칸 위치 그대로 글자를 넣음 (paper.js)
 *  HS.ui.toast(msg)        화면 아래에 잠깐 뜨는 안내
 *  HS.ui.fitStage()        1600×900 무대를 창 크기에 맞춰 확대·축소 (16:9 유지, 스크롤 없음)
 */
window.HS = window.HS || {};

HS.ui = (function () {
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /**
   * 화선지에 글자를 넣는다. A5 종이(mm) 그대로, 로봇이 쓸 칸 위치에 25 mm 글자로 그린다 (paper.js).
   * 예전처럼 글자 수에 맞춰 크기를 키우지 않는다: 관람객이 실제 결과물 크기·위치를 미리 볼 수 있게.
   * @param {HTMLElement} el   .paper 요소
   * @param {string} text
   * @param {object} opts      paper.js render 옵션 (guides·fade·bad)
   */
  function setPaper(el, text, opts = {}) {
    HS.paper.render(el, text, typeof opts === 'object' ? opts : {});
  }

  let toastTimer = null;
  function toast(msg, kind = '', ms = 3500) {
    const el = $('#toast');
    el.textContent = msg;
    el.className = 'toast show ' + kind;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = 'toast'; }, ms);   // 할 일이 적힌 긴 안내는 길게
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

  return { $, $$, esc, setPaper, toast, fitStage, nowStr, proverbKindLabel };
})();
