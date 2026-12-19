/*
 * screens/writing.js — ④ 작성 중 화면 + '한 번 쓰기' 흐름 전체
 *
 * 흐름 (HS.writing.start(job)이 시작점)
 *   1) 잠금·연결 확인 → 2) 시연 모드만 DB에 작성 기록 생성 → 3) /write_text 발행
 *   4) 작성 중 화면: 흐린 밑글씨 위에 /write_progress(완료 글자 수)만큼 먹색으로 채움
 *   5) /write_done 수신 → 붓펜 횟수 +1, 기록 결과 저장 → 성공이면 완성 화면, 실패면 잠금
 *      /write_rejected 수신(움직이기 전 거절) → 잠그지 않고 안내 후 첫 화면, 붓펜 횟수 그대로
 *      로봇이 긋는 중인 획은 대략의 시간(서버 timing = 속도·내리기·들기)에 맞춰 시작점부터 그려 나간다 (12/16).
 *      붓의 실제 위치가 아니라 어림값이고, 획 완료 신호가 올 때마다 맞춘다. 먼저 다 그리면 신호를 기다린다.
 *   ※ 쓰는 동안 busy=true → 새 전송 막음(중복 전송 방지)
 *   ※ WRITE_TIMEOUT_MS 안에 완료 신호가 없으면 'timeout' 잠금
 *   ※ 잠금으로 끊긴 작업은 남겨 두고, 풀릴 때 다시 붙기 / 완성 화면 / '다시 하기·처음으로' 중 하나 (rejoin·pendingRetry·retry, 12/19)
 *
 * job 객체: { mode:'name'|'word'|'star'|'portrait', text, pron, meaning, proverb?, proverbEn?, proverbKind?, portrait? }
 *   mode 'portrait'(붓 초상화): text = 이름, portrait = hmi/portrait.py job. /draw_portrait로 보내고
 *   진행률 n = 그린 획 수(+ 이름 글자 수), 끝 = portrait.total. 타임아웃은 PORTRAIT.TIMEOUT_MS
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.writing = (function () {
  const { $, $$ } = HS.ui;
  const LS_JOB = 'hanseokbot.job';   // 진행 중 작업 (새로고침해도 이어서 기다리고, 다시 보내지 않기 위해)
  let job = null;
  let busy = false;
  let preparing = null;  // DB 요청 중인 작업만 식별
  let logId = null;
  let total = 0;
  let strokeView = null;               // 마지막 robot_detail (획 단위 표시). null = 글자 단위
  let timeoutTimer = null;
  let orphan = null;                 // 잠금으로 끊긴 작업 {logId}. 로봇이 나중에 write_done을 보내면 붓펜 횟수만 센다.
  let lastDone = null;               // 마지막으로 완료한 작업 {job, at} — 관리자에서 돌아올 때 완성 화면을 보여 주려고
  let expectResult = false;          // 복원했거나 로봇에서 작업 진행을 확인함
  let idleTimer = null;
  let rejoined = '';                 // 잠금 뒤 다시 붙은 작업이면 그 잠금 사유 (완료 기록에 남김)

  /* ── 잠금으로 끊긴 작업 (12/19 사용자: 문제가 풀리면 '다시 하기 / 처음으로'를 고르게) ──
   * 잠금이 쓰던 작업을 끝내면(abort) 그 작업을 localStorage에 남긴다. 관람객 화면으로 돌아갈 때(app.js land)
   *   - 로봇이 아직 그 작업을 쓰는 중(robot_status writing, 끝 신호 없음)이면 → 작성 중 화면에 다시 붙는다(rejoin)
   *   - 잠긴 사이 성공 신호가 왔으면 → 완성 화면
   *   - 아니면 → 첫 화면 위에 '다시 하기 / 처음으로'. 다시 하기 = 같은 주문을 처음부터 새로 보냄
   *     (로봇 노드가 CHECK → 펜 집기부터 다시 한다. 이어 쓰기는 로봇 노드에 아직 없음, docs/FSM_DESIGN.md 2절 '구현 계획')
   */
  const LS_RETRY = 'hanseokbot.interrupted';
  const RETRY_KEEP_MS = 30 * 60 * 1000;    // 이보다 오래된 끊긴 작업은 묻지 않는다
  function loadInterrupted() { try { return JSON.parse(localStorage.getItem(LS_RETRY)); } catch (_) { return null; } }
  function saveInterrupted(v) {
    if (v) localStorage.setItem(LS_RETRY, JSON.stringify(v)); else localStorage.removeItem(LS_RETRY);
  }

  /* ── 나중에 보내기 대기열 (localStorage) ──
   * DB 서버가 꺼진 사이 끝난 작업의 '기록 마무리'와 '붓펜 +1'을 버리지 않고 쌓아 두었다가,
   * 서버가 다시 살아나면(app.js onServerUp)·부팅할 때·다음 작업을 시작하기 전에 순서대로 보낸다.
   * 한 항목이 성공하면 바로 대기열에서 지우므로 같은 붓펜 +1이 두 번 반영되지 않는다.
   */
  const LS_PENDING = 'hanseokbot.pending';
  function loadPending() { try { return JSON.parse(localStorage.getItem(LS_PENDING)) || []; } catch (_) { return []; } }
  function savePending(q) { if (q.length) localStorage.setItem(LS_PENDING, JSON.stringify(q)); else localStorage.removeItem(LS_PENDING); }
  function enqueue(item) { const q = loadPending(); q.push(item); savePending(q); }

  async function sendPending(it) {
    if (it.type === 'log') await HS.api.finishLog(it.logId, it.result, it.detail);
    if (it.type === 'pen') HS.app.updatePenIndicator((await HS.api.penIncrement()).count);
  }

  let flushing = null;
  /** 대기열을 순서대로 보낸다. 다 보냈으면 true, 서버가 아직 꺼져 있으면 false. */
  function flushPending() {
    if (flushing) return flushing;
    flushing = (async () => {
      while (loadPending().length) {
        const it = loadPending()[0];
        try { await sendPending(it); } catch (e) {
          if (e.status == null || e.status >= 500) return false;    // 서버 꺼짐·서버 오류 → 다음에 다시
          console.warn('[writing] 대기열 항목 버림 (서버가 거부)', it, e.message);   // 404 등: 다시 보내도 안 됨
        }
        const q = loadPending(); q.shift(); savePending(q);
      }
      return true;
    })().finally(() => { flushing = null; });
    return flushing;
  }

  /** 보내 보고, 실패하면(또는 앞에 밀린 것이 있으면) 대기열에 넣는다. */
  function sendOrQueue(item) {
    if (loadPending().length) { enqueue(item); flushPending(); return; }   // 순서 유지
    sendPending(item).catch((e) => {
      if (e.status == null || e.status >= 500) enqueue(item);
      else console.warn('[writing] 서버가 거부', item, e.message);
    });
  }

  /* ── 진행 중 작업 저장 (localStorage) ── */
  function saveJob() { localStorage.setItem(LS_JOB, JSON.stringify({ job, logId, startedAt: clock.t0 })); }
  function clearJob() {
    expectResult = false;
    clearTimeout(idleTimer);
    idleTimer = null;
    localStorage.removeItem(LS_JOB);
  }
  function loadJob() { try { return JSON.parse(localStorage.getItem(LS_JOB)); } catch (_) { return null; } }

  const isPortrait = (j) => !!(j && j.mode === 'portrait' && j.portrait);
  /** 진행률 끝 값: 글씨 = 공백 뺀 글자 수, 초상화 = 획 수 + 이름 글자 수 */
  const totalOf = (j) => isPortrait(j) ? j.portrait.total : HS.hangul.countChars(j.text);
  const timeoutOf = (j) => isPortrait(j) ? HS.CONFIG.PORTRAIT.TIMEOUT_MS : HS.CONFIG.WRITE_TIMEOUT_MS;

  function startTimeout(ms) {
    clearTimeout(timeoutTimer);
    const limit = timeoutOf(job);
    if (!limit) return;                // 0 = 시간 초과 잠금 끔 (12/15 사용자 결정: 끝 판단은 로봇의 write_done·연결 끊김으로)
    timeoutTimer = setTimeout(() => HS.lock.lock('timeout', `${limit / 1000}초 안에 완료 신호 없음`), ms);
  }

  /** 로봇에 쓰기를 요청한다. 화면들(name/word/star)의 '확인' 버튼이 부른다. */
  async function start(j) {
    if (busy) return;                                    // 중복 전송 방지
    if (HS.lock.isLocked()) { HS.lock.refreshOverlay(); return; }
    if (HS.ros.state() !== 'connected') {
      if (HS.CONFIG.REQUIRE_ROS) HS.lock.lock('network', '전송 시점에 rosbridge 연결 없음');
      else HS.ui.toast('로봇이 연결되어 있지 않아 보내지 않았습니다 (REQUIRE_ROS=false)', 'warn');
      return;
    }
    if (HS.ros.robotStatus() === 'writing') {            // 로봇이 아직 이전 작업 중 (새로고침 직후 등)
      HS.ui.toast('로봇이 아직 이전 글자를 쓰고 있어요 · The robot is still writing', 'warn');
      return;
    }
    // 관리자 '로봇 조작' 동작(펜 집기 등)이 끝나지 않았으면 보내지 않는다 (겹쳐 실행 방지, QA P1)
    if (['busy', '-'].includes(HS.ros.robotStatus())) {     // '-' = 로봇 노드가 아직 안 켜짐: 보내면 사라진다 (12/16)
      HS.ui.toast('로봇이 준비 중이에요. 잠시 후 다시 눌러 주세요 · The robot is getting ready, please try again shortly', 'warn');
      return;
    }
    if (HS.ros.robotStatus() === 'error') {
      const why = (HS.ros.lastDetail() || {}).error || '';
      HS.lock.lock(HS.lock.robotReason(why), why || '/robot_status = error');
      return;
    }
    busy = true;
    const request = preparing = {};
    lastDone = null;
    strokeView = null;                 // 새 작업: 상세가 오기 전까지 글자 단위
    lastN = 0;
    job = j;
    total = totalOf(j);
    logId = null;
    orphan = null;
    // 서버가 꺼진 사이 밀린 기록부터 보낸다. 먼저 보내야 이전 작업이 '완료 신호 없이 다음 작업 시작'(실패)으로 바뀌지 않는다.
    const flushed = await flushPending();
    if (preparing !== request) return;
    if (!flushed) {
      preparing = null;
      busy = false;
      HS.lock.lock('server', '밀린 작업 기록을 보내지 못함');
      return;
    }
    if (!busy) return;
    // 기록을 못 남기면(DB 서버 꺼짐) 보내지 않는다 → 기록·붓펜 횟수 누락 방지
    let id;
    try { id = (await HS.api.startLog(j.mode, j.text || '그림만')).id; } catch (e) {
      if (preparing !== request) return;
      preparing = null;
      busy = false;
      if (e && e.status === 409) {            // 관리자 창에서 작업면 보정 중 (로봇이 노드를 거치지 않고 움직임)
        HS.ui.toast('직원이 로봇을 점검하고 있어요. 잠시 후 다시 해 주세요 · Staff is using the robot, please try again shortly', 'warn', 7000);
        return;
      }
      HS.lock.lock('server', '작성 기록 생성 실패');
      return;
    }
    if (preparing !== request) {
      if (id != null) sendOrQueue({ type: 'log', logId: id, result: 'failed', detail: '전송 전 잠금' });
      return;
    }
    preparing = null;
    logId = id;
    if (['writing', 'busy', 'error'].includes(HS.ros.robotStatus())) {
      busy = false;
      finishLog('failed', '전송 전 로봇 상태 변경');
      HS.ui.toast('로봇이 잠시 바빠졌어요. 다시 눌러 주세요 · The robot just became busy, please try again', 'warn');
      return;
    }

    // 로봇 노드는 std_msgs/String에 한글 문자열을 그대로(공백 포함) 받는다 (hanseokbot_node, 2026-12-14 확정).
    // 초상화: {id, name, total, job} JSON (INTEGRATION.md §2-2).
    const sent = isPortrait(j)
      ? HS.ros.sendPortrait({ id: logId ?? Date.now(), name: j.text, total, job: Object.assign({}, j.portrait, { preview: undefined }) })
      : HS.ros.sendWriteText(j.text);
    if (!sent) {
      busy = false;
      finishLog('failed', '전송 실패');
      HS.lock.lock('network', '전송 실패');
      return;
    }
    saveInterrupted(null);             // 새로 보냈다 (다시 하기 포함): 앞에서 끊긴 작업은 더 묻지 않는다
    rejoined = '';
    startClock(Date.now());
    saveJob();
    HS.app.go('writing', j);
    startTimeout(timeoutOf(j));
  }

  /**
   * 시작할 때(app.js boot) 부른다. 새로고침 전에 보낸 작업이 남아 있으면 다시 보내지 않고
   * 작성 중 화면에서 이어서 완료 신호를 기다린다. 이미 타임아웃 시간이 지났으면 타임아웃 처리.
   * @returns {boolean} 이어서 기다리는 작업이 있으면 true
   */
  function resume() {
    const saved = loadJob();
    if (!saved || !saved.job) return false;
    const limit = timeoutOf(saved.job);
    const left = limit ? limit - (Date.now() - saved.startedAt) : Infinity;   // 0 = 시간 초과 끔
    job = saved.job;
    logId = saved.logId;
    total = totalOf(job);
    busy = true;
    strokeView = null;                 // 새 작업: 상세가 오기 전까지 글자 단위
    startClock(saved.startedAt);       // 잠겨 있어 끝내더라도 시작 시각은 끊긴 작업 기록에 남긴다
    if (left <= 0 || HS.lock.isLocked()) {
      HS.lock.isLocked() ? abort(HS.lock.state()) : HS.lock.lock('timeout', '새로고침 후 완료 신호 없음');
      return false;
    }
    expectResult = true;
    HS.app.go('writing', job);
    startTimeout(left);
    return true;
  }

  // idle은 성공을 보장하지 않는다. 토픽 순서가 뒤바뀌면 완료/거절 신호를 3초 기다린다.
  function onRobotStatus(st) {
    if (!busy || preparing) return;
    if (st !== 'idle') {
      clearTimeout(idleTimer);
      idleTimer = null;
      if (st === 'writing') expectResult = true;
    } else if (expectResult && idleTimer === null) {
      idleTimer = setTimeout(() => {
        idleTimer = null;
        if (busy && expectResult && HS.ros.robotStatus() === 'idle') {
          HS.lock.lock('result_unknown', '완료 신호가 없습니다. 작품과 붓펜 사용 횟수를 확인해 주세요.');
        }
      }, 3000);
    }
  }

  function finishLog(result, detail = '') {
    if (logId == null) return;
    sendOrQueue({ type: 'log', logId, result, detail });
    logId = null;
  }

  /** 붓펜 사용 횟수 +1 (쓰기가 끝날 때마다, 성공·실패 상관없이 붓펜을 썼으므로) */
  function countPen() {
    sendOrQueue({ type: 'pen' });
  }

  /** /write_progress 수신: n = 완료한 글자 수(공백 제외) */
  function onProgress(n) {
    if (!busy || preparing) return;
    expectResult = true;
    render(Math.max(0, Math.min(total, n | 0)));
  }

  /** /robot_detail 수신: 글씨를 쓰는 중이면 획 단위로 채운다 (12/15 사용자 요청: 글자별 → 획별).
   *  같은 문구의 상세만 쓴다. 상세가 안 오면(가짜 로봇 등) 예전처럼 글자 단위. */
  function onDetail(d) {
    if (preparing || !busy || !job || !d) return;
    if (failWait !== null) { if (faultOf(d)) failed(); return; }
    const strip = (t) => String(t || '').split(' ').join('');
    const matches = strip(d.text) === strip(job.text);
    if (!isPortrait(job) && d.text && !matches) return;
    if (strokeView && matches && d.strokes > 0 && d.stroke < strokeView.stroke) return;
    showPhase(d.state, !!d.paused);
    if (phase !== 'WRITE' && phase !== 'PAUSED') stopAnim();
    if (isPortrait(job) || !matches || !(d.strokes > 0)) return;
    if (!Number.isInteger(d.stroke) || !Number.isInteger(d.strokes) || d.stroke < 0 || d.stroke > d.strokes) return;
    expectResult = true;
    strokeView = d;
    render(Math.max(0, Math.min(total, d.chars | 0)));
  }

  /** 로봇 노드 상태 이름 → 관람객 안내 (12/15 QA: 붓을 집는 동안 '0 / 15 획', 다 쓰고 붓을 꽂는 동안
   *  '15 / 15 획 · 잠시만 기다려 주세요'만 보여 멈춘 것처럼 보였음). 상세가 안 오면 기본 문구 그대로 */
  const PHASE = {
    CHECK: ['로봇이 준비하고 있어요', 'Getting ready'],
    PICK: ['로봇이 붓을 집고 있어요', 'Picking up the brush'],
    PREP: ['곧 쓰기 시작해요', 'About to start'],
    PLACE: ['다 썼어요! 붓을 정리하고 있어요', 'Done! Putting the brush away'],
    DONE: ['다 썼어요!', 'Done!'],
  };
  let phase = '';
  function showPhase(state, paused) {
    const key = paused || state === 'PAUSED' ? 'PAUSED' : state;
    if (key === phase) return;
    phase = key;
    pauseClock(key === 'PAUSED');
    const writingTxt = isPortrait(job) ? ['로봇이 붓으로 얼굴을 그리고 있어요', 'The robot is drawing your portrait with a brush']
      : ['로봇이 한 획씩 쓰고 있어요', 'The robot is writing, stroke by stroke'];
    const [ko, en] = key === 'PAUSED' ? ['잠시 멈췄어요. 곧 이어서 써요', 'Paused for a moment']
      : (PHASE[key] || writingTxt);
    $('#scr-writing .writing-ko').textContent = ko;
    $('#scr-writing .writing-en').textContent = en;
  }

  function showDone() {
    job.tookMs = elapsed();                  // 완성 화면의 '걸린 시간'
    const completed = lastDone = { job, at: Date.now() };
    setTimeout(() => {
      if (lastDone === completed && HS.app.mode() === 'user' && HS.app.current() === 'writing') {
        HS.app.go('done', completed.job);
      }
    }, 700);
  }

  /** /write_done 수신 */
  function onDone(ok) {
    if (preparing) return;
    if (!busy) {
      // 잠금(타임아웃 등)으로 이미 끝낸 작업의 완료 신호가 늦게 온 경우: 붓펜은 썼으므로 횟수만 센다
      if (orphan) {
        countPen();
        if (orphan.logId != null && (ok || orphan.result !== 'failed')) {     // 이미 '실패'로 남겼고 실패 신호가 온 것은 당연 → 덧붙이지 않음
          sendOrQueue({ type: 'log', logId: orphan.logId, result: orphan.result,
            detail: `${orphan.detail} · 이후 완료 신호(${ok ? '성공' : '실패'}) 받음` });
        }
        const it = loadInterrupted();
        if (ok && it && it.job) {
          // 잠긴 사이 로봇이 끝까지 썼다: 돌아갈 때 '다시 하기'가 아니라 완성 화면 (late = 10초가 지났어도 보임)
          saveInterrupted(null);
          lastDone = { job: it.job, at: Date.now(), late: true };
        }
        orphan = null;
      }
      return;
    }
    if (failWait !== null) return;                       // 같은 작업의 실패 신호를 이미 받고 이유를 기다리는 중
    countPen();
    if (!ok && !faultOf(HS.ros.lastDetail())) {
      // 실패 신호가 이유(/robot_detail)보다 먼저 올 수 있다 (12/17 실기: 비상정지·보호정지·붓펜 없음이 모두 '작성 실패'로 보임)
      failWait = setTimeout(failed, FAIL_REASON_MS);
      return;
    }
    if (!ok) { failed(); return; }
    busy = false;
    clearTimeout(timeoutTimer);
    clearJob();
    if (ok) {
      if (strokeView) strokeView = { ...strokeView, stroke: strokeView.strokes };
      finishLog('done', rejoined ? `잠금(${rejoined}) 뒤 다시 붙어 완료 신호 받음` : '');   // 화면 그리기보다 먼저: 그리다 오류가 나도 기록은 남게
      rejoined = '';
      render(total);
      showDone();
    }
  }

  /** 실패 마무리: 이유가 왔으면 그 사유로 잠그고(기록은 abort가 사유와 함께 남김), 끝내 안 오면 '작성 실패' */
  const FAIL_REASON_MS = 1500;
  let failWait = null;
  const faultOf = (d) => (d && d.status === 'error' && d.error) || '';
  function failed() {
    clearTimeout(failWait);
    failWait = null;
    if (!busy) return;
    const why = faultOf(HS.ros.lastDetail());
    HS.lock.lock(why ? HS.lock.robotReason(why) : 'write_failed', why || '/write_done = false');
    orphan = null;                                       // 완료 신호는 이미 받았고 붓펜도 셌다
  }

  /**
   * /write_rejected 수신: 로봇이 움직이기 전에 거절함 (글자 데이터 없음, 칸 초과, 관리자 동작 중 등).
   * 붓펜을 쓰지 않았으므로 횟수는 세지 않고, 잠그지 않는다. 기록은 '실패'(이유 포함), 안내 후 첫 화면.
   */
  function onRejected(why) {
    if (!busy || preparing) return;
    busy = false;
    clearTimeout(timeoutTimer);
    clearJob();
    finishLog('failed', `로봇이 거절: ${why}`);
    HS.ui.toast(HS.lock.rejectText(why), 'warn', 7000);
    HS.app.go('home');
  }

  /** 잠금이 걸리면 진행 중이던 작업을 실패(또는 타임아웃)로 끝낸다. */
  function abort(lockState) {
    lastDone = null;
    if (!busy) return;
    busy = false;
    clearTimeout(timeoutTimer);
    clearJob();
    const result = ['timeout', 'result_unknown'].includes(lockState.reason) ? 'timeout' : 'failed';
    const ko = HS.lock.reasonText(lockState.reason).ko;
    const detail = /^E\d+ /.test(lockState.detail || '') ? `${ko} (${lockState.detail})` : ko;
    if (preparing) { preparing = null; return; }
    orphan = { logId, result, detail };
    if (failWait !== null) { clearTimeout(failWait); failWait = null; orphan = null; }   // 이유를 기다리던 중 상태 신호로 먼저 잠김
    finishLog(result, detail);
    rejoined = '';
    saveInterrupted({ job, at: Date.now(), result, detail, startedAt: clock.t0 });
  }

  /**
   * 잠금이 풀려 관람객 화면으로 돌아갈 때(app.js land): 로봇이 끊긴 작업을 아직 쓰는 중이면 작성 중 화면에 다시 붙는다.
   * 12/19 사용자: 쓰는 중에 관리자 창을 보다 돌아오면 첫 화면으로 가 있었음. 화면 쪽 잠금(로봇 응답 없음·통신 끊김·서버)은
   * 로봇을 세우지 않는데도 작업을 끝난 것으로 치고 첫 화면으로 보냈다. 로봇은 움직이지 않는다(표시만 다시 붙임).
   * @returns {boolean} 다시 붙었으면 true
   */
  function canRejoin() {
    const it = loadInterrupted();
    return !busy && !preparing && !!orphan && !!(it && it.job) && HS.ros.robotStatus() === 'writing';
  }
  function rejoin() {
    if (!canRejoin()) return false;
    const it = loadInterrupted();
    job = it.job;
    total = totalOf(job);
    logId = orphan.logId;              // 끝 신호가 오면 이 기록을 결과로 고친다
    rejoined = orphan.detail || '잠금';
    orphan = null;
    busy = true;
    expectResult = true;
    strokeView = null;
    lastN = 0;
    saveInterrupted(null);
    startClock(it.startedAt);
    saveJob();
    HS.app.go('writing', job);
    startTimeout(timeoutOf(job));
    return true;
  }

  /** 끊긴 작업이 있고 오래되지 않았으면 {job, at, result, detail}. 없으면 null */
  function pendingRetry() {
    const it = loadInterrupted();
    if (!it || !it.job) return null;
    if (busy || Date.now() - it.at > RETRY_KEEP_MS) { if (!busy) saveInterrupted(null); return null; }
    return it;
  }

  /** '다시 하기': 끊긴 주문을 처음부터 새로 보낸다. 보냈으면 true (못 보냈으면 start가 이유를 안내하고 끊긴 작업은 그대로) */
  async function retry() {
    const it = pendingRetry();
    if (!it) return false;
    const j = { ...it.job };
    delete j.tookMs;
    await start(j);
    return busy && job === j;
  }

  /** 작성 중 화면 그리기: A5 종이 칸 위치에 흐린 밑글씨(SVG), 완료한 글자는 .inked (먹색).
   *  글씨는 서버에서 로봇이 쓸 획을 받아 획 단위로 다시 그린다 (12/15 사용자: 획별로). 못 받으면 글꼴 그대로. */
  let lastN = 0;
  let buildSeq = 0;

  /* ── 타이머: 걸린 시간과 남은 시간 (12/17 사용자) ──
   * 걸린 시간 = 로봇에 보낸 때부터 (붓 집기 포함, 일시정지는 뺌).
   * 남은 시간 = 이번에 실제로 쓴 빠르기로 어림. 획마다 무게(획 길이 ÷ 속도 + 획 사이 이동)를 두어 긴 획과 짧은 획을 구분한다.
   *            처음 몇 획 동안은 서버 어림값(그림만), 없으면 '계산 중'. 붓을 꽂는 시간은 넣지 않는다.
   */
  const GAP_S = 1.8, DRAW_MM_S = 16, GLYPH_S = 8, MIN_STEPS = 3;
  const clock = { t0: 0, paused: 0, pauseAt: null, first: null, eta: null };
  const elapsed = () => Math.max(0, (clock.pauseAt ?? Date.now()) - clock.t0 - clock.paused);
  const mmss = (ms) => { const s = Math.round(ms / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };

  function startClock(t0) { Object.assign(clock, { t0: t0 || Date.now(), paused: 0, pauseAt: null, first: null, eta: null }); }
  function pauseClock(on) {
    if (on && clock.pauseAt == null) clock.pauseAt = Date.now();
    if (!on && clock.pauseAt != null) { clock.paused += Date.now() - clock.pauseAt; clock.pauseAt = null; }
  }

  /** 앞에서 n개(그림: 획 → 이름 글자, 글씨: 획)를 끝냈을 때까지의 무게 [어림 초] */
  function weight(n) {
    if (!isPortrait(job)) return n;
    const st = (job.portrait.portrait || {}).strokes || [];
    let w = 0;
    for (let i = 0; i < n; i++) {
      if (i >= st.length) { w += GLYPH_S; continue; }
      for (let k = 1; k < st[i].length; k++) w += Math.hypot(st[i][k][0] - st[i][k - 1][0], st[i][k][1] - st[i][k - 1][1]) / DRAW_MM_S;
      w += GAP_S;
    }
    return w;
  }

  /** 진행이 바뀔 때마다: n / all 을 끝냄 → 남은 시간을 다시 어림 */
  function updateEta(n, all) {
    if (!busy || !all || (clock.first && clock.first.last === n)) return;
    const t = elapsed();
    if (!clock.first) {
      clock.first = { n, t, last: n };
      const est = n === 0 && isPortrait(job) ? (job.portrait.stats || {}).est_time_s : 0;
      clock.eta = est ? { t, ms: est * 1000 } : null;
      return;
    }
    if (n < clock.first.last) return;
    if (clock.first.n === 0 && clock.first.last === 0) clock.first = { n, t };      // 첫 획이 끝난 때부터 잰다 (붓 집기·길들이기 빼고)
    clock.first.last = n;
    const did = weight(n) - weight(clock.first.n);
    if (n - clock.first.n >= MIN_STEPS && did > 0) clock.eta = { t, ms: (t - clock.first.t) / did * (weight(all) - weight(n)) };
  }

  function showClock() {
    const t = elapsed();
    $('#writeClock').textContent = mmss(t);
    if (clock.eta && ['CHECK', 'PICK', 'PREP'].includes(phase)) clock.eta.t = t;      // 아직 긋기 전: 어림값을 줄이지 않는다
    const left = clock.eta ? clock.eta.ms - (t - clock.eta.t) : null;
    $('#writeLeft').textContent = !busy || ['PLACE', 'DONE'].includes(phase) ? '거의 다 됐어요 · Almost done'
      : phase === 'PAUSED' ? '일시정지 · Paused'
        : left == null ? '남은 시간 계산 중 · Estimating'
          : left < 8000 ? '곧 끝나요 · Almost done' : `남은 시간 약 ${mmss(left)} · About ${mmss(left)} left`;
  }
  let clockTimer = null;

  /* ── 긋는 중인 획 그려 나가기 ── */
  let timing = null;                 // 서버가 준 어림값 {speed mm/s, pre_s, post_s}
  let pace = 1;                      // 실제 획 간격 / 어림값 (획이 끝날 때마다 고침)
  let anim = null;                   // {g, index, t0, pausedAt, pre, draw, whole}
  let frame = 0;
  const now = () => Date.now();

  function stopAnim() {
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    if (anim) anim.g.classList.toggle('drawing', false);
    anim = null;
  }

  /** 그리기 효과의 오류가 진행률·완료 처리를 막지 않게 한다 (12/16 실기: 오류 하나로 0획에서 멈추고 기록도 안 끝남) */
  function safely(fn) {
    try { fn(); } catch (e) {
      console.error('[writing] 획 그리기 효과를 끔 (진행 표시는 계속)', e);
      timing = null;
      try { stopAnim(); } catch (_) { anim = null; }
    }
  }

  /** index번째(0부터, 문구 전체) 획을 그리기 시작한다. 같은 획이면 이어서, 일시정지면 멈춘다. */
  function animate(g, index) {
    const paused = phase === 'PAUSED';
    if (!g || !timing || !busy || !(paused || phase === 'WRITE')) { stopAnim(); return; }
    if (anim && anim.g === g) {
      if (paused && anim.pausedAt == null) anim.pausedAt = now();
      if (!paused && anim.pausedAt != null) { anim.t0 += now() - anim.pausedAt; anim.pausedAt = null; anim.wasPaused = true; }
      return;
    }
    if (paused) { stopAnim(); return; }
    // 바로 앞 획에 실제로 걸린 시간으로 다음 획 속도를 보정 (일시정지가 낀 획은 뺌)
    if (anim && index === anim.index + 1 && !anim.wasPaused && anim.pausedAt == null && anim.whole > 0) {
      const k = Math.max(0.05, Math.min(4, (now() - anim.t0) / anim.whole));
      pace = anim.index === 0 ? k : 0.5 * pace + 0.5 * k;
    }
    stopAnim();
    const draw = 1000 * HS.paper.strokeLength(g) / timing.speed;
    const pre = 1000 * timing.pre_s;
    anim = { g, index, t0: now(), pausedAt: null, wasPaused: false, pre, draw, whole: pre + draw + 1000 * timing.post_s };
    HS.paper.drawPart(g, 0);
    g.classList.toggle('drawing', true);
    tick();
  }

  const tick = () => safely(step);
  function step() {
    if (!anim) return;
    const t = (anim.pausedAt ?? now()) - anim.t0;
    const frac = (t - anim.pre * pace) / Math.max(1, anim.draw * pace);
    HS.paper.drawPart(anim.g, Math.max(0, Math.min(1, frac)));
    frame = requestAnimationFrame(tick);
  }

  function build(j) {
    const seq = ++buildSeq;
    stopAnim();
    timing = null;
    pace = 1;
    if (isPortrait(j)) { HS.paper.renderPortrait($('#writePaper'), j.portrait, { fade: true }); return; }
    HS.ui.setPaper($('#writePaper'), j.text, { fade: true });
    HS.api.textPreview(j.text).then((d) => {
      if (seq !== buildSeq || !d || !d.chars) return;
      timing = d.timing || null;
      HS.paper.render($('#writePaper'), j.text, { fade: true, strokes: d.chars });
      render(lastN);
    }).catch((e) => console.info('[writing] 획 미리보기 없음 (글꼴로 표시)', e && e.message));
  }

  function render(n) {
    const d = !isPortrait(job) ? strokeView : null;
    safely(() => { if (d) updateEta(d.stroke | 0, d.strokes); else if (isPortrait(job)) updateEta(n, total); });
    // 글자와 획 신호는 서로 다른 토픽이라 도착 순서가 달라도 이미 쓴 먹을 지우지 않는다.
    n = lastN = Math.min(total, Math.max(lastN, n, d ? d.chars | 0 : 0));
    const chars = $$('#writePaper .chg');
    if (chars.length) {
      const groups = chars.map(cg => $$('.pst', cg));
      // 전체 획 수가 일치하면 cur_char_* 없는 노드도 누적 완료 획 수로 그린다.
      const samePlan = d && groups.reduce((sum, group) => sum + group.length, 0) === d.strokes;
      let index = 0, next = null, nextIndex = 0;       // next = 로봇이 지금 긋는 획 (아직 안 끝난 첫 획)
      groups.forEach((group, i) => {
        group.forEach((g, k) => {
          const completed = samePlan ? index < d.stroke :
            d && i === d.cur_char && group.length === d.cur_char_strokes && k < d.cur_char_stroke;
          const inked = i < n || !!completed;
          if (inked && timing) safely(() => HS.paper.drawPart(g, 1));
          g.classList.toggle('inked', inked);
          if (!inked && !next && (samePlan || (d && i === d.cur_char && group.length === d.cur_char_strokes))) {
            next = g;
            nextIndex = index;
          }
          index++;
        });
      });
      safely(() => animate(next, nextIndex));
    } else {
      // 초상화: 획(.pst) 다음 이름 글자(.ch) 순서 = 로봇 진행률 순서. 글씨(획 미리보기 없음): 글자 단위
      const els = $$('#writePaper .pst, #writePaper .ch');
      els.forEach((el, i) => {
        el.classList.toggle('inked', i < n);
        // 쓰는 중인 글자: 끝낸 획 비율만큼 진하게 (획 미리보기를 못 받은 경우)
        const part = d && i === d.cur_char && i >= n && d.cur_char_strokes > 0 ? d.cur_char_stroke / d.cur_char_strokes : 0;
        el.style.fill = part > 0 ? `rgba(29, 26, 23, ${(0.09 + 0.91 * part).toFixed(3)})` : '';
      });
    }
    if (d) {
      const s = Math.max(0, Math.min(d.strokes, d.stroke | 0));
      $('#writeBar').style.width = (s / d.strokes) * 100 + '%';
      const state = phase === 'PAUSED' ? '일시정지 · Paused' : 'Strokes completed';
      $('#writeCount').textContent = `${s} / ${d.strokes}획 · ${state}`;
      return;
    }
    $('#writeBar').style.width = total ? (n / total) * 100 + '%' : '0%';
    $('#writeCount').textContent = isPortrait(job)
      ? `${n} / ${total} 획 · 잠시만 기다려 주세요 · Please wait`
      : `${n} / ${total} 글자 · 잠시만 기다려 주세요 · Please wait`;
  }

  // 화면 등록
  HS.screens.writing = {
    leave() { stopAnim(); clearInterval(clockTimer); },
    enter(j) {
      build(j);
      phase = '';
      $('#scr-writing .writing-ko').textContent = isPortrait(j) ? '로봇이 붓으로 얼굴을 그리고 있어요' : '로봇이 한 획씩 쓰고 있어요';
      $('#scr-writing .writing-en').textContent = isPortrait(j) ? 'The robot is drawing your portrait with a brush' : 'The robot is writing, stroke by stroke';
      // 추천 문구면 속담, 그 밖에는 한글 이야기를 무작위로 (hangul_stories.js). 완성 화면도 같은 이야기
      const hasProverb = j.mode === 'word' && j.proverb;
      if (!hasProverb && !j.story && HS.stories) j.story = HS.stories.pick();
      const st = hasProverb ? null : j.story;
      $('#writeProverb').hidden = !hasProverb && !st;
      $('#writeProverbKo').textContent = hasProverb ? `“${j.proverb}”` : (st ? st.ko : '');
      $('#writeProverbEn').textContent = hasProverb ? j.proverbEn : (st ? st.en : '');
      $('#writeProverbKind').textContent = hasProverb ? HS.ui.proverbKindLabel(j.proverbKind) : (st ? '— 한글 이야기 · About Hangul' : '');
      $('#writeProverb').classList.toggle('story', !hasProverb && !!st);
      render(0);
      showClock();
      clearInterval(clockTimer);
      clockTimer = setInterval(showClock, 500);
    },
  };

  // ROS 이벤트 연결
  HS.ros.on('progress', onProgress);
  HS.ros.on('detail', onDetail);
  HS.ros.on('done', onDone);
  HS.ros.on('rejected', onRejected);
  HS.ros.on('robot', onRobotStatus);
  HS.lock.onLock(abort);

  return { start, resume, flushPending, busy: () => busy, recentDone: () => lastDone,
    mmss, rejoin, canRejoin, pendingRetry, retry,
    dismissRetry: () => saveInterrupted(null),
    dismissDone: () => { lastDone = null; } };
})();
