/*
 * screens/done.js — ⑤ 완성 화면
 * "완성되었습니다! 작품을 받아가세요" + 화선지에 쓴 글자 + 발음·뜻. 10초 뒤 첫 화면으로.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.done = (function () {
  const { $ } = HS.ui;
  let timer = null, tick = null;

  return {
    /** 처음 한 번: '처음으로' 버튼 (10초 기다리지 않고 바로) */
    init() { $('#doneHome').addEventListener('click', () => HS.app.go('home')); },
    /** @param {object} job  writing.js가 넘겨주는 작업 정보 {text, pron, meaning, ...} */
    enter(job = {}) {
      HS.ui.setPaper($('#donePaper'), job.text || '', 220);
      $('#donePron').textContent = job.pron || '';
      $('#doneMeaning').textContent = job.meaning || '';
      let left = Math.round(HS.CONFIG.DONE_HOME_MS / 1000);
      const show = () => { $('#doneCount').textContent = `${left}초 후 첫 화면으로 · Returning in ${left}s`; };
      show();
      tick = setInterval(() => { left = Math.max(0, left - 1); show(); }, 1000);
      timer = setTimeout(() => HS.app.go('home'), HS.CONFIG.DONE_HOME_MS);
    },
    leave() { clearTimeout(timer); clearInterval(tick); },
    onEnter() { HS.app.go('home'); },    // Enter로 바로 처음으로
    onEsc() { HS.app.go('home'); },
  };
})();
