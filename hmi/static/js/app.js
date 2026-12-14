/*
 * app.js — 화면 전환(라우터)과 시작(boot). 가장 마지막에 불러온다.
 *
 * 화면 이름: home / name / word / star / writing / done   (사용자)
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
HS.data = { phrases: [], stars: [], exceptions: [] };   // DB에서 받아 둔 목록 (문구 관리 저장 시 새로 받음)

HS.app = (function () {
  const { $, $$ } = HS.ui;
  const C = () => HS.CONFIG;
  let mode = 'user';
  let current = null;
  let idleTimer = null;
  let lastRobotAt = Date.now();      // 마지막 /robot_status 수신 시각 (로봇 응답 없음 판단)
  const IDLE_SCREENS = ['name', 'word', 'star'];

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
      idleTimer = setTimeout(() => go('home'), C().IDLE_HOME_MS);
    }
  }

  /** DB의 추천 문구·K-스타·예외 글자를 다시 받아 둔다. */
  async function reloadData() {
    try {
      const [phrases, stars, ex] = await Promise.all([HS.api.phrases(), HS.api.stars(), HS.api.exceptions()]);
      HS.data.phrases = phrases;
      HS.data.stars = stars;
      HS.data.exceptions = ex.map((e) => e.ch);
    } catch (e) { console.warn('[app] 데이터 불러오기 실패', e); }
  }

  /** 관리자 화면 열기 (비밀번호 통과 후 lock.js가 부름) */
  function enterAdmin() {
    mode = 'admin';
    clearTimeout(idleTimer);
    $('#userView').hidden = true;
    $('#adminView').hidden = false;
    HS.screens.admin.enter();
    HS.lock.refreshOverlay();
  }

  /**
   * 사용자 모드로 돌아가기. 잠금이 있으면 여기서 해제(DB에 해제 시각 기록).
   * 로봇 연결이 없으면 돌아가지 않는다(돌아가자마자 다시 잠기므로).
   */
  async function exitAdmin() {
    if (C().REQUIRE_ROS && HS.ros.state() !== 'connected') {
      HS.ui.toast('로봇(rosbridge)이 연결되지 않아 사용자 모드로 돌아갈 수 없습니다. 연결 후 다시 눌러 주세요.', 'warn');
      return;
    }
    try { await HS.api.health(); } catch (_) {
      HS.ui.toast('DB 서버(server.py)가 응답하지 않아 사용자 모드로 돌아갈 수 없습니다. 서버를 켠 뒤 다시 눌러 주세요.', 'warn');
      return;
    }
    if (HS.writing && HS.writing.busy()) {
      HS.ui.toast('로봇이 쓰는 중입니다. 끝난 뒤에 돌아가 주세요.', 'warn');
      return;
    }
    // 관리자 '로봇 조작' 동작이 끝나기 전에는 관람객 화면으로 돌아가지 않는다 (펜 집는 중 쓰기 시작 방지, QA P1)
    if (HS.screens.robotCtl.busy() || HS.ros.robotStatus() === 'busy') {
      HS.ui.toast('로봇 조작 동작이 아직 끝나지 않았습니다. "명령 기록"에서 완료를 확인한 뒤 돌아가 주세요.', 'warn');
      return;
    }
    const stale = C().ROBOT_STATUS_STALE_MS;
    if (stale && C().REQUIRE_ROS && Date.now() - lastRobotAt > stale) {
      HS.ui.toast('로봇 노드에서 상태(/robot_status)가 오지 않아 사용자 모드로 돌아갈 수 없습니다. 로봇 노드를 확인해 주세요.', 'warn');
      return;
    }
    if (!(await HS.lock.release())) {
      HS.ui.toast('잠금 해제를 DB에 저장하지 못했습니다. 다시 눌러 주세요.', 'warn');
      return;
    }
    HS.screens.admin.leave();
    mode = 'user';
    $('#adminView').hidden = true;
    $('#userView').hidden = false;
    await reloadData();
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

  /** ROS 이벤트 중 잠금과 관련된 것 연결 (진행률·완료는 writing.js가 처리) */
  function wireRos() {
    HS.ros.on('status', (s) => {
      if (s === 'disconnected' && C().REQUIRE_ROS && HS.ros.everConnected()) HS.lock.lock('network', 'rosbridge 연결 끊김');
      if (HS.screens.admin.onRosStatus) HS.screens.admin.onRosStatus();
    });
    HS.ros.on('pen', (dropped) => { if (dropped) HS.lock.lock('pen_drop', '/pen_dropped 수신'); });
    HS.ros.on('robot', (st) => {
      lastRobotAt = Date.now();
      if (st === 'error') HS.lock.lock('robot_error', '/robot_status = error');
      if (HS.screens.admin.onRosStatus) HS.screens.admin.onRosStatus();
    });
    // 로봇 응답 없음: rosbridge는 연결됐는데 /robot_status가 ROBOT_STATUS_STALE_MS 동안 안 오면 잠금 (로봇 노드가 죽은 경우)
    HS.ros.on('status', (s) => { if (s === 'connected') lastRobotAt = Date.now(); });   // 연결된 순간부터 잰다
    setInterval(() => {
      const stale = C().ROBOT_STATUS_STALE_MS;
      if (!stale || HS.ros.state() !== 'connected' || HS.lock.isLocked()) return;
      if (Date.now() - lastRobotAt > stale) {
        HS.lock.lock('robot_silent', `/robot_status ${Math.round(stale / 1000)}초 이상 수신 없음`);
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

    // DB 서버 꺼짐 → 잠금, 다시 켜짐 → 밀린 잠금 기록 올리기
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
      if (C().REQUIRE_ROS && HS.ros.state() !== 'connected') HS.lock.lock('network', '시작 후 rosbridge 연결 실패');
    }, C().CONNECT_GRACE_MS);
  }

  return { go, boot, enterAdmin, exitAdmin, reloadData, updatePenIndicator, mode: () => mode, current: () => current };
})();

document.addEventListener('DOMContentLoaded', HS.app.boot);
