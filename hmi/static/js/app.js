/*
 * app.js — 화면 전환(라우터)과 시작(boot). 가장 마지막에 불러온다.
 *
 * 화면 이름: home / name / word / star / portrait / writing / done   (사용자)
 *            admin                                          (관리자: 대시보드·작업 기록·문구 관리)
 * 각 화면 파일(js/screens/*.js)은 HS.screens.<이름> = { enter(params), leave(), onEnter(), onEsc() }를 등록한다.
 *
 * 공통 동작
 *   - Enter: 현재 화면의 '확인' / Esc: 이전(첫) 화면
 *   - 입력 화면(name/word/star)에서 60초 동안 입력이 없으면 첫 화면으로
 *   - rosbridge 끊김·붓펜 낙하·로봇 error·DB 서버 꺼짐 → 잠금 (lock.js)
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};
HS.data = { phrases: [], stars: [], exceptions: [], available: null, blocked: [] };   // DB에서 받아 둔 목록 (문구 관리 저장 시 새로 받음)
// available: 로봇이 쓸 수 있는 글자 Set (static/available_chars.json, glyph_data/scripts/export_available_chars.py가 만듦)
// blocked:   글자 데이터는 있지만 검사기 오류인 글자 (static/blocked_chars.json, glyph_data/scripts/export_blocked_chars.py가 만듦)
// exceptions = 관리자가 DB에 넣은 예외 글자 + blocked (입력 검사에서 같은 '아직 쓸 수 없는 글자'로 막음)

HS.app = (function () {
  const { $, $$ } = HS.ui;
  const C = () => HS.CONFIG;
  let mode = 'user';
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
   * PyQt 관리자 앱(admin_qt): 관리자 페이지에 들어가면 server.py가 켜고, 나가면 끈다.
   * 들어가 있는 동안 5초마다 ping. 탭이 죽어 ping이 15초 끊기면 서버가 알아서 끈다.
   */
  let qtPing = null;
  let qtWarned = false;
  function qtCheck(r) {      // 켜지 못했거나 켠 뒤 죽었으면(ROS를 source 안 함 등) 한 번만 알림
    if (r && !r.running && r.mode !== 'off' && !qtWarned) {
      qtWarned = true;
      HS.ui.toast('PyQt 관리자 앱이 켜져 있지 않습니다. ' + (r.msg || ''), 'warn');
    }
  }
  async function adminQtStart() {
    clearInterval(qtPing);
    qtWarned = false;
    qtPing = setInterval(() => HS.api.adminQt('ping').then(qtCheck).catch(() => {}), 5000);
    try { qtCheck(await HS.api.adminQt('start')); } catch (_) { /* 서버 꺼짐은 lock.js가 따로 알림 */ }
    HS.screens.admin.renderQt();   // 대시보드 'PyQt 창' 표시를 바로 고침
  }
  function adminQtStop() {
    clearInterval(qtPing);
    qtPing = null;
    HS.api.adminQt('stop').catch(() => {});
  }

  /** 관리자 화면 열기 (비밀번호 통과 후 lock.js가 부름) */
  function enterAdmin() {
    mode = 'admin';
    clearTimeout(idleTimer);
    $('#userView').hidden = true;
    $('#adminView').hidden = false;
    HS.screens.admin.enter();
    HS.lock.refreshOverlay();
    adminQtStart();
  }

  /**
   * 사용자 모드로 돌아가기. 잠금이 있으면 여기서 해제(DB에 해제 시각 기록).
   * 로봇 연결이 없으면 돌아가지 않는다(돌아가자마자 다시 잠기므로).
   */
  /**
   * 지금 사용자 모드로 돌아갈 수 없는 이유와 할 일 (12/15 QA: 로봇이 아직 오류인데 복귀를 누르면
   * 잠금이 풀렸다가 1초 만에 다른 사유로 다시 잠겨 무엇이 문제인지 알 수 없었음).
   * 관리자 화면 안내 띠도 같은 목록을 보여 준다. 서버 확인(health)은 비동기라 exitAdmin에서 따로 한다.
   * @returns {{what: string, todo: string}[]}  비어 있으면 돌아갈 수 있음
   */
  function returnBlockers() {
    const out = [];
    const ros = HS.ros.state();
    if (C().REQUIRE_ROS && ros !== 'connected') {
      out.push({ what: '로봇 통신(rosbridge)이 연결되지 않았어요',
        todo: 'rosbridge·로봇 노드가 켜져 있는지 확인하세요 (5초마다 다시 연결을 시도해요)' });
      return out;   // 연결이 없으면 아래 로봇 상태는 믿을 수 없음
    }
    if (HS.writing.busy() || HS.ros.robotStatus() === 'writing') {
      out.push({ what: '로봇이 관람객 글씨를 쓰는 중이에요', todo: '끝날 때까지 기다리세요' });
    }
    const rs = HS.ros.robotStatus();
    const err = (HS.ros.lastDetail() || {}).error;
    if (rs === 'error') {
      out.push({ what: `로봇 노드가 오류 상태예요${err ? ` — ${err}` : ''}`,
        todo: 'PyQt 창 [복구] 탭: 붓이 종이에 닿아 있으면 ③ 위로 올리기 → ④ 홈 이동. 로봇 상태가 "대기"가 되면 다시 누르세요' });
    } else if (rs === 'busy') {
      out.push({ what: '관리자 로봇 조작이 아직 끝나지 않았어요', todo: 'PyQt 창 아래 명령 기록에서 완료를 확인한 뒤 누르세요' });
    }
    if (HS.ros.penDropped()) {
      out.push({ what: '붓펜 낙하 신호가 계속 오고 있어요',
        todo: '붓펜을 거치대에 꽂은 뒤 PyQt 창 [로봇] 탭에서 "펜 들기"로 다시 집게 하세요 (홈 이동만으로는 신호가 멈추지 않아요)' });
    }
    const stale = C().ROBOT_STATUS_STALE_MS;
    if (stale && C().REQUIRE_ROS && Date.now() - lastRobotAt > stale) {
      out.push({ what: '로봇 노드에서 상태(/robot_status)가 오지 않아요', todo: '로봇 노드가 켜져 있는지 확인하세요' });
    }
    return out;
  }

  /**
   * 사용자 모드로 돌아가기. 잠금이 있으면 여기서 해제(DB에 해제 시각 기록).
   * 돌아가자마자 다시 잠길 상황(로봇 오류·낙하 신호·연결 없음)이면 돌아가지 않고 할 일을 알려 준다.
   */
  function blockedReturn() {
    const blk = returnBlockers();
    if (blk.length) {
      HS.ui.toast(`사용자 모드로 돌아갈 수 없어요: ${blk[0].what}. → ${blk[0].todo}`, 'warn', 9000);
      HS.screens.admin.refresh && HS.screens.admin.refresh();
      return true;
    }
    return false;
  }

  async function exitAdmin() {
    if (blockedReturn()) return;
    try { await HS.api.health(); } catch (_) {
      HS.ui.toast('DB 서버(server.py)가 응답하지 않아 사용자 모드로 돌아갈 수 없습니다. 서버를 켠 뒤 다시 눌러 주세요.', 'warn', 9000);
      return;
    }
    if (blockedReturn()) return;
    if (!(await HS.lock.release())) {
      HS.ui.toast('잠금 해제를 DB에 저장하지 못했습니다. 다시 눌러 주세요.', 'warn');
      return;
    }
    HS.screens.admin.leave();
    adminQtStop();
    mode = 'user';
    $('#adminView').hidden = true;
    $('#userView').hidden = false;
    await reloadData();
    // 붓펜 교체(횟수 0)는 PyQt 대시보드에서 하므로, 돌아올 때 톱니 옆 붓펜 점을 새로 고친다 (웹 대시보드를 뺀 뒤 12/15 QA)
    try { updatePenIndicator((await HS.api.penCount()).count); } catch (_) {}
    // 관리자 화면에 있는 동안 작성이 끝났으면(완성 화면 시간 안) 관람객이 볼 수 있게 완성 화면으로
    const d = HS.writing.recentDone();
    if (d && Date.now() - d.at < C().DONE_HOME_MS) go('done', d.job);
    else go('home');
    HS.lock.refreshOverlay();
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

  /** 키보드: Enter = 확인, Esc = 이전 화면 */
  function onKey(e) {
    resetIdle();
    if (mode !== 'user' || HS.lock.isLockShown() || HS.lock.isPinOpen()) return;
    const scr = HS.screens[current];
    if (e.key === 'Enter' && e.target.closest && e.target.closest('button')) return;   // 포커스된 버튼(← 뒤로 등)은 그 버튼이 처리
    if (e.key === 'Enter' && scr.onEnter) { e.preventDefault(); scr.onEnter(); }
    if (e.key === 'Escape' && scr.onEsc) { e.preventDefault(); scr.onEsc(); }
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
      if (s === 'disconnected' && C().REQUIRE_ROS && HS.ros.everConnected()) lockNetwork('rosbridge 연결 끊김');
      idleSince = null;
      if (HS.screens.admin.onRosStatus) HS.screens.admin.onRosStatus();
    });
    HS.ros.on('pen', (dropped) => { if (dropped) HS.lock.lock('pen_drop', '/pen_dropped 수신'); });
    HS.ros.on('robot', (st) => {
      lastRobotAt = Date.now();
      robotSeen = true;
      idleSince = st === 'idle' ? (idleSince ?? Date.now()) : null;
      if (st === 'error') HS.lock.lock('robot_error', '/robot_status = error');
      if (HS.screens.admin.onRosStatus) HS.screens.admin.onRosStatus();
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
    // 관리자 페이지에서 탭을 닫거나 새로고침하면 PyQt 앱도 끈다 (못 보내도 서버가 ping 끊김으로 끔)
    window.addEventListener('pagehide', () => {
      if (mode === 'admin' && navigator.sendBeacon) navigator.sendBeacon((C().API_BASE || '') + '/api/admin-qt/stop');
    });
    ['pointerdown', 'input'].forEach((ev) => document.addEventListener(ev, resetIdle, true));
    // 입력 화면의 '← 뒤로 · Back' 버튼 → 첫 화면
    document.addEventListener('click', (e) => { if (e.target.closest('[data-back]')) go('home'); });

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
    go('home');
    HS.writing.flushPending();   // 서버가 꺼진 사이 밀린 작업 기록·붓펜 횟수 보내기
    HS.writing.resume();     // 새로고침 전에 보낸 작업이 있으면 다시 보내지 않고 이어서 기다림
    HS.lock.refreshOverlay();

    wireRos();
    HS.ros.connect();
    // 켜고 나서 일정 시간 안에 rosbridge에 못 붙으면 잠금
    setTimeout(() => {
      if (C().REQUIRE_ROS && HS.ros.state() !== 'connected') lockNetwork('시작 후 rosbridge 연결 실패');
    }, C().CONNECT_GRACE_MS);
  }

  return { go, boot, resetIdle, enterAdmin, exitAdmin, returnBlockers, reloadData, updatePenIndicator, mode: () => mode, current: () => current };
})();

document.addEventListener('DOMContentLoaded', HS.app.boot);
