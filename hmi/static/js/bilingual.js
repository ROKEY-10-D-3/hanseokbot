/*
 * bilingual.js — "한국어 · English" 한 줄 안내를 "한국어 / (다음 줄) English"로 나눠 보여 준다
 *
 * 안내·오류·라벨 문구는 화면 곳곳에서 textContent로 바뀌므로, 문구마다 고치지 않고 여기서 한 번에 처리한다.
 *   - 마지막 ' · ' 뒤가 영어(한글 없음, 영문자로 시작)이면 그 부분을 <span class="bi-en">으로 다음 줄에
 *   - 짧은 것(합쳐서 MIN_LEN자 미만, 예: '이름 · Your name')은 한 줄 그대로
 *   - 버튼은 건드리지 않음 (버튼은 index.html에서 .b-ko/.b-en 두 줄로 따로 씀)
 */
window.HS = window.HS || {};

HS.bilingual = (function () {
  const SEL = '.hint, .err, .pt-msg, .pt-or, .lbl, .conv .lbl, #ptStats, #ptBelow, .modal .sub, .confirm-msg';
  const MIN_LEN = 28;
  const HANGUL = /[가-힣]/;

  /** 'ko · en' → [ko, en] 또는 null */
  function split(text) {
    const t = String(text || '');
    if (t.length < MIN_LEN || !HANGUL.test(t)) return null;
    const i = t.lastIndexOf(' · ');
    if (i <= 0) return null;
    const ko = t.slice(0, i), en = t.slice(i + 3);
    if (!HANGUL.test(ko) || HANGUL.test(en) || !/^[A-Za-z0-9"“'(]/.test(en)) return null;
    return [ko, en];
  }

  /** 요소 바로 아래 글자 마디만 나눈다 (안에 든 숫자 표시 span 등은 그대로 둠) */
  function apply(el) {
    if (!el || el.nodeType !== 1 || !el.matches(SEL) || el.closest('button')) return;
    for (const node of [...el.childNodes]) {
      if (node.nodeType !== 3) continue;
      const parts = split(node.nodeValue.replace(/\s+$/, ''));
      if (!parts) continue;
      const en = document.createElement('span');
      en.className = 'bi-en';
      en.textContent = parts[1];
      node.nodeValue = parts[0];
      node.after(en);
    }
  }

  function scan(root) {
    if (root.nodeType !== 1) return;
    if (root.matches(SEL)) apply(root);
    root.querySelectorAll(SEL).forEach(apply);
  }

  function init() {
    scan(document.body);
    new MutationObserver((muts) => {
      for (const m of muts) {
        if (m.type === 'characterData') apply(m.target.parentElement);
        else {
          apply(m.target);
          m.addedNodes.forEach((n) => { if (n.nodeType === 1 && !n.classList.contains('bi-en')) scan(n); });
        }
      }
    }).observe(document.body, { childList: true, characterData: true, subtree: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
  return { split, apply };
})();
