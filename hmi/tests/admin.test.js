// bun test tests  (또는 node --test tests/admin.test.js): 관리자 창이 켜진 동안의 가림 (screens/admin.js)
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const source = fs.readFileSync(require.resolve('../static/js/screens/admin.js'), 'utf8');

function setup(status) {
  const els = {}, s = { status, blk: [], robot: 'idle', exits: 0, starts: 0 };
  let mode = 'admin';
  const onLock = [];
  const el = () => ({ textContent: '', innerHTML: '', hidden: true, disabled: false, addEventListener(_, f) { this.click = f; }, classList: { toggle(c, on) { this[c] = on; } } });
  const HS = {
    ui: { $: (k) => els[k] ??= el(), esc: (t) => t },
    lock: { state: () => ({ locked: !!s.locked, reason: s.locked }), explain: (k) => ({ why: k }), isLocked: () => !!s.locked, autoReleasable: () => false, onLock: (f) => onLock.push(f) },
    ros: { robotStatus: () => s.robot },
    api: { adminQtStatus: async () => { if (!s.status) throw new Error('down'); return s.status; }, adminQt: async () => { s.starts++; } },
    app: { mode: () => mode, adminOpen: () => !s.exits, returnBlockers: () => s.blk, exitAdmin: () => { s.exits++; },
      cover: () => { mode = 'admin'; }, share: async () => { if (s.locked && s.blk.length) return; s.locked = null; mode = 'user'; } },
  };
  vm.runInNewContext(source, { window: { HS }, HS, setInterval() {}, clearInterval() {} });
  HS.screens.admin.init();
  s.lock = (why) => { s.locked = why; onLock.forEach((f) => f()); };
  s.mode = () => mode;
  return { s, els, admin: HS.screens.admin };
}
const ON = { mode: 'ros', running: true, msg: '', hold: false };
const settle = () => new Promise((r) => setImmediate(r));
const CLOSED = { mode: 'ros', running: false, msg: '앱이 종료됨 (코드 0).' };
const CRASH = { mode: 'ros', running: false, msg: '앱이 종료됨 (코드 3). rclpy를 불러오지 못함' };
const BUSY = [{ what: '움직이는 중', todo: '기다리세요' }];

test('창이 켜져 있어도 문제가 없으면 관람객이 쓰고, 문제가 생기면 막았다가 풀리면 다시 열림', async () => {
  const { s, admin } = setup(ON);
  await admin.enter(); await settle();
  assert.equal(s.mode(), 'user');
  s.blk = [{ what: '쓰는 중', todo: '', moving: true }]; admin.onRosStatus(); await settle();
  assert.equal(s.mode(), 'user');
  s.robot = 'error'; s.blk = [{ what: '로봇 오류', todo: '' }]; s.lock('robot_error'); await settle();
  assert.equal(s.mode(), 'admin');
  s.robot = 'busy'; s.blk = BUSY.map((x) => ({ ...x, moving: true })); admin.onRosStatus(); await settle();
  assert.equal(s.mode(), 'admin');                          // 복구 동작 중에는 아직 잠김
  s.robot = 'idle'; s.blk = []; admin.onRosStatus(); await settle();
  assert.equal(s.mode(), 'user');
  s.status = CRASH; await admin.refresh();
  assert.equal(s.mode(), 'admin');
});

test('로봇 오류 없이 생긴 잠금은 관리자가 단추로 확인해야 열림', async () => {
  const { s, els, admin } = setup(ON);
  await admin.enter(); await settle();
  s.lock('result_unknown'); await settle();
  await admin.refresh(); await settle();
  assert.equal(s.mode(), 'admin');
  assert.equal(els['#adAck'].hidden, false);
  els['#adAck'].click(); await settle();
  assert.equal(s.mode(), 'user');
});

test('작업면 보정 중이거나 보정을 모르는 예전 서버면 막음', async () => {
  for (const st of [{ ...ON, hold: true }, { mode: 'ros', running: true, msg: '' }]) {
    const { s, admin } = setup(st);
    await admin.enter(); await settle();
    assert.equal(s.mode(), 'admin');
  }
});

test('관리자가 창을 닫으면 저절로 첫 화면으로', async () => {
  const { s, admin } = setup(ON);
  await admin.enter();
  assert.deepEqual([s.starts, s.exits], [1, 0]);
  s.status = CLOSED;
  await admin.refresh(); await admin.refresh();
  assert.equal(s.exits, 1);
});

test('로봇이 움직이는 중에 닫으면 이유를 보이고 끝난 뒤 돌아감', async () => {
  const { s, els, admin } = setup(ON);
  await admin.enter();
  Object.assign(s, { status: CLOSED, blk: BUSY, robot: 'busy' });
  await admin.refresh();
  assert.equal(s.exits, 0);
  assert.match(els['#adWhy'].innerHTML, /움직이는 중.*기다리세요/);
  assert.equal(els['#adExit'].hidden, true);
  Object.assign(s, { blk: [], robot: 'idle' });
  await admin.refresh();
  assert.equal(s.exits, 1);
});

test('로봇 오류 중에 닫으면 저절로 돌아가지 않음', async () => {
  const { s, els, admin } = setup(ON);
  await admin.enter();
  Object.assign(s, { status: CLOSED, blk: BUSY, robot: 'error' });
  await admin.refresh();
  Object.assign(s, { blk: [], robot: 'idle' });
  await admin.refresh();
  assert.equal(s.exits, 0);
  assert.equal(els['#adExit'].hidden, false);
});

test('창이 안 켜지면 이유와 다시 열기, 저절로 돌아가지 않음', async () => {
  const { s, els, admin } = setup(CRASH);
  await admin.enter();
  await admin.refresh();
  assert.equal(s.exits, 0);
  assert.match(els['#adSub'].textContent, /rclpy/);
  assert.equal(els['#adOpen'].hidden, false);
});

test('새로고침 뒤에는 창을 새로 켜지 않고 이어서, 서버가 꺼지면 기다림', async () => {
  const { s, els, admin } = setup(null);
  await admin.enter(true);
  assert.deepEqual([s.starts, s.exits], [0, 0]);
  assert.match(els['#adTitle'].textContent, /서버/);
  s.status = CLOSED;                                        // 새로고침하는 사이 창을 닫은 것
  await admin.refresh();
  assert.equal(s.exits, 1);
});
