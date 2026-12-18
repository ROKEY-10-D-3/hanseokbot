/*
 * hangul.js — 한글 관련 계산 (화면과 무관한 순수 함수만)
 *
 *  HS.hangul.romanize(text)       한글 → 글자별 로마자 발음 (국어의 로마자 표기법 기준, 글자 단위)
 *  HS.hangul.validate(text, ex, av)  로봇에 보내도 되는 글자인지 검사 (완성형 한글·공백·쓸 수 있는 글자·예외 글자·최대 칸 수)
 *  HS.hangul.detectName(text)     이름 입력이 한글인지 영어인지 판별
 *  HS.hangul.englishToHangul(s)   영어 이름 → 한글 (예외 사전 먼저, 없으면 외래어 표기법 규칙)
 *  HS.hangul.countChars(text)     공백을 뺀 글자 수 (= 로봇이 쓰는 글자 수, 진행률 기준)
 *  HS.hangul.maxCells()           한 장에 쓸 수 있는 최대 칸 수 (띄어쓰기 포함, paper.js 칸 수와 MAX_CHARS 중 작은 값)
 *
 * 영→한 변환은 철자만 보고 발음을 추정하는 규칙 기반이라 틀릴 수 있다.
 * 그래서 화면은 결과를 '수정 가능한 입력창'으로 보여준다. 자주 틀리는 이름은 name_dict.js에 추가한다.
 */
window.HS = window.HS || {};

HS.hangul = (function () {
  const SBASE = 0xac00, SLAST = 0xd7a3;

  /* ───────────── 1. 한글 → 로마자 (국어의 로마자 표기법) ───────────── */
  const RR_INI = ['g', 'kk', 'n', 'd', 'tt', 'r', 'm', 'b', 'pp', 's', 'ss', '', 'j', 'jj', 'ch', 'k', 't', 'p', 'h'];
  const RR_MED = ['a', 'ae', 'ya', 'yae', 'eo', 'e', 'yeo', 'ye', 'o', 'wa', 'wae', 'oe', 'yo', 'u', 'wo', 'we', 'wi', 'yu', 'eu', 'ui', 'i'];
  // 받침은 대표음으로 (ㄱㄲㅋ→k, ㄷㅅㅆㅈㅊㅌㅎ→t, ㅂㅍ→p ...)
  const RR_FIN = ['', 'k', 'k', 'k', 'n', 'n', 'n', 't', 'l', 'k', 'm', 'l', 'l', 'l', 'p', 'l', 'm', 'p', 'p', 't', 't', 'ng', 't', 't', 'k', 't', 'p', 't'];

  const isSyllable = (ch) => { const c = ch.charCodeAt(0); return c >= SBASE && c <= SLAST; };

  /** 완성형 한 글자를 [초성, 중성, 종성] 번호로 나눈다. */
  function decompose(ch) {
    const c = ch.charCodeAt(0) - SBASE;
    return [Math.floor(c / 588), Math.floor((c % 588) / 28), c % 28];
  }

  /**
   * 글자별 로마자 발음. 예: '마이클' → 'ma · i · keul', '행복' → 'haeng · bok'
   * 발음 변화(연음·자음동화)는 반영하지 않는다(글자 단위로 보여주는 용도). ㄹ+ㄹ만 'l'로 처리.
   */
  function romanize(text) {
    const words = String(text || '').trim().split(/\s+/).filter(Boolean);
    return words.map((w) => {
      const parts = [];
      let prevFin = 0;
      for (const ch of w) {
        if (!isSyllable(ch)) { parts.push(ch); prevFin = 0; continue; }
        const [i, m, f] = decompose(ch);
        let ini = RR_INI[i];
        if (i === 5 && prevFin === 8) ini = 'l';     // ㄹ받침 뒤 ㄹ → l (예: 날로 nal · lo)
        parts.push(ini + RR_MED[m] + RR_FIN[f]);
        prevFin = f;
      }
      return parts.join(' · ');
    }).join('   ');
  }

  /* ───────────── 2. 입력 검사 ───────────── */

  /** 공백을 뺀 글자 수 */
  const countChars = (text) => String(text || '').replace(/\s/g, '').length;

  /** 한 장 최대 칸 수: 종이·칸 크기로 계산한 값(paper.js)과 config.js MAX_CHARS 중 작은 값. 없으면 null */
  function maxCells() {
    const limits = [HS.paper && HS.paper.layout().max, HS.CONFIG.MAX_CHARS].filter((v) => v);
    return limits.length ? Math.min(...limits) : null;
  }

  /**
   * 로봇에 보내도 되는지 검사한다.
   * @param {string} text
   * @param {string[]} exceptionChars  막을 글자 (관리자 DB 예외 + 검사기 오류 글자 blocked_chars.json, app.js가 합침)
   * @param {Set<string>|null} available  로봇이 쓸 수 있는 글자 (static/available_chars.json). null이면 검사 안 함
   * @returns {{ok:boolean, bad:string[], msg:string, msgEn:string}}  bad = 미리보기에서 빨갛게 표시할 글자
   */
  function validate(text, exceptionChars = [], available = null) {
    const t = String(text || '');
    if (!t.trim()) return { ok: false, bad: [], msg: '글자를 입력해 주세요', msgEn: 'Please type something' };

    const notAllowed = [...new Set([...t].filter((ch) => !(isSyllable(ch) || ch === ' ')))];
    if (notAllowed.length) {
      return {
        ok: false, bad: notAllowed,
        msg: `쓸 수 없는 글자가 있어요: ${notAllowed.join(' ')} (완성된 한글과 띄어쓰기만 가능)`,
        msgEn: 'Only complete Korean letters and spaces are allowed',
      };
    }
    // 획 데이터(glyphData)에 없는 글자 + 막을 글자(관리자 예외·검사기 오류) → 같은 안내
    const ex = new Set(exceptionChars);
    const blocked = [...new Set([...t].filter((ch) => ch !== ' ' && (ex.has(ch) || (available && !available.has(ch)))))];
    if (blocked.length) {
      return {
        ok: false, bad: blocked,
        msg: `아직 쓸 수 없는 글자예요: ${blocked.join(' ')}`,
        msgEn: `Not available yet: ${blocked.join(' ')}`,
      };
    }
    // 금지어 (static/banned_words.json, app.js가 HS.data.banned에 둠). 띄어쓰기로 나눈 낱말이 똑같을 때만 → '시발점'은 통과
    const banned = new Set((HS.data && HS.data.banned) || []);
    const hit = [...new Set(t.split(' ').filter((w) => w && banned.has(w)))];
    if (hit.length) {
      return { ok: false, bad: [], msg: '쓸 수 없는 낱말이 있어요. 다른 말로 바꿔 주세요', msgEn: 'Please use different words' };
    }
    const max = maxCells();   // 띄어쓰기도 한 칸 (로봇이 그 칸을 비워 둠)
    if (max && [...t].length > max) {
      return { ok: false, bad: [], msg: `띄어쓰기 포함 최대 ${max}칸까지 쓸 수 있어요`, msgEn: `Up to ${max} characters including spaces` };
    }
    // 종이 배치 검사 (paper.js arrange = 로봇 paper_layout.arrange). 18칸 이하면 늘 통과하지만 칸 설정이 바뀔 때를 대비
    if (HS.paper && !HS.paper.arrange(t).ok) {
      return { ok: false, bad: [], msg: '종이 한 장에 들어가지 않아요. 글자를 줄여 주세요', msgEn: 'Too long for one sheet' };
    }
    return { ok: true, bad: [], msg: '', msgEn: '' };
  }

  /**
   * 이름 입력 종류 판별.
   * @returns {'empty'|'korean'|'english'|'mixed'|'invalid'}
   */
  function detectName(text) {
    const t = String(text || '');
    if (!t.trim()) return 'empty';
    if (/^[가-힣 ]+$/.test(t)) return 'korean';
    if (/^[A-Za-z ]+$/.test(t)) return 'english';
    if (/^[가-힣A-Za-z ]+$/.test(t)) return 'mixed';
    return 'invalid';
  }

  /* ───────────── 3. 영어 이름 → 한글 (외래어 표기법 기반 규칙) ─────────────
   * 단계: (1) 철자 → 발음 기호 토큰  (2) 토큰 → 한글 음절 조합
   * 토큰: {c:'k'} 자음 / {v:'a', long:true, g:'y'} 모음(g: 앞에 붙는 반모음 y·w)
   */
  const VOWELS = 'aeiou';
  const isV = (ch) => !!ch && VOWELS.includes(ch);

  /** (1) 영어 철자를 발음 토큰으로 나눈다. 완벽하지 않은 추정 규칙이다. */
  function spell2tokens(word) {
    let w = word.toLowerCase().replace(/[^a-z]/g, '');
    const out = [];
    const C = (c) => out.push({ c });
    const V = (v, long = false) => out.push({ v, long });

    // 어두 묵음: kn→n, wr→r, ps→s
    w = w.replace(/^kn/, 'n').replace(/^wr/, 'r').replace(/^ps/, 's');
    // 자주 쓰는 어미 (약하게 읽히는 끝음절)
    let tail = [];
    const tails = [
      [/son$/, [{ c: 's' }, { v: 'eu' }, { c: 'n' }]],   // Jason, Wilson → 슨
      [/ton$/, [{ c: 't' }, { v: 'eo' }, { c: 'n' }]],   // Clinton → 턴
      [/man$/, [{ c: 'm' }, { v: 'eo' }, { c: 'n' }]],   // Freeman → 먼
      [/ley$/, [{ c: 'l' }, { v: 'i', long: true }]],     // Ashley → 리
      [/tion$/, [{ c: 'sh' }, { v: 'eo' }, { c: 'n' }]],
    ];
    for (const [re, toks] of tails) {
      if (re.test(w) && w.length > 4) { w = w.replace(re, ''); tail = toks; break; }
    }

    let firstVowelDone = false;
    for (let i = 0; i < w.length;) {
      const s = w.slice(i);
      const ch = w[i], n1 = w[i + 1], n2 = w[i + 2];
      const atEnd = (k) => i + k >= w.length && tail.length === 0;   // 잘라낸 어미가 있으면 끝이 아님

      /* ── 모음 ── */
      if (isV(ch) || (ch === 'y' && i > 0 && !isV(n1))) {
        const first = !firstVowelDone;
        firstVowelDone = true;
        // r 앞 모음 (r은 소리 내지 않음): ar→a, er/ir/ur/ear→eo, or→o
        const rNext = (k) => w[i + k] === 'r' && !isV(w[i + k + 1]) && w[i + k + 1] !== 'r';
        if (s.startsWith('ear') && rNext(2)) { V('eo', true); i += 3; continue; }
        if (ch === 'a' && rNext(1)) { V('a', true); i += 2; continue; }
        if ('eiuy'.includes(ch) && rNext(1)) { V('eo', true); i += 2; continue; }
        if (ch === 'o' && rNext(1)) { V(!first && atEnd(2) ? 'eo' : 'o', true); i += 2; continue; }   // Victor → 빅터
        // 두 글자 모음
        const two = s.slice(0, 2);
        if (s.startsWith('eau')) { V('o', true); i += 3; continue; }
        if ((two === 'ay' || two === 'ey' || two === 'oy') && isV(n2)) { V(ch === 'a' ? 'a' : ch === 'e' ? 'e' : 'o'); i += 1; continue; } // Maya → 마야
        if (two === 'ee' || two === 'ea') { V('i', true); i += 2; continue; }
        if (two === 'ie' && atEnd(2)) { V('i', true); i += 2; continue; }
        if (two === 'ei') { V('i', true); i += 2; continue; }
        if (two === 'ey') { if (atEnd(2)) V('i', true); else { V('e', true); V('i', true); } i += 2; continue; }
        if (two === 'ai' || two === 'ay') { V('e', true); V('i', true); i += 2; continue; }
        if (two === 'oo' || two === 'ou' || two === 'ue' || two === 'eu' || two === 'ew') { V('u', true); i += 2; continue; }
        if (two === 'oa' || two === 'au' || two === 'aw' || two === 'oe') { V('o', true); i += 2; continue; }
        if (two === 'oi' || two === 'oy') { V('o', true); V('i', true); i += 2; continue; }
        if (two === 'ow') {
          if (atEnd(2)) V('o', true);
          else if (isV(n2)) { V('a'); out.push({ c: 'w' }); }
          else { V('a', true); V('u', true); }
          i += 2; continue;
        }
        // 매직 e: 모음 + 자음 하나 + 끝 e → 긴 소리 (Kate, Mike, Rose, Luke, Pete)
        if (!isV(n1) && n1 && n1 !== 'r' && n1 !== 'w' && n1 !== 'y' && n2 === 'e' && i + 3 === w.length) {
          if (ch === 'a') { V('e', true); V('i', true); }
          else if (ch === 'i' || ch === 'y') { V('a', true); V('i', true); }
          else if (ch === 'e') V('i', true);
          else if (ch === 'o') V('o', true);
          else if (ch === 'u') { if (i > 0 && !'jlrs'.includes(w[i - 1])) out.push({ c: 'y' }); V('u', true); }  // Duke → 듀크
          i += 1; continue;
        }
        // 끝 e는 소리 내지 않음 (자음 뒤)
        if (ch === 'e' && atEnd(1) && i > 0 && !isV(w[i - 1])) { i += 1; continue; }
        // 한 글자 모음
        if (ch === 'a') V(first && !atEnd(1) && w[i - 1] !== 'w' ? 'ae' : (!first && n1 === 'n' && atEnd(2)) ? 'eo' : 'a');   // Dylan → 딜런
        else if (ch === 'e') V('e');
        else if (ch === 'i' || ch === 'y') V('i', atEnd(1));
        else if (ch === 'o') V('o');
        else if (ch === 'u') {
          if (i > 0 && isV(w[i + 2]) && !isV(n1) && !'jlrs'.includes(w[i - 1])) { out.push({ c: 'y' }); V('u'); }  // Hugo → 휴고
          else V(i === 0 || 'jlr'.includes(w[i - 1]) || isV(w[i + 2]) ? 'u' : 'eo');
        }
        i += 1; continue;
      }

      /* ── 반모음 y, w ── */
      if (ch === 'y') { out.push({ c: 'y' }); i += 1; continue; }        // 모음 앞 y (Yuna)
      if (s.startsWith('wh')) { out.push({ c: 'w' }); i += 2; continue; }
      if (ch === 'w') { if (isV(n1)) out.push({ c: 'w' }); i += 1; continue; }

      /* ── 자음 ── */
      if (s.startsWith('tch')) { C('ch'); i += 3; continue; }
      if (s.startsWith('sch')) { C('sh'); i += 3; continue; }
      if (s.startsWith('chr')) { C('k'); i += 2; continue; }
      if (s.startsWith('ch')) { C('ch'); i += 2; continue; }
      if (s.startsWith('sh')) { C('sh'); i += 2; continue; }
      if (s.startsWith('ph')) { C('f'); i += 2; continue; }
      if (s.startsWith('th')) { C('th'); i += 2; continue; }
      if (s.startsWith('gh')) { if (i === 0) C('g'); i += 2; continue; }
      if (s.startsWith('ck')) { C('k'); i += 2; continue; }
      if (s.startsWith('dg')) { C('j'); i += 2; continue; }
      if (s.startsWith('qu')) { C('k'); out.push({ c: 'w' }); i += 2; continue; }
      if (s.startsWith('mb') && atEnd(2)) { C('m'); i += 2; continue; }
      if (s.startsWith('nk')) { C('ng'); C('k'); i += 2; continue; }                       // Frank → 프랭크
      if (s.startsWith('ng') && n2 && 'rlw'.includes(n2)) { C('ng'); C('g'); i += 2; continue; } // Ingrid → 잉그리드
      if (s.startsWith('ng') && !isV(n2)) { C('ng'); i += 2; continue; }
      if (s.startsWith('ng') && !'eiy'.includes(n2)) { C('ng'); C('g'); i += 2; continue; }   // Bingo → 빙고
      if (ch === 'x') { if (i === 0) C('z'); else { C('k'); C('s'); } i += 1; continue; }
      if (ch === 'c') { if (n1 === 'c' && 'eiy'.includes(n2)) { C('k'); C('s'); i += 2; continue; } C('eiy'.includes(n1) && n1 ? 's' : 'k'); i += n1 === 'c' || n1 === 'k' ? 2 : 1; continue; }
      if (ch === 'g') { C(n1 && 'ey'.includes(n1) ? 'j' : 'g'); i += n1 === 'g' ? 2 : 1; continue; }
      if (ch === 's' && n1 === 'e' && atEnd(2) && i > 0 && isV(w[i - 1])) { C('z'); i += 1; continue; } // Rose → 로즈
      if (ch === 'r' && i > 0 && !isV(n1) && n1 !== 'y') { i += 1; continue; }   // 모음 뒤 r 묵음
      // 같은 자음 두 개는 하나로 (ll, tt, nn ...)
      const map = { b: 'b', d: 'd', f: 'f', h: 'h', j: 'j', k: 'k', l: 'l', m: 'm', n: 'n', p: 'p', q: 'k', r: 'r', s: 's', t: 't', v: 'v', z: 'z' };
      if (map[ch]) { C(map[ch]); i += n1 === ch ? 2 : 1; continue; }
      i += 1;
    }
    return out.concat(tail);
  }

  // 한글 조합용 표
  const INI = { g: 0, n: 2, d: 3, r: 5, l: 5, m: 6, b: 7, s: 9, th: 9, sh: 9, '': 11, j: 12, z: 12, zh: 12, ch: 14, k: 15, t: 16, p: 17, f: 17, v: 7, h: 18, ng: 11 };
  const MED = { a: 0, ae: 1, eo: 4, e: 5, o: 8, u: 13, eu: 18, i: 20 };
  const MED_Y = { a: 2, ae: 3, eo: 6, e: 7, o: 12, u: 17, i: 20, eu: 17 };  // y + 모음 (야, 얘, 여, 예, 요, 유)
  const MED_W = { a: 9, ae: 10, eo: 14, e: 15, o: 14, u: 13, i: 16, eu: 13 }; // w + 모음 (와, 왜, 워, 웨, 위)
  const FIN = { '': 0, k: 1, n: 4, l: 8, m: 16, p: 17, t: 19, ng: 21 };
  // 받침이 될 수 없을 때 '으'를 붙여 따로 쓰는 자음 (sh, ch, j는 '이')
  const STANDALONE_I = { sh: true, ch: true, j: true, zh: true };

  const compose = (ini, med, fin = 0) => String.fromCharCode(SBASE + ini * 588 + med * 28 + fin);

  /** (2) 토큰을 한글 음절로 조합한다. */
  function tokens2hangul(toks) {
    const syl = [];        // {ini, med, fin}
    const used = new Array(toks.length).fill(false);
    const last = () => syl[syl.length - 1];

    for (let k = 0; k < toks.length; k++) {
      const t = toks[k];
      if (t.v) {
        // 앞 토큰이 반모음/자음이면 첫소리로 쓴다
        let glide = null, ini = '';
        let p = k - 1;
        if (p >= 0 && !used[p] && (toks[p].c === 'y' || toks[p].c === 'w')) { glide = toks[p].c; used[p] = true; p--; }
        if (p >= 0 && !used[p] && toks[p].c && toks[p].c !== 'y' && toks[p].c !== 'w' && toks[p].c !== 'ng') { ini = toks[p].c; used[p] = true; }
        if (ini === 'sh' && !glide && t.v !== 'i' && t.v !== 'eu') glide = 'y';   // 샤 셔 쇼 슈
        if ((ini === 'j' || ini === 'ch') && glide === 'y') glide = null;          // 자, 차 (쟈 ×)
        let med = glide === 'y' ? MED_Y[t.v] : glide === 'w' ? MED_W[t.v] : MED[t.v];
        // 모음 사이 l → 앞 음절에 ㄹ받침 (Ella 엘라, Julia 줄리아)
        if (ini === 'l' && k >= 2 && toks[k - 2] && (toks[k - 2].v || toks[k - 2].c === 'sh') && last() && last().fin === 0) last().fin = FIN.l;  // Ashley 애슐리
        syl.push({ ini: INI[ini], med, fin: 0 });
        continue;
      }
      if (used[k]) continue;
      const c = t.c;
      const next = toks[k + 1];
      if (next && next.v && c !== 'ng') continue;                 // 다음 모음의 첫소리로 쓰임
      // 자음 + y + 모음은 한 음절(휴, 듀), 자음 + w + 모음은 k만 한 음절(퀸)이고 나머지는 '으'를 붙여 따로(스위프트, 트윈)
      if (next && toks[k + 2] && toks[k + 2].v && c !== 'ng' && (next.c === 'y' || (next.c === 'w' && c === 'k'))) continue;
      if ((c === 'y' || c === 'w') && next && (next.v || (toks[k + 2] && toks[k + 2].v))) continue;
      const prevIsVowel = k > 0 && toks[k - 1].v && last() && last().fin === 0;
      const prevShort = prevIsVowel && !toks[k - 1].long;

      if (c === 'h' || c === 'r' || c === 'y' || c === 'w') { used[k] = true; continue; }  // 자음 앞·끝 h/r/w는 소리 없음
      if (prevIsVowel && (c === 'm' || c === 'n' || c === 'ng' || c === 'l')) { last().fin = FIN[c]; used[k] = true; continue; }
      // 짧은 모음 뒤 끝소리 p,t,k → 받침 (Jack 잭, Pat 팻) — 단, 뒤에 l r m n이 오면 '으'
      if (prevShort && (c === 'p' || c === 't' || c === 'k') && (!next || (next.c && !'l r m n'.split(' ').includes(next.c)))) {
        last().fin = FIN[c]; used[k] = true; continue;
      }
      if (c === 'ng') { syl.push({ ini: 11, med: MED.eu, fin: FIN.ng }); used[k] = true; continue; }
      // 나머지 자음은 '으'(sh/ch/j는 '이', 끝이 아닌 sh는 '슈')를 붙여 한 음절로
      let med = STANDALONE_I[c] ? MED.i : MED.eu;
      if (c === 'sh' && next) med = MED_Y.u;   // 끝이 아닌 sh → 슈 (Ashley 애슐리)
      syl.push({ ini: INI[c] ?? 11, med, fin: 0 });
      used[k] = true;
    }
    return syl.map((s) => compose(s.ini, s.med, s.fin)).join('');
  }

  /**
   * 영어 이름 → 한글. 띄어쓰기 단위(이름·성)로 따로 바꾼다.
   * 1) HS.NAME_DICT(name_dict.js 예외 사전)에 있으면 그 값을 쓴다.
   * 2) 없으면 외래어 표기법 규칙으로 추정한다.
   */
  function englishToHangul(text) {
    const dict = HS.NAME_DICT || {};
    return String(text || '').trim().split(/\s+/).filter(Boolean).map((word) => {
      const key = word.toLowerCase();
      if (dict[key]) return dict[key];
      return tokens2hangul(spell2tokens(key));
    }).join(' ');
  }

  return { isSyllable, romanize, validate, detectName, englishToHangul, countChars, maxCells, _spell2tokens: spell2tokens };
})();
