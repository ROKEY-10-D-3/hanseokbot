/*
 * translate.js — 영어 → 한국어 (오프라인 번역 서버 /api/translate 호출) + 이름 예외
 *
 * 어느 화면에서나 쓸 수 있게 화면과 떨어진 함수만 둔다.
 *   (원하는 글자 화면 word.js, 붓 초상화 옆 글귀 화면 등)
 *
 *   HS.translate.hasEnglish('I love Tom')               → true
 *   HS.translate.words('I love Tom')                     → [{en:'I'}, {en:'love'}, {en:'Tom', ko:'톰', auto:true}] (이름 후보 표시)
 *   await HS.translate.toKorean('I love Tom', ['Tom'])   → { ko:'나는 톰을 사랑해', raw:'…' }
 *   HS.translate.nameToKorean('Tom')                     → '톰'   (이름 칸은 번역하지 않고 늘 이것만)
 *
 * 이름: 뜻으로 번역하지 않고 소리대로(외래어 표기법 규칙 hangul.js + 예외 사전 name_dict.js) 바꾼다.
 *       문장 안에서는 화면이 이름으로 고른 단어만 그렇게 하고, 나머지는 번역한다.
 */
window.HS = window.HS || {};

HS.translate = (function () {
  let ready = null;        // null = 아직 확인 안 함, true/false = 서버에 번역 모델이 있는지
  let reason = '';

  const WORD_RE = /[A-Za-z]+(?:['’][A-Za-z]+)?/g;
  // 대문자로 시작해도 이름으로 보지 않을 흔한 단어 (문장 첫 단어 등)
  const NOT_NAME = new Set(('i im ive ill id me my we our you your he she it they them his her their the a an ' +
    'and or but so if to of in on at for with from by this that these those is are was were be am do does did ' +
    'have has had not no yes hi hello hey dear love happy thank thanks please good best merry new korea korean ' +
    'mom dad mother father sister brother friend friends family god').split(' '));

  const hasEnglish = (text) => /[A-Za-z]/.test(String(text || ''));

  /** 영어 이름 한 단어(또는 이름 칸 전체) → 한글 소리 표기 */
  const nameToKorean = (en) => HS.hangul.englishToHangul(String(en || '').replace(/['’]s$/i, ''));

  /**
   * 문장 속 영어 단어 목록 (중복 없이, 나온 순서). 이름일 것 같은 단어는 auto:true.
   *  - 예외 사전(name_dict.js)에 있는 단어 → 이름
   *  - 문장 첫 단어가 아닌데 대문자로 시작하는 단어 → 이름
   */
  function words(text) {
    const t = String(text || '');
    const out = [], seen = new Set();
    let m;
    WORD_RE.lastIndex = 0;
    while ((m = WORD_RE.exec(t))) {
      const en = m[0].replace(/['’]s$/i, '');
      const key = en.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      const before = t.slice(0, m.index).trim();
      const first = !before || /[.!?]$/.test(before);
      const inDict = !!(HS.NAME_DICT && HS.NAME_DICT[key]);
      const auto = !NOT_NAME.has(key) && en.length > 1 && (inDict || (!first && /^[A-Z]/.test(en)));
      out.push({ en, ko: nameToKorean(en), auto });
    }
    return out;
  }

  /** 서버에 번역 모델이 준비됐는지 (처음 한 번만 묻고 기억). */
  async function check() {
    if (ready !== null) return ready;
    try {
      const r = await fetch((HS.CONFIG.API_BASE || '') + '/api/translate');
      const j = await r.json();
      ready = !!j.ok; reason = j.error || '';
    } catch (e) {
      ready = false; reason = '서버에 연결할 수 없습니다';
    }
    return ready;
  }

  /**
   * 영어 → 한국어. names: 소리대로 쓸 영어 단어 목록.
   * 실패하면 예외 (status 503 = 번역 모델 없음).
   */
  async function toKorean(text, names = []) {
    const map = {};
    names.forEach((en) => { const ko = nameToKorean(en); if (ko) map[en] = ko; });
    const r = await fetch((HS.CONFIG.API_BASE || '') + '/api/translate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, names: map }),
    });
    if (!r.ok) {
      let msg = String(r.status);
      try { msg = (await r.json()).detail || msg; } catch (_) {}
      if (r.status === 503) { ready = false; reason = msg; }
      const err = new Error(msg); err.status = r.status; throw err;
    }
    ready = true;
    return r.json();
  }

  return { hasEnglish, words, nameToKorean, check, toKorean, isReady: () => ready, reason: () => reason };
})();
