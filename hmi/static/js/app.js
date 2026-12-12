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
HS.data = { phrases: [], stars: [], exceptions: [], available: null, maxCells: null };   // DB에서 받아 둔 목록 (문구 관리 저장 시 새로 받음)
// available: 로봇이 쓸 수 있는 글자 Set (static/available_chars.json, glyph_data/scripts/export_available_chars.py가 만듦)

HS.app = (function () {
  const { $, $$ } = HS.ui;
  const C = () => HS.CONFIG;
  let mode = 'user';
  let current = null;
  let idleTimer = null;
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
    await loadAvailable();
    await loadLayout();
  }

  /**
   * 한 장에 쓸 수 있는 칸 수(static/layout.json, ros2_ws/tools/export_layout.py가 글자 크기로 계산).
   * 못 받으면 config.js MAX_CHARS만 쓴다(로봇이 넘치는 문장을 거절).
   */
  async function loadLayout() {
    try {
      const res = await fetch('layout.json', { cache: 'no-store' });
      if (!res.ok) throw new Error(res.status);
      HS.data.maxCells = (await res.json()).max_cells || null;
    } catch (e) {
      console.warn('[app] layout.json을 불러오지 못했습니다. 최대 칸 수 검사는 config.js MAX_CHARS만 씁니다.', e);
    }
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
    if (!(await HS.lock.release())) {
      HS.ui.toast('잠금 해제를 DB에 저장하지 못했습니다. 다시 눌러 주세요.', 'warn');
      return;
    }
    HS.screens.admin.leave();
    mode = 'user';
    $('#adminView').hidden = true;
    $('#userView').hidden = false;
    await reloadData();
    go('home');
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
      if (st === 'error') HS.lock.lock('robot_error', '/robot_status = error');
      if (HS.screens.admin.onRosStatus) HS.screens.admin.onRosStatus();
    });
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
    HS.api.onServerUp = () => { HS.lock.syncToServer(); reloadData(); };

    await HS.lock.init();
    await reloadData();
    try { updatePenIndicator((await HS.api.penCount()).count); } catch (_) {}
    HS.api.startHealthCheck();

    Object.values(HS.screens).forEach((s) => s.init && s.init());
    go('home');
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
