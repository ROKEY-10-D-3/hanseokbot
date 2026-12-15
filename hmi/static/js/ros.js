/*
 * ros.js — rosbridge(웹소켓)로 ROS2 토픽을 주고받는 부분
 *
 * - roslibjs(ROSLIB)로 config.ROSBRIDGE_URL에 연결한다.
 * - 끊기면 config.RECONNECT_MS(5초)마다 다시 연결을 시도한다.
 * - 로봇 → 웹 토픽을 받으면 HS.ros.on('이벤트', 함수)로 등록한 함수를 부른다.
 *
 * 이벤트 이름
 *   'status'   (state)  연결 상태: 'connected' | 'disconnected' | 'reconnecting'
 *   'progress' (n)      /write_progress — 완료한 글자 수 (공백 제외)
 *   'done'     (ok)     /write_done     — 쓰기 끝 (true 성공 / false 실패)
 *   'pen'      (bool)   /pen_dropped    — true면 붓펜 낙하
 *   'robot'    (str)    /robot_status   — 'idle' | 'writing' | 'busy'(관리자 동작 중) | 'error'
 *   'admin'    (obj)    /admin_result   — 관리자 명령 결과 {id, cmd, ok, msg}
 *
 * 관리자 '로봇 조작'
 *   HS.ros.sendAdminCmd(cmd)  /admin_cmd 로 {"id":n,"cmd":cmd} 발행 → id (연결 안 됐으면 null)
 *   HS.ros.callStop()         두산 드라이버 정지 서비스(config STOP_SERVICE) 호출 → Promise<{ok, msg}>
 *   HS.ros.probe()            명령을 받을 로봇 노드 수·정지 서비스가 보이는지 → Promise<{listeners, stopVisible}>
                              (rosbridge에 딸린 rosapi로 조회. 조회가 안 되면 null = 모름)
 */
window.HS = window.HS || {};

HS.ros = (function () {
  const listeners = {};
  let ros = null;
  let topics = {};
  let state = 'disconnected';
  let everConnected = false;
  let retryTimer = null;
  let robotStatus = '-';

  /** 이벤트 함수 등록 */
  function on(evt, fn) { (listeners[evt] = listeners[evt] || []).push(fn); }
  function emit(evt, arg) { (listeners[evt] || []).forEach((fn) => { try { fn(arg); } catch (e) { console.error(e); } }); }

  function setState(s) {
    if (state === s) return;
    state = s;
    emit('status', s);
  }

  /** rosbridge에 연결한다. 실패·끊김 시 scheduleRetry()가 다시 부른다. */
  function connect() {
    clearTimeout(retryTimer);
    if (typeof ROSLIB === 'undefined') {
      console.error('[ros] roslibjs를 불러오지 못했습니다 (CDN·vendor 모두 실패)');
      setState('disconnected');
      return;
    }
    if (ros) { try { ros.close(); } catch (_) {} }
    ros = new ROSLIB.Ros({ url: HS.CONFIG.ROSBRIDGE_URL });

    ros.on('connection', () => {
      everConnected = true;
      setupTopics();
      setState('connected');
      console.info('[ros] 연결됨', HS.CONFIG.ROSBRIDGE_URL);
    });
    ros.on('error', () => { /* close 이벤트가 이어서 오므로 거기서 처리 */ });
    ros.on('close', () => {
      topics = {};
      setState('disconnected');
      scheduleRetry();
    });
  }

  function scheduleRetry() {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => { setState('reconnecting'); connect(); }, HS.CONFIG.RECONNECT_MS);
  }

  /** 토픽 객체를 만들고 구독한다. 토픽명·타입은 config.js의 TOPICS에서 가져온다. */
  function setupTopics() {
    const T = HS.CONFIG.TOPICS;
    const mk = (t) => new ROSLIB.Topic({ ros, name: t.name, messageType: t.type });

    topics.writeText = mk(T.WRITE_TEXT);
    topics.writeText.advertise();

    topics.progress = mk(T.WRITE_PROGRESS);
    topics.progress.subscribe((m) => emit('progress', Number(m.data)));

    topics.done = mk(T.WRITE_DONE);
    topics.done.subscribe((m) => emit('done', !!m.data));

    topics.pen = mk(T.PEN_DROPPED);
    topics.pen.subscribe((m) => emit('pen', !!m.data));

    topics.status = mk(T.ROBOT_STATUS);
    topics.status.subscribe((m) => { robotStatus = String(m.data); emit('robot', robotStatus); });

    if (T.DRAW_PORTRAIT) {
      topics.portrait = mk(T.DRAW_PORTRAIT);
      topics.portrait.advertise();
    }

    topics.adminCmd = mk(T.ADMIN_CMD);
    topics.adminCmd.advertise();

    topics.adminResult = mk(T.ADMIN_RESULT);
    topics.adminResult.subscribe((m) => {
      let r;
      try { r = JSON.parse(m.data); } catch (_) { r = { ok: null, msg: String(m.data) }; }   // JSON이 아니면 글자 그대로 표시
      emit('admin', r);
    });
  }

  let cmdSeq = 0;
  /**
   * 관리자 명령 발행: data = JSON {"id", "cmd"}. 로봇 노드는 같은 id로 ADMIN_RESULT를 보낸다.
   * id로 짝을 맞추므로 결과가 늦게 와도(응답 없음 뒤) 어느 명령의 결과인지 알 수 있다.
   */
  function sendAdminCmd(cmd) {
    if (state !== 'connected' || !topics.adminCmd) return null;
    const id = Date.now() * 10 + (cmdSeq++ % 10);   // 새로고침해도 겹치지 않게
    topics.adminCmd.publish(new ROSLIB.Message({ data: JSON.stringify({ id, cmd }) }));
    return id;
  }

  /**
   * 정지 서비스 호출. 우리 로봇 노드를 거치지 않고 두산 드라이버 서비스를 바로 부른다
   * → 로봇 노드가 멈췄거나 바쁜 상태여도 정지는 간다.
   * rosbridge가 서비스 타입(dsr_msgs2)을 알아야 하므로 rosbridge는 ws_dsr를 source한 터미널에서 띄운다.
   * 5초 안에 응답이 없으면 실패로 본다 (화면이 '펜던트·비상정지 버튼' 경고를 띄움).
   */
  function callStop() {
    return new Promise((resolve) => {
      if (state !== 'connected' || !ros) return resolve({ ok: false, msg: 'rosbridge 연결 없음' });
      const S = HS.CONFIG.STOP_SERVICE;
      const srv = new ROSLIB.Service({ ros, name: S.name, serviceType: S.type });
      const t = setTimeout(() => resolve({ ok: false, msg: `${S.name} 응답 없음 (5초)` }), 5000);
      srv.callService(new ROSLIB.ServiceRequest(S.request),
        (res) => { clearTimeout(t); resolve({ ok: res.success !== false, msg: JSON.stringify(res) }); },
        (err) => { clearTimeout(t); resolve({ ok: false, msg: String(err) }); });
    });
  }

  /** rosapi 서비스 하나 호출 (2초 안에 응답 없으면 null) */
  function rosapi(name, type, req) {
    return new Promise((resolve) => {
      if (state !== 'connected' || !ros) return resolve(null);
      const srv = new ROSLIB.Service({ ros, name, serviceType: type });
      const t = setTimeout(() => resolve(null), 2000);
      srv.callService(new ROSLIB.ServiceRequest(req),
        (res) => { clearTimeout(t); resolve(res); },
        () => { clearTimeout(t); resolve(null); });
    });
  }

  /**
   * 로봇 조작 전에 확인 (PyQt 관리자 앱에 있던 기능을 옮김, 2026-12-14)
   *  listeners   = /admin_cmd를 구독하는 노드 수. 0이면 명령을 보내도 받을 노드가 없다(로봇 노드가 꺼짐).
   *                `ros2 topic echo`의 숨은 노드(_ros2cli_…)는 rosapi가 빼고 돌려주므로 세지 않는다 (QA 2026-12-14).
   *  stopVisible = 정지 서비스(config STOP_SERVICE)가 서비스 목록에 있는지. false면 드라이버가 꺼졌거나 이름공간이 다름.
   * rosapi가 없는 rosbridge(직접 만든 가짜 등)면 둘 다 null(모름)이고, 화면은 막지 않는다.
   */
  async function probe() {
    const [subs, srvs] = await Promise.all([
      rosapi('/rosapi/subscribers', 'rosapi_msgs/srv/Subscribers', { topic: HS.CONFIG.TOPICS.ADMIN_CMD.name }),
      rosapi('/rosapi/services', 'rosapi_msgs/srv/Services', {}),
    ]);
    return {
      listeners: subs && Array.isArray(subs.subscribers) ? subs.subscribers.length : null,
      stopVisible: srvs && Array.isArray(srvs.services) ? srvs.services.includes(HS.CONFIG.STOP_SERVICE.name) : null,
    };
  }

  /**
   * 로봇에게 쓸 글자를 보낸다. (std_msgs/String, data = 한글 문자열, 공백 포함 그대로)
   * 연결이 안 되어 있으면 false.
   */
  function sendWriteText(text) {
    if (state !== 'connected' || !topics.writeText) return false;
    topics.writeText.publish(new ROSLIB.Message({ data: text }));
    return true;
  }

  /** 붓 초상화 작업 보내기 (JSON 문자열). 진행률·완료는 글씨와 같은 토픽으로 돌아온다. */
  function sendPortrait(obj) {
    if (state !== 'connected' || !topics.portrait) return false;
    topics.portrait.publish(new ROSLIB.Message({ data: JSON.stringify(obj) }));
    return true;
  }

  return {
    connect, on, sendWriteText, sendPortrait, sendAdminCmd, callStop, probe,
    state: () => state,
    everConnected: () => everConnected,
    robotStatus: () => robotStatus,
  };
})();
