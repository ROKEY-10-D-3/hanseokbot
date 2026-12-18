/*
 * screens/done.js — ⑤ 완성 화면
 * "완성되었습니다! 작품을 받아가세요" + 화선지에 쓴 글자 + 발음·뜻(+추천 문구면 속담과 출처). 10초 뒤 첫 화면으로.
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
      if (job.mode === 'portrait' && job.portrait) HS.paper.renderPortrait($('#donePaper'), job.portrait);
      else {
        // 작성 화면과 같은 획을 사용하되 진행 표시와 현재 칸 강조는 제외한다.
        const paper = $('#writePaper .paper-svg:not(.portrait-svg)');
        if (paper?.querySelector('.chg') && HS.writing.recentDone()?.job === job) {
          const svg = paper.cloneNode(true);
          svg.classList.remove('fade');
          svg.querySelectorAll('.ghost').forEach(g => g.remove());
          svg.querySelectorAll('.current').forEach(cell => cell.classList.remove('current'));
          $('#donePaper').classList.remove('empty');
          $('#donePaper').replaceChildren(svg);
        } else HS.ui.setPaper($('#donePaper'), job.text || '');
      }
      $('#donePron').textContent = job.pron || '';
      $('#doneMeaning').textContent = job.meaning || '';
      const hasProverb = job.mode === 'word' && job.proverb;   // 추천 문구면 속담, 아니면 작성 중에 보여 준 한글 이야기
      const st = hasProverb ? null : job.story;
      $('#doneProverb').hidden = !hasProverb && !st;
      $('#doneProverbKo').textContent = hasProverb ? `“${job.proverb}”` : (st ? st.ko : '');
      $('#doneProverbKind').textContent = hasProverb ? HS.ui.proverbKindLabel(job.proverbKind) : (st ? '— 한글 이야기' : '');
      $('#doneProverb').classList.toggle('story', !hasProverb && !!st);
      $('#doneTook').hidden = !job.tookMs;
      $('#doneTook').textContent = job.tookMs ? `걸린 시간 ${HS.writing.mmss(job.tookMs)} · Finished in ${HS.writing.mmss(job.tookMs)}` : '';
      let left = Math.round(HS.CONFIG.DONE_HOME_MS / 1000);
      const show = () => { $('#doneCount').textContent = `${left}초 후 첫 화면으로 · Returning in ${left}s`; };
      show();
      tick = setInterval(() => { left = Math.max(0, left - 1); show(); }, 1000);
      timer = setTimeout(() => HS.app.go('home'), HS.CONFIG.DONE_HOME_MS);
    },
    leave() { clearTimeout(timer); clearInterval(tick); HS.writing.dismissDone(); },
  };
})();
