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
    app: { mode: () => 'user', go: n => screens.push(n) },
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
