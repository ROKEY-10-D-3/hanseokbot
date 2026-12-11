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
 * job 객체: { mode:'name'|'word'|'star', text, pron, meaning, proverb?, proverbEn? }
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.writing = (function () {
  const { $, $$, esc } = HS.ui;
  let job = null;
  let busy = false;
  let logId = null;
  let total = 0;
  let timeoutTimer = null;

  /** 로봇에 쓰기를 요청한다. 화면들(name/word/star)의 '확인' 버튼이 부른다. */
  async function start(j) {
    if (busy) return;                                    // 중복 전송 방지
    if (HS.lock.isLocked()) { HS.lock.refreshOverlay(); return; }
    if (HS.ros.state() !== 'connected') {
      if (HS.CONFIG.REQUIRE_ROS) HS.lock.lock('network', '전송 시점에 rosbridge 연결 없음');
      else HS.ui.toast('로봇이 연결되어 있지 않아 보내지 않았습니다 (REQUIRE_ROS=false)', 'warn');
      return;
    }
    busy = true;
    job = j;
    total = HS.hangul.countChars(j.text);
    logId = null;
    try { logId = (await HS.api.startLog(j.mode, j.text)).id; } catch (_) { /* 서버가 꺼졌으면 잠금은 api.js가 처리 */ }
    if (!busy) return;                                   // 기록을 만드는 사이에 잠금이 걸린 경우

    // TODO(통합): 로봇 노드가 받는 형식 확인 — 지금은 std_msgs/String에 한글 문자열을 그대로(공백 포함) 넣는다.
    if (!HS.ros.sendWriteText(j.text)) {
      busy = false;
      finishLog('failed', '전송 실패');
      HS.lock.lock('network', '전송 실패');
      return;
    }
    HS.app.go('writing', j);
    clearTimeout(timeoutTimer);
    timeoutTimer = setTimeout(() => HS.lock.lock('timeout', `${HS.CONFIG.WRITE_TIMEOUT_MS / 1000}초 안에 완료 신호 없음`), HS.CONFIG.WRITE_TIMEOUT_MS);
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
    render(Math.max(0, Math.min(total, n | 0)));
  }

  /** /write_done 수신 */
  function onDone(ok) {
    if (!busy) return;
    busy = false;
    clearTimeout(timeoutTimer);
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
    finishLog(lockState.reason === 'timeout' ? 'timeout' : 'failed', HS.lock.reasonText(lockState.reason).ko);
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
      requestAnimationFrame(() => render(0));
    },
    // 쓰는 중에는 Enter/Esc 모두 무시 (onEnter/onEsc 없음)
  };

  // ROS 이벤트 연결
  HS.ros.on('progress', onProgress);
  HS.ros.on('done', onDone);
  HS.lock.onLock(abort);

  return { start, busy: () => busy };
})();
