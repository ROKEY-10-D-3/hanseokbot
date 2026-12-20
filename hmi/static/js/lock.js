/*
 * lock.js — 점검 잠금 + 관리자 비밀번호 창
 *
 * 잠금(점검 중)
 *   - 사유: 붓펜 낙하 / rosbridge 끊김 / 작성 타임아웃 / 로봇 error / 작성 실패 / DB 서버 끊김
 *   - 화면 전체를 먹색으로 덮고 '잠시 점검 중입니다'와 사유를 보여준다. 뒤로가기 없음, 비밀번호로만 통과.
 *   - 잠금 상태는 localStorage와 DB(/api/lock) 두 곳에 저장 → 새로고침·브라우저 재시작에도 유지.
 *   - 비밀번호가 맞으면 관리자 창(PyQt)이 뜬다. 잠금 '해제'는 관리자 창을 닫아 첫 화면으로 돌아올 때 한다 (app.js exitAdmin).
 *   - 대기 중에 통신만 끊기거나 로봇 노드가 꺼진 잠금(network·robot_silent, AUTO_DETAILS)은 다시 연결되고 로봇 '대기'가 3초 이어지면 자동으로 푼다
 *     (12/16 사용자 결정, 요청서 2-3에서 바꿈). 쓰는 중·보내는 순간·관리자 동작 중에 끊긴 것과 나머지 사유는 자동으로 풀지 않는다.
 *   - 관리자 창 '운영' 화면의 '관람객 화면 잠금 풀기'로 서버(DB) 잠금이 풀리면, 잠긴 동안 3초마다 서버를 확인해 화면도 푼다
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
  // 같은 글자가 hmi/labels.py에도 있다 (관리자 창·CSV). 관람객이 보는 글이라 rosbridge·DB 같은 말은 쓰지 않는다
  const REASONS = {
    pen_drop:        { ko: '붓펜 낙하',             en: 'Brush pen dropped' },
    network:         { ko: '로봇 통신 끊김',         en: 'Robot connection lost' },
    timeout:         { ko: '작성 시간 초과',         en: 'Writing timed out' },
    result_unknown:  { ko: '결과 미확인',            en: 'Completion not confirmed' },
    robot_error:     { ko: '로봇 오류',             en: 'Robot error' },
    estop:           { ko: '비상정지 버튼이 눌림',   en: 'Emergency stop pressed' },
    admin_stop:      { ko: '관리자가 정지함',        en: 'Stopped by staff' },
    pendant_control: { ko: '펜던트로 조작 중',       en: 'Staff is operating the robot' },
    robot_silent:    { ko: '로봇 응답 없음',         en: 'Robot not responding' },
    write_failed:    { ko: '작성 실패',             en: 'Writing failed' },
    server:          { ko: '서버 연결 끊김',         en: 'Server connection lost' },
  };
  /** 로봇 노드 오류 문구('E16 …') → 잠금 사유 코드 (번호 뜻: docs/FSM_DESIGN.md 3절) */
  const robotReason = (err) => ({ E16: 'estop', E17: 'admin_stop', E19: 'pendant_control' }[String(err || '').split(' ')[0]] || 'robot_error');
  // 자동으로 풀어도 되는 통신 끊김의 detail (대기 중에만 이 문구로 잠근다 → app.js lockNetwork)
  const AUTO_DETAILS = ['rosbridge 연결 끊김', '시작 후 rosbridge 연결 실패', '대기 중 로봇 상태 수신 없음'];
  const autoReleasable = () => state.locked && ['network', 'robot_silent'].includes(state.reason) && AUTO_DETAILS.includes(state.detail) && !state.hold;
  /* ── 상황별 사유 (12/17 사용자): 잠금 창에 무슨 일인지(why)와 직원이 할 일(todo)을 보인다 ──
   * 로봇 노드 오류는 번호(E1…, docs/FSM_DESIGN.md 3절)로, 나머지는 사유 코드로 고른다. 단추 이름은 관리자 창 '운영' 화면 그대로. */
  const FAULTS = {
    E1: ['붓펜을 제대로 잡지 못함', 'Could not grip the brush pen', '거치대에 붓펜이 똑바로 꽂혔는지 본 뒤 → 홈 이동'],
    E2: ['거치대에 붓펜이 없음', 'No brush pen in the holder', '거치대에 붓펜을 꽂은 뒤 → 홈 이동'],
    E3: ['로봇 제어기와 통신이 끊김', 'Lost contact with the robot controller', '랜선과 제어기 전원 확인 → 로봇 다시 연결 → (서보가 꺼졌으면) 서보 켜기 → 홈 이동'],
    E4: ['로봇이 무언가에 닿아 스스로 멈춤 (보호정지)', 'The robot stopped itself for safety', '닿은 것을 치우고 → 켜져 있는 해제 단추 → 위로 올리기 → 홈 이동'],
    E5: ['붓을 너무 세게 눌러 멈춤', 'The brush was pressed too hard', '위로 올리기 → 홈 이동. 종이가 떴는지, 0점이 맞는지 확인'],
    E6: ['붓펜이 손에서 빠짐', 'The brush pen slipped out', '붓펜을 거치대에 꽂은 뒤 → 펜 들기'],
    E7: ['붓펜을 거치대에 꽂지 못함', 'Could not put the brush pen back', '뚜껑과 거치대 확인 → 홈 이동 → 펜 꽂기. 작품은 다 쓴 상태일 수 있음'],
    E9: ['로봇이 정해진 자리로 움직이지 못함', 'The robot could not complete a move', '붓이 종이에 닿아 있으면 위로 올리기 → 홈 이동'],
    E11: ['로봇 설정값이 없거나 맞지 않음', 'Robot settings are missing or do not match', '아래 기록의 파일·설정을 확인한 뒤 → 로봇 다시 연결 → 홈 이동'],
    E14: ['붓펜이 어디 있는지 알 수 없음', 'The robot does not know where the brush pen is', '붓펜이 거치대에 있으면 → 펜 들기, 로봇이 쥐고 있으면 → 그리퍼 닫기'],
    E16: ['비상정지 버튼이 눌림', 'Emergency stop pressed', '눌린 비상정지 버튼을 직접 푼 뒤 → 서보 켜기 → 홈 이동'],
    E17: ['관리자가 정지함', 'Stopped by staff', '붓이 종이에 닿아 있으면 위로 올리기 → 홈 이동'],
    E19: ['펜던트가 로봇을 조작하고 있음', 'The robot is being controlled from the pendant', '펜던트 조작을 끝낸 뒤 → 제어권 가져오기 → 홈 이동'],
  };
  const SERVO_OFF = ['로봇 서보가 꺼짐', 'Robot motors are off', '주위가 안전한지 본 뒤 → 서보 켜기 → 홈 이동'];
  const SITUATIONS = {
    pen_drop: FAULTS.E6,
    network: ['로봇 프로그램과 연결이 끊김', 'Lost connection to the robot program', '조금 기다려도 그대로면 프로그램을 껐다 켜기'],
    robot_silent: ['로봇 프로그램이 상태를 보내지 않음', 'The robot program is not responding', '조금 기다려도 그대로면 프로그램을 껐다 켜기'],
    timeout: ['정해진 시간 안에 끝나지 않음', 'It took longer than expected', '로봇이 아직 움직이는지 확인. 멈췄으면 홈 이동'],
    result_unknown: ['로봇은 쉬고 있는데 끝났다는 신호를 못 받음', 'The robot is idle but never reported finishing', '작품이 다 됐는지, 붓펜 횟수가 맞는지 확인'],
    write_failed: ['쓰다가 멈췄지만 로봇이 이유를 보내지 않음', 'Writing stopped without a reported cause', "'기록·진단' 화면에서 직전 오류 확인 → 홈 이동"],
    robot_error: ['로봇이 오류 상태지만 이유를 보내지 않음', 'The robot reported an error without a cause', "'운영' 화면의 로봇 상태와 알람 확인 → 홈 이동"],
    server: ['기록을 저장하는 서버가 응답하지 않음', 'The record server is not responding', '프로그램을 껐다 켜기'],
  };
  /** 잠금 사유 + 자세한 기록 → { why, en, todo }. 동작 중에 끊긴 것은 저절로 풀리지 않으므로 종이·붓 확인을 덧붙인다. */
  function explain(reason, detail = '') {
    const code = (/^E\d+/.exec(detail) || [''])[0];
    const servo = code === 'E4' && /SAFE_OFF/.test(detail);
    const byReason = { estop: FAULTS.E16, admin_stop: FAULTS.E17, pendant_control: FAULTS.E19 }[reason] || SITUATIONS[reason];
    const [why, en, todo] = (servo ? SERVO_OFF : FAULTS[code]) || byReason || [reasonText(reason).ko, reasonText(reason).en, ''];
    const working = /^동작 중/.test(detail);
    return { why: working ? `쓰는 중에 ${why}` : why, en, todo: working ? `붓이 종이에 닿아 있는지 먼저 확인. ${todo}` : todo };
  }

  /** 로봇이 움직이기 전에 거절한 이유(/write_rejected) → 관람객 안내 [한국어, 영어] */
  const REJECTS = [
    [/^칸 초과/, '글자가 너무 길어요. 조금 줄여 주세요', 'Too long. Please shorten the text'],
    [/^빈 문구/, '글자가 비어 있어요. 글자를 넣어 주세요', 'Please enter some text'],
    [/^쓸 수 없는 문자/, '한글과 띄어쓰기만 쓸 수 있어요', 'Only Hangul and spaces can be written'],
    [/^글자 데이터 없음/, '아직 쓸 수 없는 글자가 있어요. 다른 글자로 해 주세요', 'Some letters are not supported yet. Please try others'],
    [/^여백 침범/, '글자가 종이 여백을 벗어나요. 다른 문구로 해 주세요', 'It does not fit on the paper. Please try other text'],
    [/^초상화/, '이 그림은 그릴 수 없어요. 사진을 다시 찍어 주세요', 'This portrait cannot be drawn. Please take another photo'],
    [/^관리자 동작 중/, '직원이 로봇을 점검하고 있어요. 잠시 후 다시 해 주세요', 'Staff is using the robot. Please try again shortly'],
    [/ 상태$/, '로봇이 아직 준비되지 않았어요. 잠시 후 다시 해 주세요', 'The robot is not ready yet. Please try again shortly'],
  ];
  const rejectText = (why) => {
    const r = REJECTS.find(([re]) => re.test(String(why || '')));
    return r ? `${r[1]} · ${r[2]}` : '이 문구는 지금 쓸 수 없어요. 다른 문구로 해 주세요 · This text can\'t be written now, please try another';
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
    if (local && local.locked) state = { ...local };
    try {
      const remote = await HS.api.getLock();
      if (remote.locked) {
        const hold = !!(local && local.hold && local.since === remote.since);
        const more = local && local.since === remote.since ? local.more : undefined;
        state = { locked: true, reason: remote.reason, detail: remote.detail, since: remote.since, synced: true, hold, more };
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
      HS.app.land();                       // 쓰던 작업이 끊겼으면 다시 붙거나 '다시 하기 / 처음으로' (app.js)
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
      if (!['network', 'server', 'robot_silent'].includes(reason) && !state.hold) {
        state.hold = true;
        if (reason !== state.reason) state.more = { reason, detail };      // 잠긴 뒤 새로 생긴 문제도 창에 보인다
        saveLocal(); refreshOverlay();
      }
      return;
    }
    state = { locked: true, reason, detail, since: HS.ui.nowStr(), synced: false };
    saveLocal();
    console.warn('[lock] 잠금:', reason, detail);
    syncToServer();
    listeners.forEach((fn) => fn(state));
    refreshOverlay();
  }

  /** 관리자 창을 닫고 첫 화면으로 돌아올 때 호출: 잠금을 풀고 DB에 해제 시각을 남긴다. */
  async function release() {
    if (!state.locked) return true;
    try { await HS.api.releaseLock(); } catch (_) { return false; }   // DB에 못 남기면 잠금 유지
    state = { locked: false, reason: '', detail: '', since: null, synced: true };
    saveLocal();
    refreshOverlay();
    return true;
  }

  /** 다시 연결된 뒤 app.js가 부름: 자동으로 풀 수 있는 잠금이면 풀고 첫 화면으로 (app.js land). */
  let releasing = false;
  async function autoRelease() {
    if (releasing || !autoReleasable() || HS.app.mode() !== 'user') return;
    releasing = true;
    try {
      await syncToServer();                  // 서버가 꺼져 있던 동안 생긴 잠금도 오류 기록에 남긴 뒤 푼다
      if (!state.synced || !autoReleasable() || !(await release())) return;
      console.info('[lock] 다시 연결되어 자동으로 풀림');
      HS.app.land();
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
    $('#lockReason').hidden = $('#lockReasonEn').hidden = $('#lockTodo').hidden = $('#lockLog').hidden = wait;
    $('#lockWait').hidden = !wait;
    $('#lockWait').textContent = wait ? (state.reason === 'network' ? '지금: 로봇 프로그램과 연결하는 중 · Connecting to the robot' : '지금: 로봇이 준비됐다는 신호를 기다리는 중 · Waiting for the robot') : '';
    $('#lockAuto').textContent = wait ? '준비가 끝나면 저절로 시작돼요 (보통 1분 안) · Starts automatically' : '다시 연결되면 자동으로 닫혀요 · Closes when reconnected';
    $('#lockCard').classList[wait ? 'add' : 'remove']('starting');
    if (wait) lookTimer = setTimeout(paintLook, left + 50);
  }

  /** 지금 화면 모드에 맞게 잠금 창을 보이거나 숨긴다 (관리자 창이 켜진 동안에는 admin.js 가림이 대신함). */
  function refreshOverlay() {
    const show = state.locked && HS.app.mode() === 'user';
    const m = $('#lockModal');
    paintLook();
    if (show) {
      const r = explain(state.reason, state.detail);
      const m2 = state.more && explain(state.more.reason, state.more.detail);
      $('#lockReason').textContent = `사유: ${r.why}${m2 ? ` / 이어서 ${m2.why}` : ''}`;
      $('#lockReasonEn').textContent = r.en ? `Reason: ${r.en}${m2 ? ` / then: ${m2.en}` : ''}` : '';
      const todo = (m2 || r).todo;
      $('#lockTodo').textContent = todo ? `직원이 할 일 (관리자 창): ${todo}` : '';
      $('#lockLog').textContent = ['기록', state.since, state.detail, state.more && state.more.detail].filter(Boolean).join(' · ');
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

  /** 비밀번호 확인. 맞으면 관리자 창을 켠다. */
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
    // 비밀번호 칸만 예외: admin 치고 Enter = 확인 (12/18 사용자. 다른 단추의 Enter·Esc 단축키는 계속 없음)
    $('#pinPw').addEventListener('keydown', (e) => {
      restartPinTimer();
      e.stopPropagation();
      if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); tryPassword('#pinPw', '#pinMsg', '#pinCard'); }
    });
    $('#lockOk').addEventListener('click', () => tryPassword('#lockPw', '#lockMsg', '#lockCard'));
    $('#lockPw').addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); tryPassword('#lockPw', '#lockMsg', '#lockCard'); }
    });
  }

  return {
    init, lock, release, autoReleasable, autoRelease, refreshOverlay, syncToServer, reasonText, robotReason, explain, rejectText,
    onLock: (fn) => listeners.push(fn),
    isLocked: () => state.locked,
    state: () => ({ ...state }),
    isPinOpen, isLockShown, openPin, closePin,
  };
})();
