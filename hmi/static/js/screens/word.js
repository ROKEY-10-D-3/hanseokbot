/*
 * screens/word.js — ③ 원하는 글자 쓰기
 *
 * - 한글 입력창 + 추천 문구 버튼(DB phrases: 한글 / 발음 / 영어 뜻 세 줄). 누르면 입력창에 채워짐.
 * - 입력한 글자가 추천 문구와 똑같으면 그 문구로 보고, 작성 중 화면에 속담+영어 번역을 보여준다.
 * - 직접 입력한 글자는 자동 로마자 발음만 보여준다.
 * - 영어로 쓰면 바로 아래 '한국어 (수정 가능)' 칸에 오프라인 번역 결과를 보여준다(translate.js).
 *   단어 버튼 중 이름(빨간색)은 뜻 번역 없이 소리대로 쓴다(Tom → 톰). 대문자 이름은 미리 골라 둔다.
 *   로봇에는 한국어 칸의 글자를 보내고, 같은 쓸 수 없는 글자 검사·칸 수 제한을 거친다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.word = (function () {
  const { $, esc } = HS.ui;
  const H = HS.hangul;
  const T = HS.translate;
  const TR_DELAY_MS = 350;       // 영어 입력이 멈춘 뒤 번역할 때까지

  let english = false;           // 지금 입력이 영어인가 (영어 글자가 하나라도 있으면)
  let names = new Set();         // 소리대로 쓸 단어 (소문자)
  let touched = new Set();       // 방문객이 직접 누른 단어 (자동 이름 판정을 덮어씀)
  let trTimer = null, trSeq = 0;

  /** 입력한 글자와 똑같은 추천 문구가 있으면 그 문구 객체, 없으면 null */
  function matchedPhrase(text) {
    return HS.data.phrases.find((p) => p.text === text) || null;
  }

  /** '아무거나' 문구(hangul_stories.js)와 같으면 그 문구 (뜻만 있고 속담은 없음) */
  function randomMatched(text) {
    return HS.stories ? HS.stories.find(text) : null;
  }

  /** 로봇이 쓸 수 있고(글자 데이터·예외 검사 통과) 띄어쓰기 포함 최대 칸 수 이하인지 */
  function writable(t) {
    const max = H.maxCells();
    return (!max || [...t].length <= max) && H.validate(t, HS.data.exceptions, HS.data.available).ok;
  }

  /** 🎲 아무거나: 쓸 수 있는 짧은 문구를 무작위로 넣는다 (지금 문구와 다른 것) */
  function randomFill() {
    const r = HS.stories && HS.stories.randomPhrase(writable, text());
    if (!r) { HS.ui.toast('지금 쓸 수 있는 무작위 문구가 없어요 · No random phrase available', 'warn'); return; }
    $('#wordInput').value = r.text;
    onInput();
  }

  /**
   * 한글만 남긴다: 영어·숫자·기호는 입력하는 즉시 지우고 안내를 깜빡인다.
   * 한글 조합 중(자음·모음 단독)은 그대로 두고, 남으면 확인 버튼에서 검사로 막힌다.
   */
  function filterInput(e) {
    if (e && e.isComposing) return;                     // 한글 조합 중에는 건드리지 않음
    const el = $('#wordInput');
    english = T.hasEnglish(el.value);
    // 영어면 영어 글자·숫자·문장부호를 두고(번역 결과는 한국어 칸에서 검사), 한글이면 한글만
    let clean = english ? el.value.replace(/[^A-Za-z0-9가-힣 '’,.!?-]/g, '') : cutToMax(el.value.replace(/[^가-힣ㄱ-ㅎㅏ-ㅣ ]/g, ''));
    if (clean !== el.value) {
      const pos = el.selectionStart - (el.value.length - clean.length);
      el.value = clean;
      el.setSelectionRange(Math.max(0, pos), Math.max(0, pos));
      const hint = $('#wordHint');
      hint.classList.remove('flash'); void hint.offsetWidth; hint.classList.add('flash');
    }
  }

  /** 띄어쓰기 포함 칸 수가 최대 칸(종이 6칸 × 3줄)을 넘으면 넘는 글자를 뒤에서 자른다. */
  function cutToMax(v) {
    const max = H.maxCells();
    const chars = [...v];
    return !max || chars.length <= max ? v : chars.slice(0, max).join('');
  }

  /** 로봇에 보낼 글자: 영어면 한국어 칸, 아니면 입력창 */
  const text = () => (english ? $('#wordKo').value : $('#wordInput').value).trim().replace(/\s+/g, ' ');
  const englishText = () => $('#wordInput').value.trim().replace(/\s+/g, ' ');

  /** 한국어 칸: 한글·띄어쓰기만, 최대 칸 수까지 */
  function filterKo(e) {
    if (e && e.isComposing) return;
    const el = $('#wordKo');
    const clean = cutToMax(el.value.replace(/[^가-힣ㄱ-ㅎㅏ-ㅣ ]/g, ''));
    if (clean !== el.value) el.value = clean;
  }

  /** 단어 버튼(이름 고르기)을 그린다. */
  function renderNames() {
    const ws = T.words(englishText());
    ws.forEach((w) => {
      const k = w.en.toLowerCase();
      if (!touched.has(k)) { if (w.auto) names.add(k); else names.delete(k); }
    });
    $('#wordNamesBox').hidden = !ws.length;
    $('#wordNames').innerHTML = ws.map((w) => {
      const on = names.has(w.en.toLowerCase());
      return `<button class="chip${on ? ' on' : ''}" data-en="${esc(w.en)}">${esc(w.en)}${on && w.ko ? ' → ' + esc(w.ko) : ''}</button>`;
    }).join('');
  }

  /** 영어 → 한국어 번역을 (잠시 뒤) 요청하고 결과를 한국어 칸에 넣는다. */
  function scheduleTranslate(delay = TR_DELAY_MS) {
    clearTimeout(trTimer);
    const en = englishText();
    if (!english || !en) return;
    $('#wordTrMsg').textContent = '번역 중… · Translating…';
    trTimer = setTimeout(async () => {
      const seq = ++trSeq;
      const picked = T.words(en).filter((w) => names.has(w.en.toLowerCase())).map((w) => w.en);
      try {
        const r = await T.toKorean(en, picked);
        if (seq !== trSeq) return;                       // 그새 입력이 바뀜
        $('#wordKo').value = cutToMax(r.ko);
        $('#wordTrMsg').textContent = [...r.ko].length > [...$('#wordKo').value].length
          ? `번역이 길어서 ${H.maxCells()}칸까지만 넣었어요. 고쳐 주세요 · Too long, please shorten`
          : '번역이 어색하면 고쳐 주세요 · Edit if it looks wrong';
      } catch (err) {
        if (seq !== trSeq) return;
        $('#wordTrMsg').textContent = err.status === 503
          ? '번역기를 쓸 수 없어요. 아래 칸에 한글로 직접 써 주세요 · Translator offline, please type Korean'
          : '번역하지 못했어요. 한국어 칸에 직접 써 주세요 · Could not translate, please type Korean';
      }
      render();
    }, delay);
  }

  function onInput(e) {
    filterInput(e);
    $('#wordConvBox').hidden = !english;
    $('#wordSuggest').hidden = $('#wordSugLbl').hidden = english;   // 영어를 쓰는 동안 추천 문구는 접음
    if (english) { renderNames(); scheduleTranslate(); }
    else { clearTimeout(trTimer); trSeq++; $('#wordKo').value = ''; }
    render();
  }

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
    const v = H.validate(t, HS.data.exceptions, HS.data.available);
    $('#wordErr').textContent = !v.ok && t ? `${v.msg} · ${v.msgEn}` : '';
    $('#wordOk').disabled = !v.ok;
    $('#wordInput').classList.toggle('bad', !v.ok && !!t && !english);
    $('#wordKo').classList.toggle('bad', !v.ok && !!t && english);
    HS.ui.setPaper($('#wordPaper'), t, { bad: v.bad.filter(H.isSyllable) });   // 쓸 수 없는 글자는 빨간색 (조합 중인 자모는 제외)
    // 추천 문구면 DB의 발음(예: haeng-bok → haeng · bok), 아니면 자동 변환
    $('#wordPron').textContent = !t ? '' : p && p.roman ? p.roman.split('-').join(' · ') : (v.ok ? H.romanize(t) : '');
    const rp = p ? null : randomMatched(t);
    $('#wordMeaning').textContent = english ? englishText() : (p ? p.meaning : (rp ? rp.meaning : ''));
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
      meaning: english ? englishText() : (p ? p.meaning : ((randomMatched(t) || {}).meaning || '')),   // 영어로 쓴 원문
      proverb: p ? p.proverb : '',          // 추천 문구일 때만 작성 중 화면에 속담 표시
      proverbEn: p ? p.proverb_en : '',
      proverbKind: p ? (p.kind || '속담') : '',   // 속담 / 사자성어 (속담 아래 출처 줄)
    });
  }

  return {
    init() {
      const max = H.maxCells();
      if (max) $('#wordHint').textContent = `한글 또는 영어 · 종이에는 띄어쓰기 포함 최대 ${max}칸 · Korean or English, up to ${max} on paper`;
      $('#wordInput').addEventListener('input', onInput);
      $('#wordInput').addEventListener('compositionend', () => onInput());
      $('#wordKo').addEventListener('input', (e) => { filterKo(e); render(); });
      $('#wordKo').addEventListener('compositionend', () => { filterKo(); render(); });
      $('#wordNames').addEventListener('click', (e) => {
        const b = e.target.closest('.chip');
        if (!b) return;
        const k = b.dataset.en.toLowerCase();
        touched.add(k);
        if (names.has(k)) names.delete(k); else names.add(k);
        renderNames();
        scheduleTranslate(0);
      });
      $('#wordOk').addEventListener('click', confirm);
      $('#wordRandom').addEventListener('click', randomFill);
      $('#wordSuggest').addEventListener('click', (e) => {
        const b = e.target.closest('.sug');
        if (!b) return;
        $('#wordInput').value = cutToMax(HS.data.phrases[b.dataset.i].text);
        onInput();
      });
    },
    enter() {
      $('#wordInput').value = '';
      $('#wordKo').value = '';
      names = new Set(); touched = new Set();
      renderSuggestions();
      onInput();
      T.check();                                  // 번역 모델 준비 여부를 미리 확인 (첫 번역 대기 줄이기)
      setTimeout(() => $('#wordInput').focus(), 80);
    },
    onEnter: confirm,
    onEsc() { HS.app.go('home'); },
  };
})();
