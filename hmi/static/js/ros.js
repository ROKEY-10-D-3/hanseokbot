/*
 * ros.js — 로봇과 주고받는 부분. 웹 서버의 게이트웨이(WebSocket /ws/robot, hmi/ros_gateway.py)와만 말한다 (12/18).
 *
 * - 브라우저는 ROS를 모른다. 서버가 rclpy로 로봇 노드와 통신한다 (Action write_job, 없으면 토픽). rosbridge·roslib 필요 없음.
 * - 끊기면 config.RECONNECT_MS마다 다시 연결한다. 연결하면 서버가 지금 상태(연결·상세·로봇 상태·낙하)를 먼저 보낸다.
 * - 다른 화면 코드는 예전과 같은 이름으로 쓴다: HS.ros.on('이벤트', 함수), sendWriteText, sendPortrait …
 *
 * 이벤트 이름 (서버 {"evt","arg"}와 같음)
 *   'status'   (state)  연결 상태: 'connected' | 'disconnected' | 'reconnecting'  (서버와 연결 + 서버의 로봇 쪽 연결)
 *   'progress' (n)      완료한 글자 수 (공백 제외)
 *   'detail'   (obj)    로봇 상세 상태 (획 수 stroke/strokes, 쓰는 글자 cur_char_*, 오류 error)
 *   'done'     (ok)     이 화면이 보낸 작업의 끝 (true 성공 / false 실패)
 *   'rejected' (why)    움직이기 전에 거절 (잠그지 않음)
 *   'pen'      (bool)   true면 붓펜 낙하
 *   'robot'    (str)    'idle' | 'writing' | 'busy'(관리자 동작 중) | 'error'  (1초마다)
 *
 * 관리자 '로봇 조작'은 웹이 아니라 PyQt 앱(hmi/admin_qt)이 rclpy로 직접 한다.
 */
window.HS = window.HS || {};

HS.ros = (function () {
  const listeners = {};
  let ws = null;
  let state = 'disconnected';
  let open = false;            // 서버와 WebSocket 연결
  let link = 'disconnected';   // 서버의 로봇 쪽 연결 (서버가 'status'로 알려 줌)
  let everConnected = false;
  let retryTimer = null;
  let robotStatus = '-';
  let penDropAt = 0;           // 마지막 낙하 true 수신 시각 (로봇 노드는 다시 집을 때까지 1초마다 true를 보냄)
  let lastDetail = null;

  function on(evt, fn) { (listeners[evt] = listeners[evt] || []).push(fn); }
  function emit(evt, arg) { (listeners[evt] || []).forEach((fn) => { try { fn(arg); } catch (e) { console.error(e); } }); }

  function setState(s) {
    if (state === s) return;
    state = s;
    if (s === 'connected') everConnected = true;
    emit('status', s);
  }
  function refresh() { setState(open && link === 'connected' ? 'connected' : 'disconnected'); }

  function url() {
    if (HS.CONFIG.GATEWAY_URL) return HS.CONFIG.GATEWAY_URL;
    return `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/robot`;
  }

  /** 서버에 연결한다. 실패·끊김 시 scheduleRetry()가 다시 부른다. */
  function connect() {
    clearTimeout(retryTimer);
    if (ws) { try { ws.onclose = null; ws.close(); } catch (_) {} }
    try { ws = new WebSocket(url()); } catch (e) { console.error('[ros]', e); scheduleRetry(); return; }
    ws.onopen = () => { open = true; console.info('[ros] 게이트웨이 연결됨', url()); refresh(); };
    ws.onmessage = (m) => {
      let d;
      try { d = JSON.parse(m.data); } catch (_) { return; }
      const arg = d.arg;
      switch (d.evt) {
        case 'status': link = String(arg); refresh(); break;
        case 'robot': robotStatus = String(arg); emit('robot', robotStatus); break;
        case 'detail': if (arg && typeof arg === 'object') { lastDetail = arg; emit('detail', arg); } break;
        case 'progress': emit('progress', Number(arg)); break;
        case 'done': emit('done', !!arg); break;
        case 'rejected': emit('rejected', String(arg)); break;
        case 'pen': penDropAt = arg ? Date.now() : 0; emit('pen', !!arg); break;
        case 'sent':                                      // 서버가 로봇 쪽으로 못 보냄 → 쓰는 중으로 멈춰 있지 않게 거절로 (12/18 검토)
          if (arg && arg.ok === false && (arg.op === 'write_text' || arg.op === 'portrait')) emit('rejected', '로봇 쪽 연결 없음');
          break;
        default: break;
      }
    };
    ws.onerror = () => { /* onclose가 이어서 옴 */ };
    ws.onclose = () => { open = false; link = 'disconnected'; refresh(); scheduleRetry(); };
  }

  function scheduleRetry() {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => { setState('reconnecting'); connect(); }, HS.CONFIG.RECONNECT_MS);
  }

  function send(obj) {
    if (state !== 'connected' || !ws || ws.readyState !== WebSocket.OPEN) return false;
    ws.send(JSON.stringify(obj));
    return true;
  }

  /** 로봇에게 쓸 글자를 보낸다 (공백 포함 그대로). 연결이 안 되어 있으면 false. */
  function sendWriteText(text) { return send({ op: 'write_text', text }); }

  /** 붓 초상화 작업 {"id","name","total","job"}. 진행률·완료는 글씨와 같은 이벤트로 돌아온다. */
  function sendPortrait(obj) { return send({ op: 'portrait', msg: obj }); }

  return {
    connect, on, sendWriteText, sendPortrait,
    state: () => state,
    everConnected: () => everConnected,
    robotStatus: () => robotStatus,
    /** 붓펜 낙하 신호가 아직 오는지 (최근 PEN_DROP_FRESH_MS 안에 true를 받았으면 true) */
    penDropped: () => !!penDropAt && Date.now() - penDropAt < (HS.CONFIG.PEN_DROP_FRESH_MS || 3000),
    lastDetail: () => lastDetail,
  };
})();
