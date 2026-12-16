// node --test tests/writing.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync(require.resolve('../static/js/screens/writing.js'), 'utf8');

function setup(saved) {
  const events = {}, sent = [], logs = [], screens = [], timers = [];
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
    lock: { onLock: f => events.lock = f, isLocked: () => false, reasonText: reason => ({ ko: reason }),
      lock: reason => events.lock({ reason }) },
    ros: { on: (k, f) => events[k] = f, state: () => 'connected',
      robotStatus: () => 'idle', sendWriteText: t => sent.push(t) },
    app: { mode: () => 'user', current: () => 'writing', updatePenIndicator() {},
      go: (name, job) => screens.push([name, job.text]) },
    api: { startLog: async () => ({ id: 1 }), finishLog: (...args) => logs.push(args),
      penIncrement: async () => ({ count: ++pens }) },
  };
  class FakeDate extends Date { static now() { return saved ? Date.now() : clock; } }
  vm.runInNewContext(source, { window: { HS }, HS, clearTimeout() {}, console, Date: FakeDate,
    requestAnimationFrame: f => { frame = f; return 1; }, cancelAnimationFrame: () => { frame = null; },
    setTimeout: (f, ms) => { if (ms === 700) timers.push(f); if (ms === 3000) events.idle = f; return ms; },
    localStorage: { getItem: k => k === 'hanseokbot.job' ? JSON.stringify(saved) : null, setItem() {}, removeItem() {} } });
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
