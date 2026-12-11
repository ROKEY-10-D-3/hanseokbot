/*
 * screens/writing.js — ④ 작성 중 화면 + '한 번 쓰기' 흐름 전체
 *
 * 흐름 (HS.writing.start(job)이 시작점)
 *   1) 잠금·연결 확인 → 2) DB에 작성 기록 생성(result=writing) → 3) /write_text 발행
 *   4) 작성 중 화면: 흐린 밑글씨 위에 /write_progress(완료 글자 수)만큼 먹색으로 채움
 *   5) /write_done 수신 → 붓펜 횟수 +1, 기록 결과 저장 → 성공이면 완성 화면, 실패면 잠금
 *   ※ 쓰는 동안 busy=true → 새 전송 막음(중복 전송 방지)
 *   ※ WRITE_TIMEOUT_MS 안에 완료 신호가 없으면 'timeout' 잠금
 *
 * job 객체: { mode:'name'|'word'|'star', text, pron, meaning, proverb?, proverbEn?, proverbKind? }
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.writing = (function () {
  const { $, $$, esc } = HS.ui;
  const LS_JOB = 'hanseokbot.job';   // 진행 중 작업 (새로고침해도 이어서 기다리고, 다시 보내지 않기 위해)
  let job = null;
  let busy = false;
  let logId = null;
  let total = 0;
  let timeoutTimer = null;
  let orphan = null;
  let resumed = false;               // 새로고침 뒤 이어서 기다리는 중 (로봇 상태로 이미 끝났는지 확인 필요)                 // 잠금으로 끊긴 작업 {logId}. 로봇이 나중에 write_done을 보내면 붓펜 횟수만 센다.

  /* ── 진행 중 작업 저장 (localStorage) ── */
  function saveJob() { localStorage.setItem(LS_JOB, JSON.stringify({ job, logId, startedAt: Date.now() })); }
  function clearJob() { localStorage.removeItem(LS_JOB); }
  function loadJob() { try { return JSON.parse(localStorage.getItem(LS_JOB)); } catch (_) { return null; } }

  function startTimeout(ms) {
    clearTimeout(timeoutTimer);
    timeoutTimer = setTimeout(() => HS.lock.lock('timeout', `${HS.CONFIG.WRITE_TIMEOUT_MS / 1000}초 안에 완료 신호 없음`), ms);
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
    busy = true;
    job = j;
    total = HS.hangul.countChars(j.text);
    logId = null;
    orphan = null;
    // 기록을 못 남기면(DB 서버 꺼짐) 보내지 않는다 → 기록·붓펜 횟수 누락 방지
    try { logId = (await HS.api.startLog(j.mode, j.text)).id; } catch (_) {
      busy = false;
      HS.lock.lock('server', '작성 기록 생성 실패');
      return;
    }
    if (!busy) return;                                   // 기록을 만드는 사이에 잠금이 걸린 경우

    // TODO(통합): 로봇 노드가 받는 형식 확인 — 지금은 std_msgs/String에 한글 문자열을 그대로(공백 포함) 넣는다.
    if (!HS.ros.sendWriteText(j.text)) {
      busy = false;
      finishLog('failed', '전송 실패');
      HS.lock.lock('network', '전송 실패');
      return;
    }
    saveJob();
    HS.app.go('writing', j);
    startTimeout(HS.CONFIG.WRITE_TIMEOUT_MS);
  }

  /**
   * 시작할 때(app.js boot) 부른다. 새로고침 전에 보낸 작업이 남아 있으면 다시 보내지 않고
   * 작성 중 화면에서 이어서 완료 신호를 기다린다. 이미 타임아웃 시간이 지났으면 타임아웃 처리.
   * @returns {boolean} 이어서 기다리는 작업이 있으면 true
   */
  function resume() {
    const saved = loadJob();
    if (!saved || !saved.job) return false;
    const left = HS.CONFIG.WRITE_TIMEOUT_MS - (Date.now() - saved.startedAt);
    job = saved.job;
    logId = saved.logId;
    total = HS.hangul.countChars(job.text);
    busy = true;
    if (left <= 0 || HS.lock.isLocked()) {
      HS.lock.isLocked() ? abort(HS.lock.state()) : HS.lock.lock('timeout', '새로고침 후 완료 신호 없음');
      return false;
    }
    resumed = true;                    // 첫 robot_status를 받으면 이미 끝난 작업인지 판단 (onRobotStatus)
    HS.app.go('writing', job);
    startTimeout(left);
    return true;
  }

  /**
   * 새로고침 뒤 첫 /robot_status: 화면이 닫혀 있던 사이에 로봇이 이미 다 쓴 경우(idle) 완료 신호를 놓쳤으므로
   * 기다리지 않고 '완료'로 정리한다(붓펜 +1). writing이면 계속 기다리고, error는 app.js가 잠근다.
   */
  function onRobotStatus(st) {
    if (!resumed || !busy) return;
    if (st === 'writing') { resumed = false; return; }
    if (st === 'idle') {
      resumed = false;
      busy = false;
      clearTimeout(timeoutTimer);
      clearJob();
      countPen();
      render(total);
      finishLog('done', '새로고침 중 완료됨 (완료 신호는 못 받음, 로봇 상태 idle로 판단)');
      setTimeout(() => HS.app.go('done', job), 700);
    }
  }

  function finishLog(result, detail = '') {
    if (logId == null) return;
    HS.api.finishLog(logId, result, detail).catch(() => {});
    logId = null;
  }

  /** 붓펜 사용 횟수 +1 (쓰기가 끝날 때마다, 성공·실패 상관없이 붓펜을 썼으므로) */
  async function countPen() {
    try {
      const p = await HS.api.penIncrement();
      HS.app.updatePenIndicator(p.count);
    } catch (_) {}
  }

  /** /write_progress 수신: n = 완료한 글자 수(공백 제외) */
  function onProgress(n) {
    if (!busy) return;
    resumed = false;                   // 진행률이 오면 아직 쓰는 중
    render(Math.max(0, Math.min(total, n | 0)));
  }

  /** /write_done 수신 */
  function onDone(ok) {
    if (!busy) {
      // 잠금(타임아웃 등)으로 이미 끝낸 작업의 완료 신호가 늦게 온 경우: 붓펜은 썼으므로 횟수만 센다
      if (orphan) {
        countPen();
        if (orphan.logId != null) {
          HS.api.finishLog(orphan.logId, orphan.result, `${orphan.detail} · 이후 완료 신호(${ok ? '성공' : '실패'}) 받음`).catch(() => {});
        }
        orphan = null;
      }
      return;
    }
    busy = false;
    resumed = false;
    clearTimeout(timeoutTimer);
    clearJob();
    countPen();
    if (ok) {
      render(total);
      finishLog('done');
      setTimeout(() => HS.app.go('done', job), 700);     // 마지막 글자가 채워지는 걸 잠깐 보여주고 이동
    } else {
      finishLog('failed', '/write_done = false');
      HS.lock.lock('write_failed', '/write_done = false');
    }
  }

  /** 잠금이 걸리면 진행 중이던 작업을 실패(또는 타임아웃)로 끝낸다. */
  function abort(lockState) {
    if (!busy) return;
    busy = false;
    clearTimeout(timeoutTimer);
    clearJob();
    const result = lockState.reason === 'timeout' ? 'timeout' : 'failed';
    const detail = HS.lock.reasonText(lockState.reason).ko;
    orphan = { logId, result, detail };
    finishLog(result, detail);
  }

  /** 작성 중 화면 그리기: 글자마다 span, 완료한 글자는 .inked (먹색) */
  function build(text) {
    $('#writeText').innerHTML = [...text].map((ch) =>
      ch === ' ' ? '<span class="sp"> </span>' : `<span class="ch">${esc(ch)}</span>`).join('');
    HS.ui.fitText($('#writePaper'), text, 230);
  }

  function render(n) {
    const chars = $$('#writeText .ch');
    chars.forEach((el, i) => el.classList.toggle('inked', i < n));
    $('#writeBar').style.width = total ? (n / total) * 100 + '%' : '0%';
    $('#writeCount').textContent = `${n} / ${total} 글자 · 잠시만 기다려 주세요 · Please wait`;
  }

  // 화면 등록
  HS.screens.writing = {
    enter(j) {
      build(j.text);
      const hasProverb = j.mode === 'word' && j.proverb;   // 추천 문구일 때만
      $('#writeProverb').hidden = !hasProverb;
      $('#writeProverbKo').textContent = hasProverb ? `“${j.proverb}”` : '';
      $('#writeProverbEn').textContent = hasProverb ? j.proverbEn : '';
      $('#writeProverbKind').textContent = hasProverb ? HS.ui.proverbKindLabel(j.proverbKind) : '';
      requestAnimationFrame(() => render(0));
    },
    // 쓰는 중에는 Enter/Esc 모두 무시 (onEnter/onEsc 없음)
  };

  // ROS 이벤트 연결
  HS.ros.on('progress', onProgress);
  HS.ros.on('done', onDone);
  HS.ros.on('robot', onRobotStatus);
  HS.lock.onLock(abort);

  return { start, resume, busy: () => busy };
})();
