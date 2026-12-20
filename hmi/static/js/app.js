/*
 * app.js — 화면 전환(라우터)과 시작(boot). 가장 마지막에 불러온다.
 *
 * 화면 이름: home / name / word / star / portrait / writing / done   (사용자)
 * 관리자 창(PyQt)이 켜져 있어도 문제가 없으면 그대로 쓴다. 문제가 있을 때만 admin.js가 가린다 (mode 'admin', 12/17)
 * 각 화면 파일(js/screens/*.js)은 HS.screens.<이름> = { enter(params), leave() }를 등록한다.
 *
 * 공통 동작
 *   - 키보드 단축키 없음 (Enter·Esc·Space로 단추가 눌리지 않음, 12/17). 조작은 마우스·터치로만
 *   - 입력 화면(name/word/star)에서 60초 동안 입력이 없으면 첫 화면으로
 *   - rosbridge 끊김·붓펜 낙하·로봇 error·DB 서버 꺼짐 → 잠금 (lock.js)
 *   - 잠금이 풀려 돌아갈 때는 land(): 로봇이 아직 쓰는 중이면 작성 중 화면, 끝났으면 완성 화면,
 *     끊긴 작업이 있으면 첫 화면 위에 '다시 하기 / 처음으로' (12/19)
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};
HS.data = { phrases: [], stars: [], exceptions: [], available: null, blocked: [], banned: [] };   // DB에서 받아 둔 목록 (문구 관리 저장 시 새로 받음)
// available: 로봇이 쓸 수 있는 글자 Set (static/available_chars.json, glyph_data/scripts/export_available_chars.py가 만듦)
// blocked:   글자 데이터는 있지만 검사기 오류인 글자 (static/blocked_chars.json, glyph_data/scripts/export_blocked_chars.py가 만듦)
// exceptions = 관리자가 DB에 넣은 예외 글자 + blocked (입력 검사에서 같은 '아직 쓸 수 없는 글자'로 막음)

HS.app = (function () {
  const { $, $$ } = HS.ui;
  const C = () => HS.CONFIG;
  let mode = 'user';                 // 'admin' = 관리자 창이 켜져 있고 관람객 화면을 막은 상태
  let adminOpen = false;             // 관리자 창을 켠 상태 (관람객이 쓰는 중이어도 true)
  let sharing = false;
  let current = null;
  let idleTimer = null;
  let lastRobotAt = Date.now();      // 마지막 /robot_status 수신 시각 (로봇 응답 없음 판단)
  let robotSeen = false;             // 이 화면을 켠 뒤 /robot_status를 한 번이라도 받았는지 (켤 때 노드가 늦게 떠도 잠그지 않게)
  const IDLE_SCREENS = ['name', 'word', 'star', 'portrait'];

  /** 화면 전환. 먹이 번지듯 페이드(CSS .screen.active 전환). */
  function go(name, params = {}) {
    const next = HS.screens[name];
    if (!next) return console.error('없는 화면:', name);
    if (current && HS.screens[current].leave) HS.screens[current].leave();
    $$('#userView .screen').forEach((el) => el.classList.toggle('active', el.id === 'scr-' + name));
    current = name;
    next.enter && next.enter(params);
    resetIdle();
    if (name === 'home' && adminOpen && mode === 'user') refreshFromAdmin();      // 관리자 창에서 고친 문구·붓펜 횟수
  }

  /** 입력 화면에서 일정 시간 아무 입력이 없으면 첫 화면으로 돌아간다. */
  function resetIdle() {
    clearTimeout(idleTimer);
    if (mode === 'user' && IDLE_SCREENS.includes(current)) {
      const ms = current === 'portrait' ? C().PORTRAIT.IDLE_MS : C().IDLE_HOME_MS;   // 초상화: 휴대폰으로 사진 고르는 시간
      idleTimer = setTimeout(() => go('home'), ms);
    }
  }

  /** DB의 추천 문구·K-스타·예외 글자를 다시 받아 둔다. */
  async function reloadData() {
    try {
      const [phrases, stars, ex] = await Promise.all([HS.api.phrases(), HS.api.stars(), HS.api.exceptions()]);
      HS.data.phrases = phrases;
      HS.data.stars = stars;
      HS.data.dbExceptions = ex.map((e) => e.ch);
    } catch (e) { console.warn('[app] 데이터 불러오기 실패', e); }
    await loadAvailable();
    await loadBanned();
    await loadBlocked();
    // 입력 검사는 HS.data.exceptions 하나만 보므로 관리자 예외(DB)와 검사기 오류 글자(파일)를 합쳐 둔다.
    // 관리자 '문구 관리 > 예외 글자' 표는 DB만 보여 주므로, 파일에서 온 글자는 거기 안 보인다(지울 수도 없음).
    HS.data.exceptions = [...new Set([...(HS.data.dbExceptions || []), ...HS.data.blocked])];
  }

  /**
   * 로봇이 쓸 수 있는 글자 목록(채택 glyphData의 한글)을 받는다.
   * 못 받으면 이전 목록을 그대로 쓰고, 처음부터 없으면 검사를 건너뛴다(로봇이 write_done(false)로 거절).
   */
  async function loadAvailable() {
    try {
      const res = await fetch('available_chars.json', { cache: 'no-store' });
      if (!res.ok) throw new Error(res.status);
      const d = await res.json();
      HS.data.available = new Set([...d.chars]);
    } catch (e) {
      console.warn('[app] available_chars.json을 불러오지 못했습니다. 쓸 수 있는 글자 검사를 건너뜁니다.', e);
    }
  }

  /**
   * 글자 데이터는 있지만 자동 검사기가 '오류'로 본 글자(획 수·방향이 틀림)를 받는다 → 입력에서 막음.
   * '검토' 글자(파일의 review)는 막지 않는다. 못 받으면 막지 않고 넘어간다(관리자 예외만 적용).
   */
  async function loadBanned() {      // 금지어 (static/banned_words.json, 서버 저장 검사와 같은 파일)
    try {
      const res = await fetch('banned_words.json', { cache: 'no-store' });
      if (!res.ok) throw new Error(res.status);
      HS.data.banned = [...(await res.json()).words];
    } catch (e) {
      console.warn('[app] banned_words.json을 불러오지 못했습니다. 금지어 검사를 건너뜁니다.', e);
    }
  }

  async function loadBlocked() {
    try {
      const res = await fetch('blocked_chars.json', { cache: 'no-store' });
      if (!res.ok) throw new Error(res.status);
      HS.data.blocked = [...(await res.json()).chars];
    } catch (e) {
      console.warn('[app] blocked_chars.json을 불러오지 못했습니다. 검사기 오류 글자는 막지 않습니다.', e);
    }
  }

  /*
   * 관리자 창(PyQt, admin_qt): 비밀번호를 통과하면 server.py가 켜고, 첫 화면으로 돌아가면 끈다.
   * 켜져 있는 동안 5초마다 ping. 탭을 닫거나 죽어 ping이 15초 끊기면 서버가 끈다.
   * 새로고침하면 창은 그대로 두고 가림을 이어서 보인다 (12/17: 전에는 새로고침만 해도 작업 중이던 창이 닫혔음).
   */
  let qtPing = null;
  const ADMIN_KEY = 'hanseokbot.admin';

  /** 비밀번호 통과 (lock.js) → 관리자 창을 켜고 첫 화면을 가린다. resume = 새로고침 뒤 이어서 */
  function enterAdmin(resume = false) {
    mode = 'admin';
    adminOpen = true;
    sessionStorage.setItem(ADMIN_KEY, '1');
    if (!['writing', 'done'].includes(current)) go('home');      // 입력하던 화면(카메라 포함)은 닫음. 쓰는 중이면 그대로
    hideRetry();
    clearTimeout(idleTimer);
    $('#userView').inert = true;                                 // 가린 화면은 키보드로도 못 누르게
    $('#adminView').hidden = false;
    HS.lock.refreshOverlay();
    clearInterval(qtPing);
    qtPing = setInterval(() => HS.api.adminQt('ping').catch(() => {}), 5000);
    HS.screens.admin.enter(resume);
  }

  /** 관리자 창은 켜 둔 채 관람객 화면을 막는다 (로봇 오류·잠금·보정 중) */
  function cover() {
    if (!adminOpen || mode === 'admin') return;
    mode = 'admin';
    if (!['writing', 'done'].includes(current)) go('home');
    hideRetry();                                                 // 끊긴 작업은 남아 있다: 다시 열 때(land) 또 묻는다
    clearTimeout(idleTimer);
    $('#userView').inert = true;
    HS.lock.closePin();
    HS.lock.refreshOverlay();
  }

  /** 관리자 창을 켜 둔 채 관람객이 다시 쓸 수 있게 한다 (12/17 사용자). 문제가 다 풀렸을 때만 admin.js가 부른다 */
  async function share() {
    if (!adminOpen || mode === 'user' || sharing) return;
    sharing = true;
    try {
      if (HS.lock.isLocked() && (returnBlockers().length || !(await HS.lock.release()))) return;
      if (!adminOpen || HS.lock.isLocked() || returnBlockers().some((x) => !x.moving)) return;    // 잠금을 푸는 사이 새 문제
      mode = 'user';
      $('#userView').inert = false;
      if (!HS.writing.busy()) land();
      HS.lock.refreshOverlay();
    } finally { sharing = false; }
  }

  /**
   * 막혔다가 관람객 화면으로 돌아갈 때 어디로 갈지 (관리자 창 닫기·문제가 풀려 다시 열기·PyQt에서 잠금 풀기·자동 해제 모두 여기로).
   *   1) 로봇이 끊긴 작업을 아직 쓰는 중 → 작성 중 화면에 다시 붙음 (12/19: 전에는 쓰는 중인데도 첫 화면으로 갔음)
   *   2) 막힌 동안 작성이 끝났으면 완성 화면 (완성 화면 시간 안, 또는 잠긴 사이에 끝난 것)
   *   3) 아니면 첫 화면. 잠금으로 끊긴 작업이 있으면 그 위에 '다시 하기 / 처음으로' (12/19 사용자)
   */
  function land() {
    if (HS.writing.rejoin()) return;
    const d = HS.writing.recentDone();
    if (d && (d.late || Date.now() - d.at < C().DONE_HOME_MS)) { if (current !== 'done') go('done', d.job); return; }
    if (current !== 'home') go('home');
    const it = HS.writing.pendingRetry();
    if (it) offerRetry(it);
  }

  /* ── 끊긴 작업: 다시 하기 / 처음으로 (#retryModal) ──
   * 로봇은 이 창이 뜨는 것만으로 움직이지 않는다. '다시 하기'를 눌러야 같은 주문을 처음부터 새로 보낸다
   * (로봇 노드가 주문 검사 → 펜 집기부터 다시: 보통 주문과 같은 길. 이어 쓰기는 로봇 노드에 아직 없음).
   * 고르지 않고 RETRY_CHOICE_MS가 지나면 처음으로 (관리자 창이 켜져 있는 동안은 기다림).
   */
  let retryTimer = null;
  function offerRetry(it) {
    const j = it.job || {};
    const what = j.mode === 'portrait' ? `붓 초상화${j.text && j.text !== '그림만' ? ` · ${j.text}` : ''}` : `“${j.text || ''}”`;
    $('#retryText').textContent = what;
    $('#retryWhy').textContent = it.detail ? `멈춘 이유: ${it.detail}` : '';
    $('#retryModal').hidden = false;
    armRetry();
  }
  function armRetry() {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => (adminOpen ? armRetry() : retryHome()), C().RETRY_CHOICE_MS || 3 * 60 * 1000);
  }
  function hideRetry() {
    clearTimeout(retryTimer);
    $('#retryModal').hidden = true;
  }
  async function retryAgain() {
    const b = $('#retryOk');
    if (b.disabled) return;
    b.disabled = true;
    try {
      if (await HS.writing.retry()) hideRetry();       // 보냈으면 start가 작성 중 화면으로 옮김
      else armRetry();                                 // 못 보낸 이유는 start가 안내(로봇 준비 중 등). 창은 그대로
    } finally { b.disabled = false; }
  }
  function retryHome() {
    HS.writing.dismissRetry();
    hideRetry();
    if (current !== 'home') go('home');
  }

  async function refreshFromAdmin() {
    await reloadData();
    try { updatePenIndicator((await HS.api.penCount()).count); } catch (_) {}
  }

  /**
   * 지금 첫 화면으로 돌아갈 수 없는 이유와 할 일 (12/15 QA: 로봇이 아직 오류인데 복귀를 누르면
   * 잠금이 풀렸다가 1초 만에 다른 사유로 다시 잠겨 무엇이 문제인지 알 수 없었음).
   * 관리자 가림(admin.js)도 같은 목록을 보여 준다. 서버 확인(health)은 비동기라 exitAdmin에서 따로 한다.
   * @returns {{what: string, todo: string, moving?: boolean}[]}  비어 있으면 돌아갈 수 있음. moving = 문제가 아니라 로봇이 일하는 중
   */
  function returnBlockers() {
    const out = [];
    const ros = HS.ros.state();
    if (C().REQUIRE_ROS && ros !== 'connected') {
      out.push({ what: '로봇 통신(웹 서버 게이트웨이)이 연결되지 않았어요',
        todo: '웹 서버(server.py)·로봇 노드가 켜져 있는지 확인하세요 (5초마다 다시 연결을 시도해요)' });
      return out;   // 연결이 없으면 아래 로봇 상태는 믿을 수 없음
    }
    // 잠금으로 끊겼지만 로봇이 그 작업을 아직 쓰는 중이면 막을 이유가 아니다: 돌아가면 작성 중 화면에 다시 붙는다 (land, 12/19)
    if ((HS.writing.busy() || HS.ros.robotStatus() === 'writing') && !HS.writing.canRejoin()) {
      out.push({ what: '로봇이 관람객 글씨를 쓰는 중이에요', todo: '끝날 때까지 기다리세요', moving: true });
    }
    const rs = HS.ros.robotStatus();
    const err = (HS.ros.lastDetail() || {}).error;
    if (rs === 'error') {
      out.push({ what: `로봇 노드가 오류 상태예요${err ? ` — ${err}` : ''}`, kind: 'robot_error', code: (err || '').split(' ')[0],
        todo: /^E(3|11)\b/.test(err || '') ? `랜선을 확인하고 관리자 창의 '운영' 화면: 로봇 다시 연결 → (서보가 꺼졌으면) 서보 켜기 → 홈 이동`
          : /^E19\b/.test(err || '') ? `펜던트 조작이 끝났으면 관리자 창의 '운영' 화면: 제어권 가져오기 → 홈 이동`
          : /^E16\b/.test(err || '') ? `눌린 비상정지 버튼을 직접 푼 뒤 관리자 창의 '운영' 화면: 서보 켜기 → 홈 이동`
          : /^E4\b/.test(err || '') ? `닿은 것을 치우고 관리자 창의 '운영' 화면: 켜져 있는 해제 버튼 → 위로 올리기 → 홈 이동`
          : `관리자 창의 '운영' 화면: 붓이 종이에 닿아 있으면 위로 올리기 → 홈 이동. 로봇이 "준비됨"이 되면 돌아갈 수 있어요` });
    } else if (rs === 'busy') {
      out.push({ what: '관리자 로봇 조작이 아직 끝나지 않았어요', todo: '끝날 때까지 기다리세요 (결과는 관리자 창 맨 아래 줄에 나와요)', moving: true });
    }
    if (HS.ros.penDropped()) {
      out.push({ what: '붓펜 낙하 신호가 계속 오고 있어요',
        todo: `붓펜을 거치대에 꽂은 뒤 관리자 창의 '운영' 화면에서 "펜 들기"로 다시 집게 하세요 (홈 이동만으로는 신호가 멈추지 않아요)` });
    }
    const stale = C().ROBOT_STATUS_STALE_MS;
    if (stale && C().REQUIRE_ROS && Date.now() - lastRobotAt > stale) {
      out.push({ what: '로봇 노드에서 상태(/robot_status)가 오지 않아요', todo: '로봇 노드가 켜져 있는지 확인하세요' });
    }
    return out;
  }

  /**
   * 관리자 일을 마치고 첫 화면으로. 잠금이 있으면 여기서 해제(DB에 해제 시각 기록).
   * 돌아가자마자 다시 잠길 상황(로봇 오류·낙하 신호·연결 없음)이면 돌아가지 않고 할 일을 알려 준다.
   */
  function blockedReturn() {
    const blk = returnBlockers();
    if (blk.length) {
      HS.ui.toast(`첫 화면으로 돌아갈 수 없어요: ${blk[0].what}. → ${blk[0].todo}`, 'warn', 9000);
      HS.screens.admin.onRosStatus();
      return true;
    }
    return false;
  }

  async function exitAdmin() {
    if (adminOpen && mode === 'user') {            // 관람객이 쓰고 있었음: 하던 화면 그대로 두고 관리자 창만 끝냄
      closeAdmin();
      await refreshFromAdmin();
      return;
    }
    if (blockedReturn()) return;
    try { await HS.api.health(); } catch (_) {
      HS.ui.toast('서버(server.py)가 응답하지 않아 첫 화면으로 돌아갈 수 없습니다. 서버를 켠 뒤 다시 눌러 주세요.', 'warn', 9000);
      return;
    }
    if (blockedReturn()) return;
    if (!(await HS.lock.release())) {
      HS.ui.toast('잠금 해제를 DB에 저장하지 못했습니다. 다시 눌러 주세요.', 'warn');
      return;
    }
    closeAdmin();
    await refreshFromAdmin();                      // 붓펜 교체(횟수 0)·문구는 관리자 창에서 고치므로 돌아올 때 새로 받는다
    land();
    HS.lock.refreshOverlay();
  }

  function closeAdmin() {
    HS.screens.admin.leave();
    clearInterval(qtPing);
    HS.api.adminQt('stop').catch(() => {});
    mode = 'user';
    adminOpen = false;
    sessionStorage.removeItem(ADMIN_KEY);
    $('#adminView').hidden = true;
    $('#userView').inert = false;
  }

  /** 톱니바퀴 옆 작은 점: 붓펜 교체가 필요하면 직원에게만 보이게 색으로 알림 */
  function updatePenIndicator(count) {
    const X = C().PEN_REPLACE_X;
    const dot = $('#gearDot');
    dot.className = 'gear-dot';
    if (!X) return;
    if (count >= X) dot.classList.add('danger');
    else if (count >= X * C().PEN_WARN_RATIO) dot.classList.add('warn');
  }

  /** 키보드 단축키는 없다 (12/17 사용자: 조작은 마우스·터치로만). Enter·Esc가 단추를 누르지 않게 막고, 입력 칸 글쓰기만 둔다.
   *  예외: 비밀번호 칸(톱니 창·잠금 창)의 Enter = 확인(lock.js, 12/18), 초상화 사진 단계의 Enter = 찍기(screens/portrait.js, 12/18) */
  function onKey(e) {
    resetIdle();
    const onButton = e.target.closest && e.target.closest('button');
    if (e.key === 'Escape' || e.key === 'Enter' || (e.key === ' ' && onButton)) e.preventDefault();
  }

  /** 통신 끊김 잠금. 로봇이 쉬고 있을 때 끊긴 것만 자동 해제 대상 문구(lock.js AUTO_DETAILS)로 남긴다. */
  function lockNetwork(detail) {
    const rs = HS.ros.robotStatus();
    const working = HS.writing.busy() || !['-', 'idle'].includes(rs);
    HS.lock.lock('network', working ? `동작 중 ${detail}` : detail);
  }

  const AUTO_IDLE_MS = 3000;         // 다시 연결된 뒤 로봇 '대기'가 이만큼 이어지면 통신 끊김 잠금을 푼다
  let idleSince = null;              // 이번 연결에서 '대기'가 이어진 시작 시각

  /** 실행 모드 띠: 실제 로봇(real)이 아니면 맨 위에 표시 */
  const MODES = {
    fake: '가짜 로봇 모드 · 실제 로봇은 움직이지 않아요 (fake)',
    virtual: '가상 로봇 모드 · 실제 로봇은 움직이지 않아요 (virtual)',
  };
  function showMode(m) {
    const bar = $('#modeBar');
    bar.hidden = m === 'real';
    bar.textContent = MODES[m] || '모드 미지정 · 서버만 따로 켜짐';
  }

  /** ROS 이벤트 중 잠금과 관련된 것 연결 (진행률·완료는 writing.js가 처리) */
  function wireRos() {
    HS.ros.on('status', (s) => {
      if (s === 'disconnected' && C().REQUIRE_ROS && HS.ros.everConnected()) lockNetwork('rosbridge 연결 끊김')   // 문구는 잠금 자동 해제 규칙(lock.js AUTO_DETAILS)과 같아야 함. 12/18부터 통로는 웹 서버 게이트웨이;
      idleSince = null;
      HS.screens.admin.onRosStatus();
    });
    HS.ros.on('pen', (dropped) => { if (dropped) HS.lock.lock('pen_drop', '/pen_dropped 수신'); });
    HS.ros.on('robot', (st) => {
      lastRobotAt = Date.now();
      robotSeen = true;
      idleSince = st === 'idle' ? (idleSince ?? Date.now()) : null;
      if (st === 'error') {
        const lock = () => {
          const why = (HS.ros.lastDetail() || {}).error || '';
          HS.lock.lock(HS.lock.robotReason(why), why || '/robot_status = error');
        };
        // 화면을 막 켰을 때는 상세(E 번호)가 상태보다 늦게 온다: 잠깐 기다려 '비상정지' 같은 실제 사유로 잠근다
        if ((HS.ros.lastDetail() || {}).error) lock();
        else setTimeout(() => { if (HS.ros.robotStatus() === 'error') lock(); }, 1200);
      }
      HS.screens.admin.onRosStatus();
    });
    // 로봇 응답 없음: rosbridge는 연결됐는데 /robot_status가 ROBOT_STATUS_STALE_MS 동안 안 오면 잠금 (로봇 노드가 죽은 경우)
    HS.ros.on('status', (s) => { if (s === 'connected') lastRobotAt = Date.now(); });   // 연결된 순간부터 잰다
    setInterval(() => {
      const fresh = Date.now() - lastRobotAt < 2500;
      if (HS.lock.autoReleasable() && HS.ros.state() === 'connected' && fresh && idleSince !== null
        && Date.now() - idleSince >= AUTO_IDLE_MS && !HS.ros.penDropped()) HS.lock.autoRelease();
    }, 1000);
    setInterval(() => {
      const stale = C().ROBOT_STATUS_STALE_MS;
      if (!stale || !robotSeen || HS.ros.state() !== 'connected' || HS.lock.isLocked()) return;
      if (Date.now() - lastRobotAt > stale) {
        // 쉬던 중에 노드만 꺼졌으면(프로그램을 껐다 켤 때 등) 다시 '대기'가 이어질 때 자동으로 푼다 (12/16)
        const working = HS.writing.busy() || HS.ros.robotStatus() !== 'idle';
        HS.lock.lock('robot_silent', working ? `동작 중 /robot_status ${Math.round(stale / 1000)}초 이상 수신 없음` : '대기 중 로봇 상태 수신 없음');
      }
    }, 1000);
  }

  /** 시작 */
  async function boot() {
    HS.ui.fitStage();
    window.addEventListener('resize', HS.ui.fitStage);
    document.addEventListener('keydown', onKey);
    ['pointerdown', 'input'].forEach((ev) => document.addEventListener(ev, resetIdle, true));
    // 입력 화면의 '← 뒤로 · Back' 버튼 → 첫 화면
    document.addEventListener('click', (e) => { if (e.target.closest('[data-back]')) go('home'); });
    $('#retryOk').addEventListener('click', retryAgain);
    $('#retryHome').addEventListener('click', retryHome);

    // DB 서버 꺼짐 → 잠금, 다시 켜짐 → 밀린 잠금 기록 올리기
    HS.api.onHealth = (h) => showMode(h.mode);
    HS.api.onServerDown = () => HS.lock.lock('server', 'server.py 응답 없음');
    HS.api.onServerUp = () => { HS.writing.flushPending(); HS.lock.syncToServer(); reloadData(); };

    await HS.lock.init();
    await HS.paper.load();   // static/layout.json이 있으면 종이·칸 값을 그걸로 (없으면 config.js PAPER)
    await reloadData();
    try { updatePenIndicator((await HS.api.penCount()).count); } catch (_) {}
    HS.api.startHealthCheck();

    Object.values(HS.screens).forEach((s) => s.init && s.init());
    const qt = await HS.api.adminQtStatus().catch(() => null);
    go('home');
    HS.writing.flushPending();   // 서버가 꺼진 사이 밀린 작업 기록·붓펜 횟수 보내기
    const waiting = HS.writing.resume();     // 새로고침 전에 보낸 작업이 있으면 다시 보내지 않고 이어서 기다림
    if (!waiting && !HS.lock.isLocked() && !sessionStorage.getItem(ADMIN_KEY) && HS.writing.pendingRetry()) {
      offerRetry(HS.writing.pendingRetry());   // '다시 하기 / 처음으로'를 고르던 중 새로고침
    }
    HS.lock.refreshOverlay();

    wireRos();
    HS.ros.connect();
    if (sessionStorage.getItem(ADMIN_KEY) || (qt && qt.running)) enterAdmin(true);   // 관리자 일 하던 중 새로고침
    // 켜고 나서 일정 시간 안에 rosbridge에 못 붙으면 잠금
    setTimeout(() => {
      if (C().REQUIRE_ROS && HS.ros.state() !== 'connected') lockNetwork('시작 후 rosbridge 연결 실패');
    }, C().CONNECT_GRACE_MS);
  }

  return { go, boot, resetIdle, enterAdmin, exitAdmin, cover, share, land, adminOpen: () => adminOpen, returnBlockers, reloadData, updatePenIndicator, mode: () => mode, current: () => current };
})();

document.addEventListener('DOMContentLoaded', HS.app.boot);
