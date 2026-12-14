/*
 * screens/robot.js — 관리자 '로봇 조작' 페이지 (펜던트까지 가지 않고 처리하는 수동 조작)
 *
 * 버튼 → /admin_cmd 에 {"id", "cmd"} 발행 → 로봇 노드가 같은 id로 /admin_result {"ok", "msg"} 를 보냄
 *   cmd: home | lift | pen_pick | pen_place | grip_open | grip_close | pause | resume | stop
 *   (토픽명·형식은 config.js TOPICS, INTEGRATION.md §2-1)
 * 정지 버튼 → 두산 드라이버 정지 서비스(config STOP_SERVICE)를 바로 호출 + /admin_cmd 'stop'도 발행
 *   (로봇 노드가 남은 순서를 이어 가지 않게). 소프트웨어 정지일 뿐, 비상정지 버튼을 대신하지 않는다.
 *
 * 막는 조건 (화면 쪽. 로봇 노드도 같은 검사를 해야 한다)
 *   - rosbridge 연결 없음 → 모든 버튼
 *   - 관람객 작업을 쓰는 중(writing) → 움직이는 버튼. 정지·일시정지·재개만 가능
 *   - 앞 명령의 결과를 기다리는 중, 또는 /robot_status = busy → 움직이는 버튼 (정지는 언제나 가능)
 *   - 명령을 받을 로봇 노드가 없음(/admin_cmd 구독 0개, rosapi로 2초마다 조회) → 정지 말고 모든 버튼
 * 정지: 버튼 또는 Esc 키(이 페이지가 보일 때. 미리보기 입력칸에 커서가 있어도 정지 = 안전 쪽). 정지 서비스가 실패하면 원인·할 일을 빨간 경고로 띄우고 닫을 때까지 남긴다.
 * 기록: 화면에는 최근 12줄, 전체는 server.py가 hmi/logs/admin_robot.log에 남긴다.
 * (PyQt 관리자 앱에 있던 노드 확인·정지 서비스 표시·Esc·정지 실패 경고·기록 파일을 2026-12-14에 옮김.
 *  PyQt 앱은 archive/hmi-admin-pyqt 브랜치에 보관)
 *   - 결과를 기다리는 동안·busy 동안은 '사용자 모드 복귀'와 관람객 전송도 막는다 (app.js, writing.js)
 * 그리퍼 열기·펜 꽂기·홈은 확인 창을 한 번 더 띄운다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.robotCtl = (function () {
  const { $, $$, esc } = HS.ui;
  const LABEL = {
    home: '홈 이동', lift: '위로 올리기', pen_pick: '펜 들기', pen_place: '펜 꽂기',
    grip_open: '그리퍼 열기', grip_close: '그리퍼 닫기', pause: '일시정지', resume: '재개', stop: '정지', info: '상태',
  };
  const ALWAYS = ['pause', 'resume'];          // 쓰는 중에도 보낼 수 있는 명령
  const CONFIRM = {
    grip_open: ['그리퍼를 열까요?', '붓펜을 쥐고 있으면 떨어집니다. 붓펜을 손으로 잡았거나 거치대 위일 때만 여세요.', '열기'],
    pen_place: ['붓펜을 거치대에 꽂을까요?', '꽂기는 힘 제어로 밀어 넣습니다. 거치대·뚜껑 위치를 확인하고, 끝나면 꽂힌 상태를 눈으로 확인하세요.', '꽂기'],
    home: ['홈 자세로 이동할까요?', '붓이 종이에 닿아 있으면 먼저 "위로 올리기"를 하세요. 주변에 사람이 없는지 확인하세요.', '이동'],
  };
  let pending = null;                           // {id, cmd, timer}
  const timedOut = new Set();                   // 응답 없음으로 끝낸 명령 id (늦게 온 결과를 '늦은 결과'로 표시)
  const log = [];                               // 최근 기록 [{at, cmd, state, msg}]
  let probe = { listeners: null, stopVisible: null };   // HS.ros.probe() 마지막 결과 (null = 모름)
  const noNode = () => probe.listeners === 0;
  const shown = () => { const p = $('#apage-robot'); return !!p && p.classList.contains('active') && !$('#adminView').hidden; };

  const now = () => new Date().toTimeString().slice(0, 8);
  // 관람객 작업을 쓰는 중이거나 로봇 노드가 다른 관리자 동작 중(busy)
  const writing = () => (HS.writing && HS.writing.busy()) || ['writing', 'busy'].includes(HS.ros.robotStatus());

  function addLog(cmd, state, msg = '') {
    HS.api.robotLog({ cmd, state, msg }).catch(() => {});   // 파일 기록 (서버가 꺼져 있으면 화면에만)
    log.unshift({ at: now(), cmd, state, msg });
    log.length = Math.min(log.length, 12);
    renderLog();
  }

  function renderLog() {
    const TAG = { sent: '<span class="tag gray">보냄</span>', ok: '<span class="tag green">완료</span>',
      fail: '<span class="tag red">실패</span>', timeout: '<span class="tag amber">응답 없음</span>',
      info: '<span class="tag gray">알림</span>' };
    $('#rcLog').innerHTML = log.length
      ? `<table class="tbl"><tbody>${log.map((r) => `<tr><td>${r.at}</td><td><b>${esc(LABEL[r.cmd] || r.cmd)}</b></td>
          <td>${TAG[r.state] || ''}</td><td class="muted">${esc(r.msg)}</td></tr>`).join('')}</tbody></table>`
      : '<div class="empty-row">아직 보낸 명령이 없습니다</div>';
  }

  /** 버튼 켜기·끄기와 상태 줄 */
  function onRosStatus() {
    const st = HS.ros.state();
    const conn = st === 'connected';
    if (!$('#rcRos')) return;
    $('#rcRos').textContent = conn ? '연결됨' : '끊김';
    $('#rcState').textContent = HS.ros.robotStatus() === '-' ? '수신 전' : HS.ros.robotStatus() === 'busy' ? 'busy (관리자 동작 중)' : HS.ros.robotStatus();
    const L = probe.listeners, S = probe.stopVisible;
    $('#rcNode').textContent = !conn || L == null ? '모름' : L ? `${L}개` : '없음';
    $('#rcNode').classList.toggle('bad', conn && L === 0);
    $('#rcNode').title = L === 0 ? '로봇 노드가 꺼져 있어 명령을 받을 곳이 없습니다' : '';
    $('#rcSrv').textContent = !conn || S == null ? '모름' : S ? '있음' : '안 보임';
    $('#rcSrv').classList.toggle('bad', conn && S === false);
    $('#rcSrv').title = S === false ? `${HS.CONFIG.STOP_SERVICE.name}가 없습니다: 두산 드라이버가 꺼졌거나 이름공간이 다름` : '';
    $('#rcStop').disabled = !conn;
    $$('#apage-robot .rc-btn').forEach((b) => {
      const c = b.dataset.cmd;
      b.disabled = !conn || noNode() || (!ALWAYS.includes(c) && (writing() || !!pending));
      b.classList.toggle('busy', !!pending && pending.cmd === c);
    });
  }

  /** 조작 버튼: (필요하면 확인 창) → /admin_cmd 발행 → 움직이는 명령이면 결과를 기다리며 다른 버튼을 막는다 */
  async function send(cmd) {
    if (CONFIRM[cmd] && !(await HS.ui.confirm(...CONFIRM[cmd]))) return;
    if (!ALWAYS.includes(cmd) && (writing() || pending)) { HS.ui.toast('로봇이 다른 일을 하는 중입니다', 'warn'); return; }
    if (noNode()) { HS.ui.toast('명령을 받을 로봇 노드가 없습니다 (노드가 켜져 있는지 확인)', 'warn'); return; }
    const id = HS.ros.sendAdminCmd(cmd);
    if (id == null) { HS.ui.toast('rosbridge 연결이 없어 보내지 못했습니다', 'warn'); return; }
    addLog(cmd, 'sent');
    if (!ALWAYS.includes(cmd)) {
      pending = { id, cmd, timer: setTimeout(() => {
        addLog(cmd, 'timeout', `${HS.CONFIG.ADMIN_CMD_TIMEOUT_MS / 1000}초 안에 결과 없음 — 로봇 노드·펜던트 확인`);
        timedOut.add(id);
        pending = null; onRosStatus();
      }, HS.CONFIG.ADMIN_CMD_TIMEOUT_MS) };
    }
    onRosStatus();
  }

  /** 정지 버튼: 로봇 노드에 stop(남은 순서 버림) + 두산 정지 서비스 직접 호출. 서비스가 실패하면 펜던트 경고 */
  async function stop() {
    HS.ros.sendAdminCmd('stop');                 // 로봇 노드: 남은 순서 중단
    const r = await HS.ros.callStop();           // 드라이버: 지금 동작 정지
    addLog('stop', r.ok ? 'ok' : 'fail', r.ok ? '정지 서비스 응답' : r.msg);
    if (!r.ok) { showAlert(r.msg); HS.ui.toast('정지 실패! 펜던트·비상정지 버튼을 누르세요', 'warn'); }
    else { hideAlert(); HS.ui.toast('정지했습니다. 주변을 확인한 뒤 "위로 올리기" → "홈 이동" 순서로 복구하세요.'); }
    if (pending) { clearTimeout(pending.timer); pending = null; }
    onRosStatus();
  }

  /** 정지 실패 원인 → 할 일 (QA 2026-12-14: rosbridge를 ws_dsr 없이 띄워 dsr_msgs2를 못 찾은 경우가 실제로 있었음) */
  function stopHint(msg) {
    const m = String(msg || '');
    if (/rosbridge 연결 없음/.test(m)) return 'rosbridge가 꺼져 있습니다. rosbridge를 다시 띄우세요.';
    if (/dsr_msgs2|No module|Unable to (load|import)/i.test(m)) {
      return 'rosbridge가 두산 메시지(dsr_msgs2)를 모릅니다. ws_dsr를 source한 터미널에서 rosbridge를 다시 띄우세요.';
    }
    if (probe.stopVisible === false || /does not exist|not found/i.test(m)) return '정지 서비스가 보이지 않습니다. 두산 드라이버가 꺼졌거나 이름공간이 다릅니다 (config.js STOP_SERVICE).';
    if (/응답 없음/.test(m)) return '두산 드라이버가 응답하지 않습니다. 드라이버·로봇 연결을 확인하세요.';
    return '두산 드라이버·rosbridge 터미널의 오류를 확인하세요.';
  }

  function showAlert(msg) {
    const a = $('#rcAlert');
    a.innerHTML = '<button type="button" aria-label="닫기">✕</button><b>정지 실패: 지금 펜던트·비상정지 버튼을 누르세요</b><br>'
      + `${esc(stopHint(msg))}<br><span class="muted">원인: ${esc(msg)}</span>`;
    a.hidden = false;
    a.querySelector('button').addEventListener('click', hideAlert);
  }
  function hideAlert() { $('#rcAlert').hidden = true; }

  /** 로봇 노드·정지 서비스 조회 (이 페이지가 보이는 동안 2초마다) */
  async function refreshProbe() {
    if (!shown()) return;
    if (HS.ros.state() !== 'connected') { probe = { listeners: null, stopVisible: null }; onRosStatus(); return; }
    const prev = probe;
    probe = await HS.ros.probe();
    if (prev.listeners !== 0 && probe.listeners === 0) addLog('info', 'info', '명령 받는 로봇 노드 없음 → 버튼 막음');
    if (prev.stopVisible !== false && probe.stopVisible === false) addLog('info', 'info', `정지 서비스 안 보임: ${HS.CONFIG.STOP_SERVICE.name}`);
    onRosStatus();
  }

  /**
   * 로봇 노드의 결과 (/admin_result). 기다리던 명령(같은 id, 옛 노드면 같은 cmd)이면 pending을 푼다.
   * 응답 없음으로 끝낸 명령의 결과가 늦게 오면 '늦은 결과'로 기록만 한다.
   */
  function onResult(r) {
    if (!r) return;
    const mine = pending && (r.id === pending.id || (r.id == null && r.cmd === pending.cmd));
    const late = r.id != null && timedOut.delete(r.id);    // 응답 없음으로 끝낸 뒤에 온 결과
    const pre = (late ? '늦은 결과 (응답 없음 처리 뒤 도착): ' : '') + (r.cmd === 'stop' ? '로봇 노드: ' : '');
    addLog(r.cmd || (pending && pending.cmd) || '?', r.ok === false ? 'fail' : 'ok', pre + (r.msg || ''));
    if (r.ok === false) HS.ui.toast(`${LABEL[r.cmd] || r.cmd} 실패: ${r.msg || ''}`, 'warn');
    if (mine) { clearTimeout(pending.timer); pending = null; }
    onRosStatus();
  }

  function renderPreview() {
    const el = $('#rcText');
    const clean = el.value.replace(/[^가-힣 ]/g, '');      // 로봇이 쓸 수 있는 글자(완성형 한글·띄어쓰기)만
    if (clean !== el.value) el.value = clean;
    const t = clean.trim().replace(/\s+/g, ' ');
    HS.ui.setPaper($('#rcPaper'), t, { guides: 'full' });
    const L = HS.paper.layout();
    const n = HS.paper.countCells(t);
    const r = HS.paper.arrange(t);              // 로봇 paper_layout.arrange()와 같은 배치 (가운데 정렬)
    const lines = r.lines.map((s, i) => `${i + 1}줄 「${s}」`).join(' · ');
    const err = n > L.max ? `넘침: 최대 ${L.max}칸` : (!r.ok ? r.errors.join(', ') : '');
    $('#rcInfo').innerHTML = n
      ? `${n}칸 / 최대 ${L.max}칸 · ${lines}${r.wrap === 'char' ? ' (어절로는 3줄을 넘어 글자 단위로 나눔)' : ''}`
        + (err ? ` · <b class="err-inline">${err} → 로봇이 거절합니다</b>` : '')
      : `칸 ${L.cell} mm · 최대 ${L.rows}줄 · 띄어쓰기 포함 최대 ${L.max}칸. 띄어쓰기 기준으로 줄을 나누고 가운데 정렬합니다 (로봇 write_text.py 기본 배치와 같음).`;
  }

  return {
    init() {
      $$('#apage-robot .rc-btn').forEach((b) => b.addEventListener('click', () => send(b.dataset.cmd)));
      $('#rcStop').addEventListener('click', stop);
      // Esc = 정지 (이 페이지가 보일 때만. 확인 창이 떠 있으면 그 창이 Esc를 먼저 가져감 → 창만 닫힘)
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && shown() && HS.ros.state() === 'connected') { e.preventDefault(); stop(); }
      });
      setInterval(refreshProbe, 2000);
      $('#rcText').addEventListener('input', (e) => { if (!e.isComposing) renderPreview(); });
      $('#rcText').addEventListener('compositionend', renderPreview);
      HS.ros.on('admin', onResult);
      HS.ros.on('robot', onRosStatus);
      renderLog();
    },
    enter() { onRosStatus(); renderPreview(); refreshProbe(); },
    onRosStatus,
    renderPreview,
    /** 결과를 기다리는 관리자 명령이 있음 (사용자 모드 복귀·관람객 전송을 막는 데 씀) */
    busy: () => !!pending,
  };
})();
