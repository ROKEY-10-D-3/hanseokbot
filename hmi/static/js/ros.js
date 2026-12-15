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
 *   'detail' (obj)      /robot_detail — 로봇 상세 상태 JSON (획 수 stroke/strokes, 쓰는 글자 cur_char_*)
 *   'done'     (ok)     /write_done     — 쓰기 끝 (true 성공 / false 실패)
 *   'rejected' (why)    /write_rejected — 움직이기 전에 거절 (잠그지 않음)
 *   'pen'      (bool)   /pen_dropped    — true면 붓펜 낙하
 *   'robot'    (str)    /robot_status   — 'idle' | 'writing' | 'busy'(관리자 동작 중) | 'error'
 *
 * 관리자 '로봇 조작'(/admin_cmd·/admin_result·정지 서비스)은 웹이 아니라 PyQt 앱(hmi/admin_qt)이 rclpy로 직접 한다.
 * 웹은 /robot_status의 'busy'만 보고 관람객 작성·관리자 복귀를 막는다.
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
  let penDropAt = 0;          // 마지막 /pen_dropped = true 수신 시각 (로봇 노드는 다시 집을 때까지 1초마다 true를 보냄)
  let lastDetail = null;      // 마지막 /robot_detail (상태 이름·오류 문구)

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

    if (T.WRITE_REJECTED) {                              // 로봇이 움직이기 전에 거절 (글자 데이터 없음, 관리자 동작 중 등)
      topics.rejected = mk(T.WRITE_REJECTED);
      topics.rejected.subscribe((m) => emit('rejected', String(m.data)));
    }

    if (T.ROBOT_DETAIL) {                                // 획 단위 진행 (없거나 JSON이 깨지면 글자 단위 진행만 씀)
      topics.detail = mk(T.ROBOT_DETAIL);
      topics.detail.subscribe((m) => { try { lastDetail = JSON.parse(m.data); emit('detail', lastDetail); } catch (e) { /* 무시 */ } });
    }

    topics.pen = mk(T.PEN_DROPPED);
    topics.pen.subscribe((m) => { penDropAt = m.data ? Date.now() : 0; emit('pen', !!m.data); });

    topics.status = mk(T.ROBOT_STATUS);
    topics.status.subscribe((m) => { robotStatus = String(m.data); emit('robot', robotStatus); });

    if (T.DRAW_PORTRAIT) {
      topics.portrait = mk(T.DRAW_PORTRAIT);
      topics.portrait.advertise();
    }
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
    connect, on, sendWriteText, sendPortrait,
    state: () => state,
    everConnected: () => everConnected,
    robotStatus: () => robotStatus,
    /** 붓펜 낙하 신호가 아직 오는지 (최근 PEN_DROP_FRESH_MS 안에 true를 받았으면 true) */
    penDropped: () => !!penDropAt && Date.now() - penDropAt < (HS.CONFIG.PEN_DROP_FRESH_MS || 3000),
    lastDetail: () => lastDetail,
  };
})();
