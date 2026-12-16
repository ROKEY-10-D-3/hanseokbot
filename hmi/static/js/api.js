/*
 * api.js — DB 서버(server.py) REST API 호출 모음
 *
 * 화면 코드는 fetch를 직접 쓰지 않고 HS.api.xxx()만 부른다.
 * 서버가 꺼지면 HS.api.onServerDown 콜백을 부르고(→ lock.js가 잠금), 다시 살아나면 onServerUp을 부른다.
 */
window.HS = window.HS || {};

HS.api = (function () {
  const base = () => HS.CONFIG.API_BASE || '';
  let serverUp = true;

  /** 공통 요청 함수. 실패하면 예외를 던진다. */
  async function request(method, path, body, optional = false) {
    const opt = { method, headers: {} };
    if (body !== undefined) {
      opt.headers['Content-Type'] = 'application/json';
      opt.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(base() + path, opt);
    } catch (e) {
      // 새로고침으로 취소된 미리보기 한 건은 서버 장애로 확정하지 않는다.
      // 실제 장애는 주기적인 health 요청과 기록 요청에서 감지한다.
      if (!optional) markDown();
      throw new Error('서버에 연결할 수 없습니다');
    }
    markUp();
    if (!res.ok) {
      let msg = res.status + '';
      try { msg = (await res.json()).detail || msg; } catch (_) {}
      const err = new Error(msg);
      err.status = res.status;            // 서버가 답한 오류(4xx·5xx). 네트워크 오류는 status 없음
      throw err;
    }
    return res.json();
  }

  function markDown() {
    if (serverUp) { serverUp = false; api.onServerDown && api.onServerDown(); }
  }
  function markUp() {
    if (!serverUp) { serverUp = true; api.onServerUp && api.onServerUp(); }
  }

  /** 서버가 살아 있는지 주기적으로 확인한다 (config.SERVER_PING_MS 간격). */
  function startHealthCheck() {
    const ping = () => request('GET', '/api/health').then((h) => api.onHealth && api.onHealth(h)).catch(() => {});
    ping();
    setInterval(ping, HS.CONFIG.SERVER_PING_MS);
  }

  const api = {
    onServerDown: null,
    onServerUp: null,
    onHealth: null,                  // 서버 확인 응답 {ok, mode}
    isServerUp: () => serverUp,
    startHealthCheck,
    health:        ()          => request('GET', '/api/health'),

    // PyQt 관리자 로봇 조작 앱 켜기·끄기 (관리자 페이지에 있는 동안만)
    adminQt:       (action)    => request('POST', '/api/admin-qt/' + action),   // start / ping / stop (PyQt 관리자 앱)
    adminQtStatus: ()          => request('GET', '/api/admin-qt'),

    // 추천 문구
    phrases:       ()          => request('GET', '/api/phrases'),
    addPhrase:     (d)         => request('POST', '/api/phrases', d),
    updatePhrase:  (id, d)     => request('PUT', '/api/phrases/' + id, d),
    deletePhrase:  (id)        => request('DELETE', '/api/phrases/' + id),
    // K-스타 이름
    stars:         ()          => request('GET', '/api/stars'),
    addStar:       (d)         => request('POST', '/api/stars', d),
    updateStar:    (id, d)     => request('PUT', '/api/stars/' + id, d),
    deleteStar:    (id)        => request('DELETE', '/api/stars/' + id),
    // 예외 글자
    exceptions:    ()          => request('GET', '/api/exceptions'),
    addException:  (ch)        => request('POST', '/api/exceptions', { ch }),
    deleteException:(id)       => request('DELETE', '/api/exceptions/' + id),
    // 붓펜 횟수
    penCount:      ()          => request('GET', '/api/pen-count'),
    penIncrement:  ()          => request('POST', '/api/pen-count/increment'),
    penReset:      ()          => request('POST', '/api/pen-count/reset'),
    // 기록
    logs:          (kind, limit = 200) => request('GET', `/api/logs?kind=${kind}&limit=${limit}`),
    startLog:      (mode, text)        => request('POST', '/api/write-session', { mode, text }),
    finishLog:     (id, result, detail = '') => request('PUT', '/api/logs/' + id, { result, detail }),
    csvUrl:        ()          => base() + '/api/logs.csv',
    stats:         ()          => request('GET', '/api/stats'),
    textPreview:   (text)      => request('GET', '/api/text-preview?text=' + encodeURIComponent(text), undefined, true),
    // 붓 초상화 (portrait_api.py): 세션 = 이름 + 토큰. 사진은 웹캠(photo) 또는 휴대폰 QR로 들어온다
    portraitStatus: ()         => request('GET', '/api/portrait/status'),
    portraitLayout: (name)     => request('GET', '/api/portrait/layout?name=' + encodeURIComponent(name)),
    portraitStart: (name)      => request('POST', '/api/portrait/sessions', { name }),
    portraitGet:   (t)         => request('GET', '/api/portrait/sessions/' + t),
    portraitClose: (t)         => request('DELETE', '/api/portrait/sessions/' + t),
    portraitDraw:  (t)         => request('POST', '/api/portrait/sessions/' + t + '/draw'),   // 그리기 시작: 이 사진만 작업 파일로 남김
    /** 웹캠 사진(Blob, JPEG)을 보내고 변환 결과 상태를 받는다 (약 1초) */
    async portraitLive(blob) {                            // 카메라 미리보기 한 장 → 먹 그림 Blob, 없으면 null
      const res = await fetch(base() + '/api/portrait/live', { method: 'POST', body: blob });
      return res.status === 200 ? res.blob() : null;
    },
    async portraitPhoto(t, blob, shown = false) {
      let res;
      try { res = await fetch(base() + '/api/portrait/sessions/' + t + '/photo' + (shown ? '?shown=1' : ''), { method: 'POST', body: blob }); } catch (e) {
        markDown(); throw new Error('서버에 연결할 수 없습니다');
      }
      markUp();
      const d = await res.json().catch(() => ({}));
      if (!res.ok) { const err = new Error(d.detail || res.status + ''); err.status = res.status; throw err; }
      return d;
    },
    // 잠금
    getLock:       ()          => request('GET', '/api/lock'),
    setLock:       (reason, detail = '', since = null) => request('POST', '/api/lock', { reason, detail, since }),
    releaseLock:   ()          => request('POST', '/api/lock/release'),
  };
  return api;
})();
