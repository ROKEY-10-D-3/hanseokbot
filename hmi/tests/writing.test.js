// node --test tests/writing.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync(require.resolve('../static/js/screens/writing.js'), 'utf8');

function setup(saved) {
  const events = {}, sent = [], logs = [], screens = [], timers = [], store = {};
  let pens = 0;
  const elements = {};
  let clock = 1000, frame = null;
  const env = { advance(ms) { clock += ms; const f = frame; frame = null; f && f(); } };
  const groups = [];
  const HS = {
    CONFIG: { WRITE_TIMEOUT_MS: 10000 },
    ui: { $: key => elements[key] ??= { style: {}, classList: { toggle() {} } },
      $$: (key, root) => key === '#writePaper .chg' ? groups : root || [], toast() {}, setPaper() {}, proverbKindLabel: k => k },
    hangul: { countChars: t => t.length },
    lock: { rejectText: why => why, onLock: f => events.lock = f, isLocked: () => false, reasonText: reason => ({ ko: reason }),
      robotReason: e => e.startsWith('E16') ? 'estop' : 'robot_error',
      lock: (reason, detail) => { if (HS.locked) return; HS.locked = reason; events.lock({ reason, detail }); } },
    ros: { on: (k, f) => events[k] = f, state: () => 'connected',
      robotStatus: () => 'idle', lastDetail: () => HS.detail, sendWriteText: t => sent.push(t) },
    app: { mode: () => 'user', current: () => 'writing', updatePenIndicator() {},
      go: (name, job) => screens.push([name, job.text]) },
    api: { startLog: async () => ({ id: 1 }), finishLog: (...args) => logs.push(args),
      penIncrement: async () => ({ count: ++pens }) },
  };
  class FakeDate extends Date { static now() { return saved ? Date.now() : clock; } }
  vm.runInNewContext(source, { window: { HS }, HS, clearTimeout() {}, setInterval: f => { env.clockTick = f; return 1; }, clearInterval() {}, console, Date: FakeDate,
    requestAnimationFrame: f => { frame = f; return 1; }, cancelAnimationFrame: () => { frame = null; },
    setTimeout: (f, ms) => { if (ms === 700) timers.push(f); if (ms === 3000) events.idle = f; if (ms === 1500) events.noReason = f; return ms; },
    localStorage: { getItem: k => k === 'hanseokbot.job' ? JSON.stringify(saved) : store[k] ?? null,
      setItem: (k, v) => { if (k !== 'hanseokbot.job') store[k] = v; }, removeItem: k => { delete store[k]; } } });
  return { HS, events, sent, logs, screens, timers, groups, elements, env, pens: () => pens };
}

test('새로고침 후 대기 신호만 왔을 때 성공이나 사용 횟수를 추정하지 않음', () => {
  const { HS, events, logs, sent, pens } = setup({ job: { text: '가' }, logId: 7, startedAt: Date.now() });
  assert.ok(HS.writing.resume());
  events.robot('idle');
  events.idle();
  assert.deepEqual(sent, []);
  assert.equal(pens(), 0);
  assert.equal(HS.writing.recentDone(), null);
  assert.deepEqual(logs, [[7, 'timeout', 'result_unknown']]);
});

test('대기 신호 직후 완료가 도착하면 정상 완료', async () => {
  const { HS, events, logs, pens } = setup();
  await HS.writing.start({ text: '나' });
  events.robot('writing');
  events.robot('idle');
  events.done(true);
  events.idle();
  assert.deepEqual(logs, [[1, 'done', '']]);
  assert.equal(pens(), 1);
});

test('연습 모드에서 기록을 생략하고 붓펜만 집계', async () => {
  const { HS, events, sent, logs, pens } = setup();
  HS.api.startLog = async () => ({ id: null });
  await HS.writing.start({ text: '가' });
  events.done(true);
  assert.deepEqual(sent, ['가']);
  assert.deepEqual(logs, []);
  assert.equal(pens(), 1);
});

test('누적 획만 받아도 다음 글자로 넘어가며 늦은 신호에 먹이 지워지지 않음', async () => {
  const { HS, events, groups, elements } = setup();
  const ink = Array(5).fill(false);
  const lines = ink.map((_, i) => ({ classList: { toggle: (_, on) => { ink[i] = on; } } }));
  groups.push(lines.slice(0, 2), lines.slice(2));
  await HS.writing.start({ text: '가나' });
  const detail = { text: '가나', state: 'WRITE', strokes: 5, stroke: 3, paused: true };
  events.detail(detail);
  events.detail({ ...detail, stroke: 1, paused: false });
  events.progress(0);
  assert.deepEqual(ink, [true, true, true, false, false]);
  assert.match(elements['#writeCount'].textContent, /일시정지/);
  events.done(true);
  assert.ok(ink.every(Boolean));
  assert.equal(elements['#writeBar'].style.width, '100%');
});

test('전송 전 완료 신호와 완료 후 중복 신호 무시', async () => {
  const { HS, events, sent, logs, pens } = setup();
  HS.api.startLog = async () => { events.rejected('old'); events.done(true); return { id: 3 }; };
  await HS.writing.start({ text: '가' });
  assert.deepEqual(sent, ['가']);
  assert.equal(pens(), 0);
  events.done(true);
  events.done(true);
  assert.equal(pens(), 1);
  assert.deepEqual(logs, [[3, 'done', '']]);
});

test('기록 생성 중 잠금 후 늦게 도착한 응답을 다음 작업과 분리', async () => {
  const { HS, events, sent, logs, pens } = setup();
  let resolveOld, markStarted;
  const old = new Promise(resolve => { resolveOld = resolve; });
  const started = new Promise(resolve => { markStarted = resolve; });
  HS.api.startLog = () => { markStarted(); return old; };
  const first = HS.writing.start({ text: '가' });
  await started;
  events.lock({ reason: 'network' });
  HS.api.startLog = async () => ({ id: 2 });
  await HS.writing.start({ text: '나' });
  resolveOld({ id: 1 });
  await first;
  events.done(true);
  assert.deepEqual(sent, ['나']);
  assert.deepEqual(logs.map(row => row.slice(0, 2)), [[1, 'failed'], [2, 'done']]);
  assert.equal(pens(), 1);
});

test('앞 작업의 완료 타이머가 다음 작업을 덮지 않음', async () => {
  const { HS, events, timers, screens } = setup();
  await HS.writing.start({ text: '가' });
  events.done(true);
  await HS.writing.start({ text: '나' });
  timers[0]();
  assert.equal(HS.writing.recentDone(), null);
  assert.deepEqual(screens, [['writing', '가'], ['writing', '나']]);
});

test('다른 문구의 늦은 상세 상태로 작성 안내가 바뀌지 않음', async () => {
  const { HS, events } = setup();
  await HS.writing.start({ text: '사랑' });
  const detail = { get state() { assert.fail('이전 문구 상태를 표시함'); }, text: '가화만사성' };
  events.detail(detail);
});

test('초상화 요청은 기록 번호를 유지하고 거절되면 붓펜을 세지 않음', async () => {
  const { HS, events, logs, pens } = setup();
  HS.CONFIG.PORTRAIT = { TIMEOUT_MS: 0 };
  HS.app.go = () => {};
  let payload;
  HS.ros.sendPortrait = data => { payload = data; return true; };
  await HS.writing.start({ mode: 'portrait', text: '나', portrait: { total: 7 } });
  assert.equal(payload.id, 1);
  assert.equal(payload.total, 7);
  events.rejected('busy');
  assert.equal(logs[0][1], 'failed');
  assert.equal(pens(), 0);
  assert.equal(HS.writing.busy(), false);
});

test('긋는 중인 획을 대략의 시간에 맞춰 그리고 완료 신호로 다음 획으로 넘어감', async () => {
  const { HS, events, groups, env } = setup();
  const parts = [0, 0], classes = [new Set(), new Set()];
  const g = parts.map((_, i) => ({ i, classList: { toggle: (c, on) => classes[i][on ? 'add' : 'delete'](c) } }));
  HS.paper = { render() {}, strokeLength: () => 12, drawPart: (el, f) => { parts[el.i] = f; } };
  HS.api.textPreview = async () => ({ chars: [[]], timing: { speed: 6, pre_s: 1, post_s: 1 } });
  HS.screens.writing.enter({ text: '가' });
  await new Promise(r => setImmediate(r));
  groups.push(g);
  await HS.writing.start({ text: '가' });
  const d = { text: '가', state: 'WRITE', strokes: 2, stroke: 0 };
  events.detail(d);
  env.advance(2000);                              // 내리기 1초 + 긋기 2초 중 1초
  assert.equal(parts[0], 0.5);
  events.detail({ ...d, paused: true });
  env.advance(5000);                              // 일시정지 동안 멈춤
  assert.equal(parts[0], 0.5);
  events.detail(d);
  env.advance(9000);                              // 먼저 다 그리면 완료 신호를 기다림
  assert.equal(parts[0], 1);
  assert.ok(!classes[0].has('inked'));
  events.detail({ ...d, stroke: 1 });
  assert.ok(classes[0].has('inked'));
  assert.ok(classes[1].has('drawing') && !classes[1].has('inked'));
  assert.equal(parts[1], 0);
  events.done(true);
  assert.ok(classes[1].has('inked') && !classes[1].has('drawing'));
});

test('그리기 효과가 오류를 내도 진행과 완료 기록은 계속됨', async () => {
  const { HS, events, groups, logs, elements } = setup();
  HS.paper = { render() {} };                      // 예전 paper.js: strokeLength·drawPart 없음
  HS.api.textPreview = async () => ({ chars: [[]], timing: { speed: 6, pre_s: 1, post_s: 1 } });
  HS.screens.writing.enter({ text: '가' });
  await new Promise(r => setImmediate(r));
  const ink = [false, false];
  groups.push(ink.map((_, i) => ({ classList: { toggle: (c, on) => { if (c === 'inked') ink[i] = on; } } })));
  await HS.writing.start({ text: '가' });
  events.detail({ text: '가', state: 'WRITE', strokes: 2, stroke: 0 });
  events.detail({ text: '가', state: 'WRITE', strokes: 2, stroke: 1 });
  assert.deepEqual(ink, [true, false]);
  assert.match(elements['#writeCount'].textContent, /1 \/ 2획/);
  events.done(true);
  assert.deepEqual(logs, [[1, 'done', '']]);
});

test('쓰는 중 비상정지: 이유가 남고 붓펜은 한 번만 셈 (두 신호의 순서와 상관없이)', async () => {
  for (const statusFirst of [true, false]) {
    const { HS, events, logs, pens } = setup();
    await HS.writing.start({ text: '가' });
    HS.detail = { status: 'error', error: 'E16 비상정지' };
    if (statusFirst) HS.lock.lock('estop', 'E16 비상정지');     // app.js가 /robot_status = error에서 하는 일
    events.done(false);
    assert.equal(HS.locked, 'estop');
    assert.equal(pens(), 1);
    assert.equal(logs.length, 1);
    assert.equal(logs[0][1], 'failed');
    if (statusFirst) assert.match(logs[0][2], /E16/);
  }
});

test('이유를 모르는 실패는 작성 실패', async () => {
  const { HS, events } = setup();
  await HS.writing.start({ text: '가' });
  events.done(false);
  assert.equal(HS.locked, undefined);             // 이유를 잠깐 기다림
  events.noReason();
  assert.equal(HS.locked, 'write_failed');
});

test('실패 신호가 이유보다 먼저 와도 실제 사유로 잠그고 기록함 (12/17 실기)', async () => {
  for (const by of ['detail', 'status']) {
    const { HS, events, logs, pens } = setup();
    await HS.writing.start({ text: '가' });
    events.done(false);
    HS.detail = { status: 'error', error: 'E16 비상정지' };
    if (by === 'detail') events.detail(HS.detail);
    else HS.lock.lock('estop', 'E16 비상정지');
    events.noReason();                            // 늦은 타이머는 아무 일도 안 함
    assert.equal(HS.locked, 'estop');
    assert.equal(pens(), 1);
    assert.equal(logs.length, 1);
    assert.match(logs[0][2], /E16/);
    assert.equal(HS.writing.busy(), false);
  }
});

test('타이머: 걸린 시간은 일시정지를 빼고, 남은 시간은 실제 빠르기로 어림하고, 완성 화면에 걸린 시간을 넘김', async () => {
  const { HS, events, elements, env } = setup();
  const job = { text: '가나다' };
  HS.api.textPreview = async () => null;
  await HS.writing.start(job);
  HS.screens.writing.enter(job);
  assert.equal(elements['#writeClock'].textContent, '0:00');
  assert.match(elements['#writeLeft'].textContent, /계산 중/);
  const d = { text: '가나다', state: 'WRITE', strokes: 24 };
  events.detail({ ...d, stroke: 0 });
  env.advance(20000);                             // 붓 집기는 빠르기 계산에 안 들어감
  for (let i = 1; i <= 4; i++) { env.advance(5000); events.detail({ ...d, stroke: i }); }
  env.clockTick();
  assert.equal(elements['#writeClock'].textContent, '0:40');
  assert.match(elements['#writeLeft'].textContent, /약 1:40/);      // 20획 × 5초
  events.detail({ ...d, stroke: 4, paused: true });
  env.advance(60000);
  env.clockTick();
  assert.equal(elements['#writeClock'].textContent, '0:40');
  events.detail({ ...d, stroke: 4 });
  env.advance(1000);
  events.done(true);
  assert.equal(HS.writing.mmss(job.tookMs), '0:41');
});

// ── 12/19: 잠금으로 끊긴 작업 (다시 붙기 / 완성 / 다시 하기·처음으로) ──

test('화면 쪽 잠금 뒤에도 로봇이 쓰는 중이면 작성 중 화면에 다시 붙고 완료로 기록을 고침', async () => {
  const { HS, events, logs, screens, pens } = setup();
  await HS.writing.start({ text: '가나' });
  events.robot('writing');
  HS.lock.lock('robot_silent', '동작 중 /robot_status 5초 이상 수신 없음');
  assert.equal(HS.writing.busy(), false);
  assert.deepEqual(logs.at(-1).slice(0, 2), [1, 'failed']);
  HS.ros.robotStatus = () => 'writing';                 // 잠금이 풀린 뒤에도 로봇은 같은 작업을 쓰는 중
  assert.equal(HS.writing.rejoin(), true);
  assert.equal(HS.writing.busy(), true);
  assert.deepEqual(screens.at(-1), ['writing', '가나']);
  assert.equal(HS.writing.pendingRetry(), null);
  events.done(true);
  assert.deepEqual(logs.at(-1).slice(0, 2), [1, 'done']);
  assert.match(logs.at(-1)[2], /다시 붙어 완료/);
  assert.equal(pens(), 1);
  assert.equal(HS.writing.recentDone().job.text, '가나');
});

test('로봇이 쉬고 있으면 다시 붙지 않음 (끊긴 작업으로 남김)', async () => {
  const { HS, events } = setup();
  await HS.writing.start({ text: '가' });
  events.robot('writing');
  HS.lock.lock('network', '동작 중 rosbridge 연결 끊김');
  assert.equal(HS.writing.rejoin(), false);             // robotStatus 'idle'
  assert.equal(HS.writing.pendingRetry().job.text, '가');
});

test('잠긴 사이 성공 신호가 오면 다시 하기를 묻지 않고 완성 화면 (시간이 지나도)', async () => {
  const { HS, events, pens } = setup();
  await HS.writing.start({ text: '가' });
  HS.lock.lock('robot_silent', '동작 중 /robot_status 5초 이상 수신 없음');
  events.done(true);
  assert.equal(pens(), 1);
  assert.equal(HS.writing.pendingRetry(), null);
  assert.equal(HS.writing.recentDone().late, true);
  assert.equal(HS.writing.recentDone().job.text, '가');
});

test('로봇 오류로 끊긴 작업: 다시 하기 = 같은 주문을 처음부터 새 기록으로 보냄, 처음으로 = 버림', async () => {
  const { HS, events, sent, logs } = setup();
  await HS.writing.start({ mode: 'word', text: '가나다' });
  HS.detail = { status: 'error', error: 'E9 이어 쓰기: 길에서 3.1 mm 벗어나 멈춤' };
  events.done(false);
  assert.equal(HS.locked, 'robot_error');
  assert.equal(HS.writing.rejoin(), false);
  const it = HS.writing.pendingRetry();
  assert.equal(it.job.text, '가나다');
  assert.match(it.detail, /E9/);

  HS.ros.robotStatus = () => 'busy';                    // 로봇이 아직 준비 안 됨 → 보내지 않고 끊긴 작업은 그대로
  assert.equal(await HS.writing.retry(), false);
  assert.deepEqual(sent, ['가나다']);
  assert.ok(HS.writing.pendingRetry());

  HS.ros.robotStatus = () => 'idle';
  HS.api.startLog = async () => ({ id: 2 });
  assert.equal(await HS.writing.retry(), true);
  assert.deepEqual(sent, ['가나다', '가나다']);
  assert.equal(HS.writing.pendingRetry(), null);
  events.done(true);
  assert.deepEqual(logs.at(-1), [2, 'done', '']);
});

test('처음으로를 고르면 끊긴 작업을 지움', async () => {
  const { HS, events } = setup();
  await HS.writing.start({ text: '가' });
  HS.detail = { status: 'error', error: 'E4 보호정지' };
  events.done(false);
  assert.ok(HS.writing.pendingRetry());
  HS.writing.dismissRetry();
  assert.equal(HS.writing.pendingRetry(), null);
});
