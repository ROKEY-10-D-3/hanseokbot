/*
 * screens/admin.js — 관리자 입구 화면
 *
 * 관리(통계·로봇·복구·작업면·콘텐츠·기록)는 PyQt 관리자 창(hmi/admin_qt)에서 한다.
 * 웹 관리자 화면은 입구 역할만 한다:
 *   - 비밀번호를 통과하면 app.js가 PyQt 창을 켜고, 사용자 모드로 돌아가면 끈다
 *   - PyQt 창 상태(켜짐/꺼짐) + 꺼져 있으면 '창 다시 열기'
 *   - ROS 연결·로봇 상태 (사용자 모드 복귀 가능 여부를 보는 용도)
 *   - 잠금 중이면 위쪽 안내 띠 (사용자 모드 복귀 = 잠금 해제)
 * 관리자 화면에 있는 동안 5초마다 새로 고친다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.admin = (function () {
  const { $, esc } = HS.ui;
  let refreshTimer = null;

  const ROS_KO = { connected: ['연결됨', 'green'], disconnected: ['끊김', 'red'], reconnecting: ['끊김 · 재시도 중', 'amber'] };

  /** ROS 카드 (ros.js 상태가 바뀔 때도 app.js가 부름) */
  function onRosStatus() {
    // 한 번 연결됐다가 끊긴 뒤에는 5초마다 다시 연결을 시도하므로, 다시 연결될 때까지 계속 '끊김 · 재시도 중'으로 보인다
    let st = HS.ros.state();
    if (st === 'disconnected' && HS.ros.everConnected()) st = 'reconnecting';
    const [txt, color] = ROS_KO[st] || ['-', 'gray'];
    $('#rosValue').textContent = txt;
    $('#rosDot').className = 'dot ' + color;
    const rs = HS.ros.robotStatus();
    $('#robotValue').textContent = rs === '-' ? '수신 전' : rs === 'busy' ? 'busy (관리자 동작 중)' : rs;
  }

  /** PyQt 관리자 창 상태 (꺼져 있으면 '창 다시 열기') */
  async function renderQt() {
    let r = null;
    try { r = await HS.api.adminQtStatus(); } catch (_) { /* 서버 꺼짐은 lock.js가 따로 알림 */ }
    const off = r && r.mode === 'off';
    $('#qtValue').textContent = !r ? '서버 응답 없음' : off ? '꺼 둠 (server.py --admin-qt off)'
      : r.running ? `켜짐${r.mode === 'sim' ? ' (가짜 로봇)' : ''}` : '꺼짐';
    $('#qtDot').className = 'dot ' + (!r ? 'gray' : r.running ? 'green' : off ? 'gray' : 'red');
    $('#qtOpen').hidden = !r || off || r.running;
  }

  /** 잠금 중이면 위쪽에 안내 띠 */
  function renderLockBanner() {
    const s = HS.lock.state();
    const b = $('#adminLockBanner');
    b.hidden = !s.locked;
    if (s.locked) {
      b.innerHTML = `⚠ 점검 잠금 중 — 사유: <b>${esc(HS.lock.reasonText(s.reason).ko)}</b> (${esc(s.since || '')})
        · 문제를 해결한 뒤 <b>사용자 모드 복귀</b>를 누르면 잠금이 해제됩니다.`;
    }
  }

  function refresh() {
    renderLockBanner();
    onRosStatus();
    renderQt();
  }

  return {
    init() {
      $('#exitAdmin').addEventListener('click', () => HS.app.exitAdmin());
      // 사람이 PyQt 창을 닫았으면 여기서 다시 연다 (관리자 페이지를 나갔다 들어와도 열림)
      $('#qtOpen').addEventListener('click', async () => {
        try { await HS.api.adminQt('start'); } catch (_) {}
        setTimeout(renderQt, 1500);
      });
    },
    enter() {
      refresh();
      clearInterval(refreshTimer);
      refreshTimer = setInterval(refresh, 5000);
    },
    leave() { clearInterval(refreshTimer); },
    onRosStatus,
    renderQt,
  };
})();
