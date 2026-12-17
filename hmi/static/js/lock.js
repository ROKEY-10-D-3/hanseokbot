/*
 * lock.js — 점검 잠금 + 관리자 비밀번호 창
 *
 * 잠금(점검 중)
 *   - 사유: 붓펜 낙하 / rosbridge 끊김 / 작성 타임아웃 / 로봇 error / 작성 실패 / DB 서버 끊김
 *   - 화면 전체를 먹색으로 덮고 '잠시 점검 중입니다'와 사유를 보여준다. 뒤로가기 없음, 비밀번호로만 통과.
 *   - 잠금 상태는 localStorage와 DB(/api/lock) 두 곳에 저장 → 새로고침·브라우저 재시작에도 유지.
 *   - 비밀번호가 맞으면 관리자 페이지로 간다. 잠금 '해제'는 관리자가 '사용자 모드 복귀'를 누를 때 한다.
 *   - 대기 중에 통신만 끊기거나 로봇 노드가 꺼진 잠금(network·robot_silent, AUTO_DETAILS)은 다시 연결되고 로봇 '대기'가 3초 이어지면 자동으로 푼다
 *     (12/16 사용자 결정, 요청서 2-3에서 바꿈). 쓰는 중·보내는 순간·관리자 동작 중에 끊긴 것과 나머지 사유는 자동으로 풀지 않는다.
 *   - PyQt 관리자 '복구 > 관람객 화면 잠금 풀기'로 서버(DB) 잠금이 풀리면, 잠긴 동안 3초마다 서버를 확인해 화면도 푼다
 *     (12/15 QA: 전에는 서버만 풀리고 관람객 화면은 계속 잠겨 있었음). 서버에 아직 안 올라간 잠금(synced=false)은 건드리지 않음.
 *
 * 평상시 관리자 창 (톱니바퀴)
 *   - '관리자 전용 / Staff only' + '← 뒤로 · Back' 버튼, 30초 동안 입력이 없으면 자동으로 닫힘.
 */
window.HS = window.HS || {};

HS.lock = (function () {
  const { $ } = HS.ui;
  const LS_KEY = 'hanseokbot.lock';

  // 잠금 사유 코드 → 화면 문구 (사용자에게 한국어+영어로 보여줌)
  const REASONS = {
    pen_drop:     { ko: '붓펜 낙하',             en: 'Brush pen dropped' },
    network:      { ko: '로봇 통신 끊김 (rosbridge)', en: 'Robot connection lost' },
    timeout:      { ko: '작성 시간 초과',         en: 'Writing timed out' },
    result_unknown: { ko: '결과 미확인', en: 'Completion not confirmed' },
    robot_error:  { ko: '로봇 오류',             en: 'Robot error' },
    robot_silent: { ko: '로봇 응답 없음',         en: 'Robot not responding' },
    write_failed: { ko: '작성 실패',             en: 'Writing failed' },
    server:       { ko: 'DB 서버 연결 끊김',      en: 'Server connection lost' },
  };
  // 자동으로 풀어도 되는 통신 끊김의 detail (대기 중에만 이 문구로 잠근다 → app.js lockNetwork)
  const AUTO_DETAILS = ['rosbridge 연결 끊김', '시작 후 rosbridge 연결 실패', '대기 중 로봇 상태 수신 없음'];
  const autoReleasable = () => state.locked && ['network', 'robot_silent'].includes(state.reason) && AUTO_DETAILS.includes(state.detail) && !state.hold;
  const reasonText = (code) => REASONS[code] || { ko: code, en: '' };

  let state = { locked: false, reason: '', detail: '', since: null, synced: true };
  const listeners = [];
  let pinTimer = null;

  /* ───────── 상태 저장·불러오기 ───────── */
  function saveLocal() { localStorage.setItem(LS_KEY, JSON.stringify(state)); }
  function loadLocal() {
    try { return JSON.parse(localStorage.getItem(LS_KEY)) || null; } catch (_) { return null; }
  }

  /** 시작할 때: localStorage와 DB 중 하나라도 잠겨 있으면 잠금 상태로 시작한다. */
  async function init() {
    const local = loadLocal();
    if (local && local.locked) state = { ...local };
    try {
      const remote = await HS.api.getLock();
      if (remote.locked) {
        const hold = !!(local && local.hold && local.since === remote.since);
        state = { locked: true, reason: remote.reason, detail: remote.detail, since: remote.since, synced: true, hold };
      } else if (state.locked && state.synced) {
        state = { locked: false, reason: '', detail: '', since: null, synced: true };   // 서버에서 이미 풀린 예전 잠금 (12/16)
      } else if (state.locked) {
        await syncToServer();          // 로컬에만 있던 잠금(서버 꺼져 있을 때 생긴 것)을 DB에 올림
      }
    } catch (_) { /* 서버가 꺼져 있으면 app.js가 server 잠금을 건다 */ }
    saveLocal();
    bindModals();
    setInterval(pollRemote, REMOTE_POLL_MS);
  }

  /** 잠긴 동안: 관리자가 PyQt에서 잠금을 풀었는지(서버 잠금 없음) 확인해서 화면도 푼다. 연결 복구로 자동 해제하는 것은 아님. */
  const REMOTE_POLL_MS = 3000;
  async function pollRemote() {
    if (!state.locked || !state.synced) return;
    let remote;
    try { remote = await HS.api.getLock(); } catch (_) { return; }   // 서버 꺼짐: 그대로 잠금
    if (remote.locked || !state.locked || !state.synced) return;
    state = { locked: false, reason: '', detail: '', since: null, synced: true };
    saveLocal();
    console.warn('[lock] 관리자(PyQt)가 잠금을 풀었음');
    refreshOverlay();
    if (HS.app.mode() === 'user') {
      HS.app.go('home');
      HS.ui.toast('점검이 끝났어요 · Ready again');
    }
  }

  /** 서버가 꺼져 있던 동안 생긴 잠금을 DB 오류 기록에 남긴다. */
  let syncing = null;                        // 보내는 중이면 같이 기다림 (두 번 보내면 해제 뒤에 다시 잠길 수 있음)
  function syncToServer() {
    if (!state.locked || state.synced) return Promise.resolve();
    if (!syncing) {
      const target = state;
      syncing = HS.api.setLock(target.reason, target.detail, target.since)
        .then(() => { target.synced = true; if (state === target) saveLocal(); })
        .catch(() => {})
        .finally(() => { syncing = null; });
    }
    return syncing;
  }

  /**
   * 잠금을 건다. 이미 잠겨 있으면 무시(첫 사유 유지).
   * @param {string} reason  REASONS의 코드
   * @param {string} detail  추가 설명 (기록용)
   */
  function lock(reason, detail = '') {
    if (state.locked) {
      // 통신 끊김으로 잠긴 동안 로봇 쪽 문제가 새로 생기면 자동으로 풀지 않는다 (서버 꺼짐·응답 없음은 껐다 켤 때 같이 생김)
      if (!['network', 'server', 'robot_silent'].includes(reason) && !state.hold) { state.hold = true; saveLocal(); refreshOverlay(); }
      return;
    }
    state = { locked: true, reason, detail, since: HS.ui.nowStr(), synced: false };
    saveLocal();
    console.warn('[lock] 잠금:', reason, detail);
    syncToServer();
    listeners.forEach((fn) => fn(state));
    refreshOverlay();
  }

  /** 관리자가 '사용자 모드 복귀'를 누를 때 호출: 잠금을 풀고 DB에 해제 시각을 남긴다. */
  async function release() {
    if (!state.locked) return true;
    try { await HS.api.releaseLock(); } catch (_) { return false; }   // DB에 못 남기면 잠금 유지
    state = { locked: false, reason: '', detail: '', since: null, synced: true };
    saveLocal();
    refreshOverlay();
    return true;
  }

  /** 다시 연결된 뒤 app.js가 부름: 자동으로 풀 수 있는 잠금이면 풀고 첫 화면으로. */
  let releasing = false;
  async function autoRelease() {
    if (releasing || !autoReleasable() || HS.app.mode() !== 'user') return;
    releasing = true;
    try {
      await syncToServer();                  // 서버가 꺼져 있던 동안 생긴 잠금도 오류 기록에 남긴 뒤 푼다
      if (!state.synced || !autoReleasable() || !(await release())) return;
      console.info('[lock] 다시 연결되어 자동으로 풀림');
      HS.app.go('home');
      HS.ui.toast('로봇과 다시 연결됐어요 · Reconnected');
    } finally { releasing = false; }
  }

  /**
   * 켜는 중·껐다 켠 직후에는 '끊김' 대신 '준비 중'으로 보인다 (12/16). 막는 것은 똑같고 글만 다르다.
   * 저절로 풀리는 잠금(autoReleasable)이 STARTING_MS 넘게 안 풀리면 그때 원래 '점검 중 · 통신 끊김'으로 바꾼다.
   */
  const STARTING_MS = 90000;
  let shownAt = null, lookTimer = null;
  function paintLook() {
    clearTimeout(lookTimer);
    if (!state.locked) { shownAt = null; return; }
    shownAt = shownAt ?? Date.now();
    const left = shownAt + STARTING_MS - Date.now();
    const wait = autoReleasable() && left > 0;
    $('#lockIcon').textContent = wait ? '⏳' : '⚠';
    $('#lockTitle').textContent = wait ? '로봇을 준비하고 있어요' : '잠시 점검 중입니다';
    $('#lockSub').textContent = wait ? 'Getting the robot ready · Please wait a moment' : 'Under maintenance · Please call a staff member';
    $('#lockReason').hidden = $('#lockReasonEn').hidden = wait;
    $('#lockAuto').textContent = wait ? '준비가 끝나면 저절로 시작돼요 (보통 1분 안) · Starts automatically' : '다시 연결되면 자동으로 닫혀요 · Closes when reconnected';
    $('#lockCard').classList[wait ? 'add' : 'remove']('starting');
    if (wait) lookTimer = setTimeout(paintLook, left + 50);
  }

  /** 지금 화면 모드에 맞게 잠금 창을 보이거나 숨긴다 (관리자 화면에서는 숨김). */
  function refreshOverlay() {
    const show = state.locked && HS.app.mode() === 'user';
    const m = $('#lockModal');
    paintLook();
    if (show) {
      const r = reasonText(state.reason);
      $('#lockReason').textContent = `사유: ${r.ko}`;
      $('#lockReasonEn').textContent = r.en ? `Reason: ${r.en}` : '';
      $('#lockMsg').textContent = '';
      $('#lockAuto').hidden = !autoReleasable();
      $('#lockPw').value = '';
      closePin();
    }
    m.hidden = !show;
    if (show) setTimeout(() => $('#lockPw').focus(), 50);
  }

  /* ───────── 한글 자판으로 친 비밀번호 되돌리기 ─────────
   * 비밀번호 칸은 Chrome 비밀번호 관리자를 피하려고 type="text"라서 한글 입력기가 켜질 수 있다.
   * 한/영 상태로 'admin'을 치면 'ㅁ으ㅑㅜ'처럼 들어오므로, 두벌식 자판 위치대로 영문으로 되돌려 비교한다.
   */
  const KEY = {
    ㄱ: 'r', ㄲ: 'R', ㄴ: 's', ㄷ: 'e', ㄸ: 'E', ㄹ: 'f', ㅁ: 'a', ㅂ: 'q', ㅃ: 'Q', ㅅ: 't', ㅆ: 'T', ㅇ: 'd', ㅈ: 'w', ㅉ: 'W',
    ㅊ: 'c', ㅋ: 'z', ㅌ: 'x', ㅍ: 'v', ㅎ: 'g', ㅏ: 'k', ㅐ: 'o', ㅑ: 'i', ㅒ: 'O', ㅓ: 'j', ㅔ: 'p', ㅕ: 'u', ㅖ: 'P',
    ㅗ: 'h', ㅘ: 'hk', ㅙ: 'ho', ㅚ: 'hl', ㅛ: 'y', ㅜ: 'n', ㅝ: 'nj', ㅞ: 'np', ㅟ: 'nl', ㅠ: 'b', ㅡ: 'm', ㅢ: 'ml', ㅣ: 'l',
    ㄳ: 'rt', ㄵ: 'sw', ㄶ: 'sg', ㄺ: 'fr', ㄻ: 'fa', ㄼ: 'fq', ㄽ: 'ft', ㄾ: 'fx', ㄿ: 'fv', ㅀ: 'fg', ㅄ: 'qt',
  };
  const CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ';
  const JUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ';
  const JONG = ['', 'ㄱ', 'ㄲ', 'ㄳ', 'ㄴ', 'ㄵ', 'ㄶ', 'ㄷ', 'ㄹ', 'ㄺ', 'ㄻ', 'ㄼ', 'ㄽ', 'ㄾ', 'ㄿ', 'ㅀ', 'ㅁ', 'ㅂ', 'ㅄ', 'ㅅ', 'ㅆ', 'ㅇ', 'ㅈ', 'ㅊ', 'ㅋ', 'ㅌ', 'ㅍ', 'ㅎ'];
  const hasHangul = (s) => /[ㄱ-ㅣ가-힣]/.test(s);
  function hangulToKeys(s) {
    return [...s].map((ch) => {
      const c = ch.charCodeAt(0) - 0xac00;
      if (c >= 0 && c <= 11171) {
        return KEY[CHO[Math.floor(c / 588)]] + KEY[JUNG[Math.floor((c % 588) / 28)]] + (KEY[JONG[c % 28]] || '');
      }
      return KEY[ch] || ch;
    }).join('');
  }

  /* ───────── 관리자 비밀번호 창 (톱니바퀴) ───────── */
  function openPin() {
    if (state.locked) return;                // 잠금 중에는 잠금 창이 대신 뜸
    $('#pinModal').hidden = false;
    $('#pinPw').value = '';
    $('#pinMsg').textContent = '';
    setTimeout(() => $('#pinPw').focus(), 50);
    restartPinTimer();
  }
  function closePin() {
    $('#pinModal').hidden = true;
    clearTimeout(pinTimer);
  }
  function restartPinTimer() {
    clearTimeout(pinTimer);
    pinTimer = setTimeout(closePin, HS.CONFIG.ADMIN_MODAL_CLOSE_MS);   // 30초 무입력 → 자동 닫힘
  }
  const isPinOpen = () => !$('#pinModal').hidden;
  const isLockShown = () => !$('#lockModal').hidden;

  /** 비밀번호 확인. 맞으면 관리자 화면으로. */
  function tryPassword(inputSel, msgSel, cardSel) {
    const pw = $(inputSel).value;
    if (pw === HS.CONFIG.ADMIN_PASSWORD || hangulToKeys(pw) === HS.CONFIG.ADMIN_PASSWORD) {
      closePin();
      $('#lockModal').hidden = true;
      HS.app.enterAdmin();
      return true;
    }
    $(msgSel).textContent = '비밀번호가 맞지 않습니다 · Wrong password';
    $(inputSel).value = '';
    const card = $(cardSel);
    card.classList.remove('shake'); void card.offsetWidth; card.classList.add('shake');
    return false;
  }

  function bindModals() {
    $('#gearBtn').addEventListener('click', openPin);
    $('#pinBack').addEventListener('click', closePin);
    $('#pinOk').addEventListener('click', () => tryPassword('#pinPw', '#pinMsg', '#pinCard'));
    $('#pinPw').addEventListener('input', restartPinTimer);
    // 한글이 들어오면 안내 (비밀번호는 가려져 있어서 입력기가 한글인지 모르기 쉬움)
    [['#pinPw', '#pinMsg'], ['#lockPw', '#lockMsg']].forEach(([inp, msg]) => {
      $(inp).addEventListener('input', () => {
        $(msg).textContent = hasHangul($(inp).value) ? '한글로 입력되고 있어요. 한/영 키를 눌러 주세요 · Switch to English input' : '';
      });
    });
    $('#pinPw').addEventListener('keydown', (e) => {
      restartPinTimer();
      if (e.key === 'Enter') tryPassword('#pinPw', '#pinMsg', '#pinCard');
      if (e.key === 'Escape') closePin();
      e.stopPropagation();
    });
    $('#lockOk').addEventListener('click', () => tryPassword('#lockPw', '#lockMsg', '#lockCard'));
    $('#lockPw').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') tryPassword('#lockPw', '#lockMsg', '#lockCard');
      e.stopPropagation();                   // 잠금 중에는 Esc 등 다른 단축키 막기
    });
  }

  return {
    init, lock, release, autoReleasable, autoRelease, refreshOverlay, syncToServer, reasonText,
    onLock: (fn) => listeners.push(fn),
    isLocked: () => state.locked,
    state: () => ({ ...state }),
    isPinOpen, isLockShown, openPin, closePin,
  };
})();
