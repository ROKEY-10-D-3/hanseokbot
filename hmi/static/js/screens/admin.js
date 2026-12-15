/*
 * screens/admin.js — 관리자 화면 (왼쪽 메뉴 + 대시보드 / 작업 기록)
 *   문구 관리는 manage.js. 로봇 조작은 웹이 아니라 PyQt 앱(hmi/admin_qt)이 하고, 관리자 페이지에 있는 동안만 켜진다(app.js)
 *
 * 대시보드: 상태 카드 3개 (붓펜 사용 n/X + 리셋 / ROS 연결 + 로봇 상태 + PyQt 창 상태 / 오늘 작성 + CSV) + 최근 기록 표
 * 작업 기록: 작성 기록·오류 기록 탭, CSV 다운로드(두 기록 모두)
 * 관리자 화면에 있는 동안 5초마다 숫자를 새로 고친다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.admin = (function () {
  const { $, $$, esc } = HS.ui;
  let page = 'dash';
  let dashKind = 'write', logsKind = 'write';
  let refreshTimer = null;

  const MODE_KO = { name: '이름', word: '글자', star: 'K-스타', portrait: '붓 초상화' };
  const RESULT_KO = {
    writing: '<span class="tag gray">작성 중</span>',
    done: '<span class="tag green">완료</span>',
    failed: '<span class="tag red">실패</span>',
    timeout: '<span class="tag amber">타임아웃</span>',
  };
  const ROS_KO = { connected: ['연결됨', 'green'], disconnected: ['끊김', 'red'], reconnecting: ['끊김 · 재시도 중', 'amber'] };
  const hm = (s) => (s ? s.slice(5, 16) : '');           // 'MM-DD HH:MM'

  /** 메뉴 전환 */
  function show(p) {
    page = p;
    $$('#adminView .nav').forEach((n) => n.classList.toggle('on', n.dataset.page === p));
    $$('#adminView .apage').forEach((el) => el.classList.toggle('active', el.id === 'apage-' + p));
    if (p === 'manage') HS.screens.manage.enter();
    refresh();
  }

  /** 작성 기록 표 HTML */
  function writeTable(rows) {
    if (!rows.length) return '<div class="empty-row">기록이 없습니다</div>';
    return `<table class="tbl"><thead><tr><th>시간</th><th>모드</th><th>글자</th><th>결과</th><th>상세</th></tr></thead><tbody>${
      rows.map((r) => `<tr><td>${hm(r.created_at)}</td><td>${MODE_KO[r.mode] || esc(r.mode)}</td>
        <td class="gs-cell">${esc(r.text)}</td><td>${RESULT_KO[r.result] || esc(r.result)}</td><td class="muted">${esc(r.detail)}</td></tr>`).join('')
    }</tbody></table>`;
  }

  /** 오류 기록 표 HTML (발생 → 해제, 걸린 시간) */
  function errorTable(rows) {
    if (!rows.length) return '<div class="empty-row">오류 기록이 없습니다</div>';
    const dur = (a, b) => {
      if (!b) return '<span class="tag red">잠금 중</span>';
      const m = Math.round((new Date(b.replace(' ', 'T')) - new Date(a.replace(' ', 'T'))) / 60000);
      return `${hm(b)} <span class="muted">(${m}분)</span>`;
    };
    return `<table class="tbl"><thead><tr><th>발생</th><th>사유</th><th>상세</th><th>해제</th></tr></thead><tbody>${
      rows.map((r) => `<tr><td>${hm(r.started_at)}</td><td><b>${esc(HS.lock.reasonText(r.reason).ko)}</b></td>
        <td class="muted">${esc(r.detail)}</td><td>${dur(r.started_at, r.ended_at)}</td></tr>`).join('')
    }</tbody></table>`;
  }

  /** 붓펜 카드: X의 80% 이상 '교체 준비', X 이상 '붓펜을 교체하세요' */
  function renderPen(count) {
    const X = HS.CONFIG.PEN_REPLACE_X;
    $('#penValue').textContent = `${count} / ${X || 'X'}`;
    const card = $('.stat-pen');
    card.classList.remove('warn', 'danger');
    let st = X ? '정상' : '교체 기준 X 미정 (config.js)';
    if (X && count >= X) { st = '⚠ 붓펜을 교체하세요'; card.classList.add('danger'); }
    else if (X && count >= X * HS.CONFIG.PEN_WARN_RATIO) { st = '교체 준비'; card.classList.add('warn'); }
    $('#penState').textContent = st;
    HS.app.updatePenIndicator(count);
  }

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

  /** PyQt 로봇 조작 창 상태 (꺼져 있으면 '창 다시 열기') */
  async function renderQt() {
    let r = null;
    try { r = await HS.api.adminQtStatus(); } catch (_) { /* 서버 꺼짐은 아래 표가 알림 */ }
    const off = r && r.mode === 'off';
    $('#qtValue').textContent = !r ? '-' : off ? '꺼 둠 (server.py --admin-qt off)'
      : r.running ? `켜짐${r.mode === 'sim' ? ' (가짜 로봇)' : ''}` : '꺼짐';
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

  /** 지금 보이는 페이지의 숫자·표를 새로 받는다. */
  async function refresh() {
    renderLockBanner();
    onRosStatus();
    try {
      if (page === 'dash') {
        renderQt();
        const st = await HS.api.stats();
        renderPen(st.pen.count);
        $('#todayValue').textContent = `${st.today}건`;
        const rows = await HS.api.logs(dashKind, 8);
        $('#dashTable').innerHTML = dashKind === 'write' ? writeTable(rows) : errorTable(rows);
      } else if (page === 'logs') {
        const rows = await HS.api.logs(logsKind, 500);
        $('#logsCount').textContent = `${rows.length}건 (최근 500건까지 표시)`;
        $('#logsTable').innerHTML = logsKind === 'write' ? writeTable(rows) : errorTable(rows);
      }
    } catch (e) {
      const msg = `<div class="empty-row err">DB 서버에 연결할 수 없습니다 (python server.py 실행 확인) — ${esc(e.message)}</div>`;
      if (page === 'dash') $('#dashTable').innerHTML = msg;
      if (page === 'logs') $('#logsTable').innerHTML = msg;
    }
  }

  return {
    init() {
      $$('#adminView .nav').forEach((n) => n.addEventListener('click', () => show(n.dataset.page)));
      $('#exitAdmin').addEventListener('click', () => HS.app.exitAdmin());
      $$('#adminView .subtabs[data-for]').forEach((box) => box.addEventListener('click', (e) => {
        const t = e.target.closest('.subtab');
        if (!t) return;
        box.querySelectorAll('.subtab').forEach((x) => x.classList.toggle('active', x === t));
        if (box.dataset.for === 'dash') dashKind = t.dataset.kind; else logsKind = t.dataset.kind;
        refresh();
      }));
      // 리셋은 확인 창으로 한 번 묻는다
      $('#penReset').addEventListener('click', async () => {
        const ok = await HS.ui.confirm('붓펜 사용 횟수를 0으로 되돌릴까요?', '붓펜을 새것으로 교체한 뒤에만 누르세요.', '0으로 리셋');
        if (!ok) return;
        try { renderPen((await HS.api.penReset()).count); HS.ui.toast('붓펜 횟수를 0으로 되돌렸습니다'); } catch (e) { HS.ui.toast('리셋 실패: ' + e.message, 'warn'); }
      });
      // 사람이 PyQt 창을 닫았으면 여기서 다시 연다 (관리자 페이지를 나갔다 들어와도 열림)
      $('#qtOpen').addEventListener('click', async () => {
        try { await HS.api.adminQt('start'); } catch (_) {}
        setTimeout(renderQt, 1500);
      });
      $('#csvLink').href = HS.api.csvUrl();
      $('#csvLink2').href = HS.api.csvUrl();
    },
    enter() {
      show('dash');
      clearInterval(refreshTimer);
      refreshTimer = setInterval(() => { if (page === 'dash' || page === 'logs') refresh(); else renderLockBanner(); }, 5000);
    },
    leave() { clearInterval(refreshTimer); },
    onRosStatus,
    renderQt,
  };
})();
