// node --test tests/lock.test.js  (또는 bun test ./lock.test.js)
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync(require.resolve('../static/js/lock.js'), 'utf8');

function setup({ local = null, remote = { locked: false } } = {}) {
  const store = local ? { 'hanseokbot.lock': JSON.stringify(local) } : {};
  const els = {}, screens = [], saved = [];
  const server = { ...remote };
  const el = () => ({ value: '', textContent: '', hidden: true, focus() {}, addEventListener() {}, classList: { add() {}, remove() {} } });
  const HS = {
    CONFIG: { ADMIN_MODAL_CLOSE_MS: 1 },
    ui: { $: k => els[k] ??= el(), nowStr: () => 'now', toast() {} },
    app: { mode: () => 'user', go: n => screens.push(n), land: () => screens.push('home') },
    api: { getLock: async () => ({ ...server }),
      setLock: async (reason, detail, since) => { saved.push(reason); Object.assign(server, { locked: true, reason, detail, since }); },
      releaseLock: async () => { server.locked = false; } },
  };
  vm.runInNewContext(source, { window: { HS }, HS, console: { warn() {}, info() {} }, setInterval() {}, setTimeout() {}, clearTimeout() {},
    localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; } } });
  return { HS, els, screens, server, saved };
}

test('대기 중 통신 끊김 잠금은 다시 연결되면 풀리고 첫 화면으로', async () => {
  const { HS, els, screens, server, saved } = setup();
  await HS.lock.init();
  HS.lock.lock('network', 'rosbridge 연결 끊김');
  assert.equal(els['#lockModal'].hidden, false);
  assert.equal(els['#lockAuto'].hidden, false);
  await HS.lock.autoRelease();
  assert.equal(HS.lock.isLocked(), false);
  assert.equal(server.locked, false);
  assert.deepEqual(saved, ['network']);
  assert.deepEqual(screens, ['home']);
  assert.equal(els['#lockModal'].hidden, true);
});

test('대기 중 로봇 노드가 꺼진 잠금도 다시 대기가 되면 풀림', async () => {
  const { HS } = setup();
  await HS.lock.init();
  HS.lock.lock('robot_silent', '대기 중 로봇 상태 수신 없음');
  await HS.lock.autoRelease();
  assert.equal(HS.lock.isLocked(), false);
});

test('동작 중 끊김과 다른 사유는 자동으로 풀지 않음', async () => {
  for (const [reason, detail] of [['network', '동작 중 rosbridge 연결 끊김'], ['network', '전송 실패'],
    ['robot_error', 'rosbridge 연결 끊김'], ['pen_drop', ''], ['write_failed', ''], ['robot_silent', '동작 중 /robot_status 5초 이상 수신 없음']]) {
    const { HS, els } = setup();
    await HS.lock.init();
    HS.lock.lock(reason, detail);
    await HS.lock.autoRelease();
    assert.equal(HS.lock.isLocked(), true, reason + detail);
    assert.equal(els['#lockAuto'].hidden, true);
  }
});

test('통신 끊김 뒤 로봇 오류가 나면 자동 해제를 막고, 서버 꺼짐은 막지 않음', async () => {
  const { HS } = setup();
  await HS.lock.init();
  HS.lock.lock('network', 'rosbridge 연결 끊김');
  HS.lock.lock('server', '');
  assert.equal(HS.lock.autoReleasable(), true);
  HS.lock.lock('robot_error', '');
  assert.equal(HS.lock.autoReleasable(), false);
});

test('서버에서 이미 풀린 예전 잠금은 시작할 때 보이지 않음', async () => {
  const old = { locked: true, reason: 'robot_error', detail: '', since: 'old', synced: true };
  const { HS, saved } = setup({ local: old });
  await HS.lock.init();
  assert.equal(HS.lock.isLocked(), false);
  assert.deepEqual(saved, []);
  const offline = setup({ local: { ...old, synced: false } });        // 서버에 못 올린 잠금은 유지
  await offline.HS.lock.init();
  assert.equal(offline.HS.lock.isLocked(), true);
  assert.deepEqual(offline.saved, ['robot_error']);
});

test('로봇 오류 번호로 잠금 사유를 고름', () => {
  const { HS } = setup();
  assert.deepEqual(['E16 비상정지', 'E17 관리자 정지', 'E19 제어권', 'E9 x', '', undefined].map(HS.lock.robotReason),
    ['estop', 'admin_stop', 'pendant_control', 'robot_error', 'robot_error', 'robot_error']);
});

test('잠금 창에 상황별 사유와 할 일을 보임', async () => {
  const { HS, els } = setup();
  await HS.lock.init();
  HS.lock.lock('robot_error', 'E2 거치대에 붓펜 없음 (닫은 폭 2.7 mm, 붓펜 범위 6.5~13)');
  assert.equal(els['#lockReason'].textContent, '사유: 거치대에 붓펜이 없음');
  assert.match(els['#lockTodo'].textContent, /붓펜을 꽂은 뒤 → 홈 이동/);
  assert.match(els['#lockLog'].textContent, /now · E2 거치대에/);
  const e = HS.lock.explain;
  assert.match(e('robot_error', 'E4 로봇 상태 3 SAFE_OFF (서보 꺼짐)').why, /서보가 꺼짐/);
  assert.match(e('robot_error', 'E4 로봇 상태 5 SAFE_STOP (보호정지)').why, /보호정지/);
  assert.match(e('network', '동작 중 rosbridge 연결 끊김').todo, /^붓이 종이에/);
  assert.equal(e('robot_error', 'E99 모르는 오류').why, e('robot_error', '').why);
  for (const r of ['pen_drop', 'network', 'timeout', 'result_unknown', 'robot_error', 'estop', 'admin_stop', 'pendant_control', 'robot_silent', 'write_failed', 'server'])
    assert.ok(e(r).why && e(r).en && e(r).todo, r);
});

test('잠긴 뒤 새로 생긴 문제도 사유에 이어서 보임', async () => {
  const { HS, els } = setup();
  await HS.lock.init();
  HS.lock.lock('network', '동작 중 rosbridge 연결 끊김');
  HS.lock.lock('estop', 'E16 로봇 상태 6 EMERGENCY_STOP (비상정지)');
  assert.match(els['#lockReason'].textContent, /끊김 \/ 이어서 비상정지 버튼이 눌림/);
  assert.match(els['#lockTodo'].textContent, /비상정지 버튼을 직접 푼 뒤/);
});

test('로봇이 거절한 이유를 관람객 말로 바꿈', () => {
  const { HS } = setup();
  assert.match(HS.lock.rejectText('칸 초과 20/18'), /너무 길어요/);
  assert.match(HS.lock.rejectText("글자 데이터 없음 ['꿹']"), /쓸 수 없는 글자/);
  assert.match(HS.lock.rejectText('error 상태'), /준비되지 않았어요/);
  assert.match(HS.lock.rejectText('모름'), /다른 문구로/);
});
