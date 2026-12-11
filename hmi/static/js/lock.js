/*
 * lock.js — 점검 잠금 + 관리자 비밀번호 창
 *
 * 잠금(점검 중)
 *   - 사유: 붓펜 낙하 / rosbridge 끊김 / 작성 타임아웃 / 로봇 error / 작성 실패 / DB 서버 끊김
 *   - 화면 전체를 먹색으로 덮고 '잠시 점검 중입니다'와 사유를 보여준다. 뒤로가기 없음, 비밀번호로만 통과.
 *   - 잠금 상태는 localStorage와 DB(/api/lock) 두 곳에 저장 → 새로고침·브라우저 재시작에도 유지.
 *   - 비밀번호가 맞으면 관리자 페이지로 간다. 잠금 '해제'는 관리자가 '사용자 모드 복귀'를 누를 때 한다.
 *   - 연결이 돌아와도 자동으로 풀지 않는다(요청서 2-3).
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
    robot_error:  { ko: '로봇 오류',             en: 'Robot error' },
    write_failed: { ko: '작성 실패',             en: 'Writing failed' },
    server:       { ko: 'DB 서버 연결 끊김',      en: 'Server connection lost' },
  };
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
    if (local && local.locked) state = local;
    try {
      const remote = await HS.api.getLock();
      if (remote.locked) {
        state = { locked: true, reason: remote.reason, detail: remote.detail, since: remote.since, synced: true };
      } else if (state.locked) {
        await syncToServer();          // 로컬에만 있던 잠금(서버 꺼져 있을 때 생긴 것)을 DB에 올림
      }
    } catch (_) { /* 서버가 꺼져 있으면 app.js가 server 잠금을 건다 */ }
    saveLocal();
    bindModals();
  }

  /** 서버가 꺼져 있던 동안 생긴 잠금을 DB 오류 기록에 남긴다. */
  async function syncToServer() {
    if (!state.locked || state.synced) return;
    try {
      await HS.api.setLock(state.reason, state.detail, state.since);
      state.synced = true;
      saveLocal();
    } catch (_) {}
  }

  /**
   * 잠금을 건다. 이미 잠겨 있으면 무시(첫 사유 유지).
   * @param {string} reason  REASONS의 코드
   * @param {string} detail  추가 설명 (기록용)
   */
  function lock(reason, detail = '') {
    if (state.locked) return;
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

  /** 지금 화면 모드에 맞게 잠금 창을 보이거나 숨긴다 (관리자 화면에서는 숨김). */
  function refreshOverlay() {
    const show = state.locked && HS.app.mode() === 'user';
    const m = $('#lockModal');
    if (show) {
      const r = reasonText(state.reason);
      $('#lockReason').textContent = `사유: ${r.ko}`;
      $('#lockReasonEn').textContent = r.en ? `Reason: ${r.en}` : '';
      $('#lockMsg').textContent = '';
      $('#lockPw').value = '';
      closePin();
    }
    m.hidden = !show;
    if (show) setTimeout(() => $('#lockPw').focus(), 50);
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
    if (pw === HS.CONFIG.ADMIN_PASSWORD) {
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
    init, lock, release, refreshOverlay, syncToServer, reasonText,
    onLock: (fn) => listeners.push(fn),
    isLocked: () => state.locked,
    state: () => ({ ...state }),
    isPinOpen, isLockShown, openPin, closePin,
  };
})();
