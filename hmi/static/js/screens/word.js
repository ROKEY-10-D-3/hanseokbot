/*
 * screens/word.js — ③ 원하는 글자 쓰기
 *
 * - 한글 입력창 + 추천 문구 버튼(DB phrases: 한글 / 발음 / 영어 뜻 세 줄). 누르면 입력창에 채워짐.
 * - 입력한 글자가 추천 문구와 똑같으면 그 문구로 보고, 작성 중 화면에 속담+영어 번역을 보여준다.
 * - 직접 입력한 글자는 자동 로마자 발음만 보여준다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.word = (function () {
  const { $, esc } = HS.ui;
  const H = HS.hangul;

  /** 입력한 글자와 똑같은 추천 문구가 있으면 그 문구 객체, 없으면 null */
  function matchedPhrase(text) {
    return HS.data.phrases.find((p) => p.text === text) || null;
  }

  /**
   * 한글만 남긴다: 영어·숫자·기호는 입력하는 즉시 지우고 안내를 깜빡인다.
   * 한글 조합 중(자음·모음 단독)은 그대로 두고, 남으면 확인 버튼에서 검사로 막힌다.
   */
  function filterInput(e) {
    if (e && e.isComposing) return;                     // 한글 조합 중에는 건드리지 않음
    const el = $('#wordInput');
    let clean = el.value.replace(/[^가-힣ㄱ-ㅎㅏ-ㅣ ]/g, '');
    clean = cutToMax(clean);
    if (clean !== el.value) {
      const pos = el.selectionStart - (el.value.length - clean.length);
      el.value = clean;
      el.setSelectionRange(Math.max(0, pos), Math.max(0, pos));
      const hint = $('#wordHint');
      hint.classList.remove('flash'); void hint.offsetWidth; hint.classList.add('flash');
    }
  }

  /** 공백을 뺀 글자 수가 MAX_CHARS를 넘으면 넘는 글자를 뒤에서 자른다 (로봇이 쓸 수 있는 최대 글자 수). */
  function cutToMax(v) {
    const max = HS.CONFIG.MAX_CHARS;
    if (!max || H.countChars(v) <= max) return v;
    let n = 0, out = '';
    for (const ch of v) {
      if (ch !== ' ' && ++n > max) break;
      out += ch;
    }
    return out;
  }

  const text = () => $('#wordInput').value.trim().replace(/\s+/g, ' ');

  /** 추천 문구 버튼을 DB 목록으로 그린다. */
  function renderSuggestions() {
    $('#wordSuggest').innerHTML = HS.data.phrases.map((p, i) => `
      <button class="sug" data-i="${i}">
        <div class="sug-ko">${esc(p.text)}</div>
        <div class="sug-ro">${esc(p.roman)}</div>
        <div class="sug-en">${esc(p.meaning)}</div>
      </button>`).join('');
  }

  function render() {
    const t = text();
    const p = matchedPhrase(t);
    const v = H.validate(t, HS.data.exceptions);
    $('#wordErr').textContent = !v.ok && t ? `${v.msg} · ${v.msgEn}` : '';
    $('#wordOk').disabled = !v.ok;
    HS.ui.setPaper($('#wordPaper'), t, 240);
    // 추천 문구면 DB의 발음(예: haeng-bok → haeng · bok), 아니면 자동 변환
    $('#wordPron').textContent = !t ? '' : p && p.roman ? p.roman.split('-').join(' · ') : (v.ok ? H.romanize(t) : '');
    $('#wordMeaning').textContent = p ? p.meaning : '';
    HS.ui.$$('#wordSuggest .sug').forEach((b) => b.classList.toggle('on', HS.data.phrases[b.dataset.i] === p));
  }

  function confirm() {
    if ($('#wordOk').disabled) return;
    const t = text();
    const p = matchedPhrase(t);
    HS.writing.start({
      mode: 'word',
      text: t,
      pron: $('#wordPron').textContent,
      meaning: p ? p.meaning : '',
      proverb: p ? p.proverb : '',          // 추천 문구일 때만 작성 중 화면에 속담 표시
      proverbEn: p ? p.proverb_en : '',
      proverbKind: p ? (p.kind || '속담') : '',   // 속담 / 사자성어 (속담 아래 출처 줄)
    });
  }

  return {
    init() {
      const max = HS.CONFIG.MAX_CHARS;
      if (max) $('#wordHint').textContent = `한글만, 최대 ${max}글자까지 쓸 수 있어요 · Korean letters only, up to ${max}`;
      $('#wordInput').addEventListener('input', (e) => { filterInput(e); render(); });
      $('#wordInput').addEventListener('compositionend', () => { filterInput(); render(); });
      $('#wordOk').addEventListener('click', confirm);
      $('#wordSuggest').addEventListener('click', (e) => {
        const b = e.target.closest('.sug');
        if (!b) return;
        $('#wordInput').value = cutToMax(HS.data.phrases[b.dataset.i].text);
        render();
      });
    },
    enter() {
      $('#wordInput').value = '';
      renderSuggestions();
      render();
      setTimeout(() => $('#wordInput').focus(), 80);
    },
    onEnter: confirm,
    onEsc() { HS.app.go('home'); },
  };
})();
