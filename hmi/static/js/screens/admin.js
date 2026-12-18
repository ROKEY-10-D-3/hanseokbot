/*
 * screens/admin.js — 관리자 창(PyQt, hmi/admin_qt)이 켜진 동안 첫 화면 위에 뜨는 표시 (#adminView)
 *
 * 관리 화면은 웹에 없다.
 *   - 문제가 없으면 관람객이 평소처럼 쓴다. 왼쪽 아래에 '관리자 창 켜짐' 표시만 작게 보인다 (12/17 사용자. 전에는 보기만 됐음).
 *     주문과 관리자 동작이 겹치면 로봇 노드가 하나만 받는다(busy·writing). 노드를 거치지 않는 작업면 보정 중에는 막는다(hold).
 *   - 로봇 오류·통신 끊김·잠금·보정 중이면 가운데 카드로 가리고 막는다. 풀리면 저절로 다시 열린다.
 *     로봇 오류를 거치지 않은 잠금(결과 미확인 등)은 저절로 풀리지 않고 카드의 단추로 확인해야 한다
 *   - 관리자 창을 닫으면 표시도 사라짐. 막힌 중에 닫으면 풀린 뒤 첫 화면 (오류면 할 일을 보여 줌)
 *   - 창이 열리지 않았거나 비정상으로 꺼지면 이유와 '관리자 창 다시 열기'
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.admin = (function () {
  const { $, esc } = HS.ui;
  let refreshTimer = null;
  let qt = null;                     // 서버가 알려 준 관리자 창 상태 (null = 서버 응답 없음)
  let opening = false;               // 켜 달라고 보내고 답을 기다리는 중
  let acked = true;                  // 지금 잠금을 관리자가 확인했는지 (비밀번호로 들어온 잠금, 오류를 직접 푼 잠금)
  let misses = 0;                    // 서버 답을 연달아 못 받은 횟수
  let wasOpen = false;               // 이번에 들어온 뒤 관리자 창이 켜진 것을 봤는지

  /** 관리자가 창을 직접 닫음 (정상 종료) */
  const closed = () => !!qt && !qt.running && /코드 0\)/.test(qt.msg || '');

  const problem = (blk) => blk.some((x) => !x.moving);     // 로봇이 쓰는 중·움직이는 중은 문제가 아니다
  const needAck = () => HS.lock.isLocked() && !acked && !HS.lock.autoReleasable();

  /** 관리자 창이 켜진 채로 관람객이 써도 되면 열고, 아니면 막는다 */
  function gate() {
    if (HS.lock.isLocked() && HS.ros.robotStatus() === 'error') acked = true;      // 노드 오류는 관리자가 직접 풀어야 끝난다
    const blk = HS.app.returnBlockers();
    if (opening) return;
    // hold를 모르는 예전 서버면 열지 않는다 (보정과 주문이 겹치는 것을 못 막음)
    const ok = !!qt && qt.running && qt.hold === false && !problem(blk) && !needAck();
    if (!ok) HS.app.cover();
    else if (HS.app.mode() === 'admin') Promise.resolve(HS.app.share()).then(() => { if (HS.app.adminOpen()) render(); });
  }

  /** 카드에 보일 글과 단추. blk = 지금 첫 화면으로 돌아갈 수 없는 이유 (app.js returnBlockers) */
  function view(blk) {
    if (opening) return { title: '관리자 창을 여는 중이에요', sub: '' };
    if (!qt) return { title: '서버가 응답하지 않아요', sub: '서버(server.py)가 켜지면 저절로 이어져요' };
    if (qt.running) {
      if (HS.app.mode() === 'user') return { title: '관리자 창 켜짐', sub: '', exit: '닫기' };
      const v = { title: '관리자가 작업 중이에요', exit: '관리자 창 닫기' };
      if (qt.hold) return { ...v, sub: '작업면 보정이 끝나면 다시 쓸 수 있어요 · Staff at work' };
      if (problem(blk)) return { ...v, sub: '아래 문제가 풀리면 다시 쓸 수 있어요 · Staff at work' };
      if (needAck()) return { ...v, title: '확인이 필요해요', sub: '종이와 붓펜을 확인한 뒤 눌러 주세요 · Staff check needed', ack: '확인했어요' };
      return { ...v, sub: '잠시 후 다시 쓸 수 있어요 · Staff at work' };
    }
    const v = { open: qt.mode !== 'off', exit: blk.length ? '' : '첫 화면으로', list: true };
    if (qt.mode === 'off') return { ...v, title: '관리자 창을 켜지 않는 설정이에요', sub: 'server.py --admin-qt off' };
    if (!closed()) return { ...v, title: '관리자 창이 꺼져 있어요', sub: qt.msg || '' };
    return blk.length
      ? { ...v, title: '아직 첫 화면으로 돌아갈 수 없어요', sub: wasOpen ? '아래 문제가 풀리면 저절로 돌아가요' : '' }
      : { ...v, title: '이제 돌아갈 수 있어요', sub: '' };
  }

  function render() {
    const s = HS.lock.state();
    const blk = HS.app.returnBlockers();
    const v = view(blk);
    $('#adminView').classList.toggle('peek', HS.app.mode() === 'user');
    $('#adTitle').textContent = v.title;
    $('#adSub').textContent = v.sub;
    $('#adLock').hidden = !s.locked;                    // 처음 잠긴 이유: 닫으면 이 잠금이 풀린다
    // 잠긴 이유 한 줄 + 시각은 다음 줄에 작게 (12/18: 날짜가 줄 중간에서 끊기던 것)
    const since = s.since ? String(s.since).split(' ').pop() : '';
    $('#adLock').innerHTML = s.locked
      ? `화면이 잠긴 이유: ${esc(HS.lock.explain(s.reason, s.detail).why)}${since ? `<span class="since">${esc(since)}부터</span>` : ''}` : '';
    // 창이 켜져 있으면 막는 이유만 한 줄, 창이 없으면 할 일까지.
    // 로봇 오류가 이미 '잠긴 이유'로 보이면 같은 말을 되풀이하지 않고 할 일만 (12/18 사용자 요청)
    $('#adWhy').innerHTML = blk.map((x) => (s.locked && x.kind === 'robot_error')
      ? `<li><b>할 일</b> → ${esc(x.todo)}${x.code ? ` <span class="code">${esc(x.code)}</span>` : ''}</li>`
      : `<li><b>${esc(x.what)}</b>${v.list ? `<br>→ ${esc(x.todo)}` : ''}</li>`).join('');
    $('#adWhy').hidden = !blk.length || opening || !qt;
    $('#adOpen').hidden = !v.open;
    $('#adExit').hidden = !v.exit;
    $('#adExit').textContent = v.exit || '';
    $('#adExit').disabled = HS.app.mode() !== 'user' && blk.length > 0;
    $('#adAck').hidden = !v.ack;
    $('#adAck').textContent = v.ack || '';
  }

  /** 관리자 창 상태를 묻고, 관리자가 창을 닫았으면 돌아갈 수 있을 때 한 번 돌아간다 */
  async function refresh() {
    let got = null;
    try { got = await HS.api.adminQtStatus(); } catch (_) { /* 아래에서 셈 */ }
    if (!HS.app.adminOpen()) return;
    misses = got ? 0 : misses + 1;
    if (!got && HS.app.mode() === 'user' && misses < 3) return;      // 서버가 잠깐 바쁜 것(사진 변환 등)으로 관람객을 쫓아내지 않는다
    qt = got;
    if (HS.app.mode() === 'user' && closed() && !problem(HS.app.returnBlockers())) { HS.app.exitAdmin(); return; }
    let back = false;
    if (qt && qt.running) wasOpen = true;
    else if (wasOpen && closed() && !opening) {
      back = !HS.app.returnBlockers().length;
      if (back || HS.ros.robotStatus() === 'error') wasOpen = false;   // 동작 중·쓰는 중·통신 끊김은 풀릴 때까지 2초마다 다시 봄
    }
    if (!back) gate();
    render();
    if (back) HS.app.exitAdmin();
  }

  async function open() {
    opening = true;
    render();
    try { await HS.api.adminQt('start'); } catch (_) { /* 아래 refresh가 '서버가 응답하지 않아요'를 보임 */ }
    opening = false;
    await refresh();
  }

  return {
    init() {
      $('#adExit').addEventListener('click', () => HS.app.exitAdmin());
      $('#adOpen').addEventListener('click', open);
      $('#adAck').addEventListener('click', () => { acked = true; gate(); });
      HS.lock.onLock(() => { if (HS.app.adminOpen()) { acked = false; gate(); render(); } });
    },
    /** resume: 새로고침 뒤 이어 보기. 창을 새로 켜지 않고 지금 상태만 본다 */
    enter(resume) {
      wasOpen = !!resume;
      acked = !resume;
      misses = 0;
      qt = null;
      clearInterval(refreshTimer);
      refreshTimer = setInterval(refresh, 2000);
      return resume ? refresh() : open();
    },
    leave() { clearInterval(refreshTimer); },
    /** 로봇·통신 상태가 바뀜 (app.js wireRos) */
    onRosStatus() { if (HS.app.adminOpen() && (qt || opening)) { gate(); render(); } },
    refresh,
  };
})();
