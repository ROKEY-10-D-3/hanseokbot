/*
 * screens/portrait.js — ③-2 붓 초상화: 이름 → 사진 → 미리보기 → 그리기
 *
 * 1) 글: 이름이나 짧은 글 (한글 그대로, 영어 이름은 한글로 바꿔 수정 가능). 띄어쓰기 빼고 PORTRAIT.NAME_MAX(8)글자.
 *    그림 오른쪽 끝에 세로쓰기(칸 20 mm, 4자·어절마다 왼쪽으로 열 바꿈, 최대 2열), 아래쪽 맞춤 (배치는 서버 portrait.layout() 하나: /api/portrait/layout).
 *    '이름 없이 그림만': 빈 이름으로 세션을 만들고 그림을 종이 가운데에 둔다.
 * 2) 사진: 두 길 모두 같은 서버 세션(portrait_api.py)에 붙는다.
 *    - 웹캠(기본): 누르면 미리보기에 떠 있던 그 장면을 바로 POST, 보인 선 그대로 획이 됨 (사진은 서버가 변환 뒤 버림)
 *    - 휴대폰(보조): QR → 휴대폰 페이지에서 사진 올림 → 이 화면이 1초마다 세션 상태를 확인
 * 3) 미리보기: 로봇이 그릴 획 그대로(paper.js renderPortrait) + 예상 시간. 다시 찍기 / 이대로 그리기
 * 4) 이대로 그리기 → HS.writing.start({mode:'portrait', text:이름, portrait:job}) (작성 중·완성 화면은 글씨와 같음)
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.portrait = (function () {
  const { $, $$ } = HS.ui;
  const H = HS.hangul;
  const P = () => HS.CONFIG.PORTRAIT;
  let kind = 'empty';
  let live = null;          // 실시간 붓 그림 미리보기 (brushlive.js)
  let step = 'name';
  let session = null;        // {token, url, qr_svg}
  let job = null;            // 변환 결과
  let stream = null;         // 웹캠
  let pollTimer = null;
  let shooting = false;
  let ready = { ok: true, reason: '' };   // 서버 변환 준비 상태 (/api/portrait/status)

  /* ── 1) 이름 ── */
  function nameText() {
    const raw = kind === 'english' ? $('#ptNameKo').value : $('#ptName').value;
    return raw.trim().replace(/\s+/g, ' ');
  }

  let layoutTimer = null, layoutSeq = 0;

  function renderName() {
    const text = nameText();
    let err = '';
    let ok = false;
    const n = H.countChars(text);
    $('#ptNameCount').textContent = n ? `${n} / ${P().NAME_MAX}` : '';
    $('#ptNameCount').classList.toggle('over', n > P().NAME_MAX);
    if (kind === 'mixed') err = '한글과 영어를 섞어 쓸 수 없어요 · Please use only English or only Korean';
    else if (kind === 'invalid') err = '영어 또는 한글만 입력해 주세요 · Letters only (English or Korean)';
    else if (kind !== 'empty' && text) {
      const v = H.validate(text, HS.data.exceptions, HS.data.available);
      if (!v.ok) err = `${v.msg} · ${v.msgEn}`;
      else if (n > P().NAME_MAX) err = `${P().NAME_MAX}글자까지 쓸 수 있어요 · Up to ${P().NAME_MAX} letters`;
      else ok = true;
    }
    if (!ready.ok) { ok = false; err = '지금은 붓 초상화를 쓸 수 없어요 (관리자에게 알려 주세요) · Not available now'; }
    $('#ptNameErr').textContent = err;
    $('#ptNameOk').disabled = !ok;
    $('#ptNoName').disabled = !ready.ok;
    // 미리보기: 서버 배치(초상화 칸 + 글 칸)를 받아 그림 (입력이 멈춘 뒤 0.2초)
    clearTimeout(layoutTimer);
    if (!(text && ok)) { HS.paper.renderPortrait($('#ptPaper'), null); return; }
    const seq = ++layoutSeq;
    layoutTimer = setTimeout(async () => {
      try {
        const lay = await HS.api.portraitLayout(text);
        if (seq === layoutSeq && step === 'name') HS.paper.renderPortrait($('#ptPaper'), previewOf(text, lay));
      } catch (e) {
        if (seq !== layoutSeq) return;
        $('#ptNameErr').textContent = e.message;
        $('#ptNameOk').disabled = true;
      }
    }, 200);
  }

  /** 사진 전 미리보기: 빈 초상화 칸(점선) + 글 */
  function previewOf(text, lay) {
    return { portrait: { strokes: [], box: lay.box }, name: { text, cells: lay.cells } };
  }

  /** 영어 판정: 이름 화면과 달리 짧은 글도 받으므로 흔한 문장부호(, . ! ? ' -)는 허용 */
  function detectKind(text) {
    const k = H.detectName(text);
    if (k === 'invalid' && /^[A-Za-z ,.!?'’-]+$/.test(text) && /[A-Za-z]/.test(text)) return 'english';
    return k;
  }

  /**
   * 영어 → 한국어 칸 (원하는 글자 화면과 같은 번역 /api/translate)
   *  - 문장은 뜻으로 번역하고, 문장 속 이름(대문자로 시작·이름 사전)만 소리대로: I love you, Tom → 톰 사랑해요
   *  - 대문자로 시작하는 1~3단어는 이름으로 보고 소리대로: Michael Jackson → 마이클 잭슨
   *    (단, 자주 쓰는 문구 사전에 있으면 뜻으로: Love → 사랑, Happy Birthday → 생일 축하해요)
   *  - 번역기를 못 쓰면 예전처럼 소리대로 바꾸고 직접 고치라고 안내
   */
  const TR_DELAY_MS = 350;
  let trTimer = null, trSeq = 0;
  async function toKoreanText(text) {
    const T = HS.translate;
    const ws = T.words(text);
    let names = ws.filter((w) => w.auto).map((w) => w.en);
    const nameLike = ws.length >= 1 && ws.length <= 3 && ws.every((w) => /^[A-Z]/.test(w.en)) && names.length < ws.length;
    if (nameLike) {
      const r0 = await T.toKorean(text, []);
      if (r0.raw === '(문구 사전)') return r0.ko;          // 자주 쓰는 문구는 뜻으로
      names = ws.map((w) => w.en);                        // 아니면 통째로 이름
    }
    return (await T.toKorean(text, names)).ko;
  }
  function scheduleTranslate() {
    clearTimeout(trTimer);
    const en = $('#ptName').value.trim();
    if (kind !== 'english' || !en) return;
    $('#ptTrMsg').textContent = '번역 중… · Translating…';
    trTimer = setTimeout(async () => {
      const seq = ++trSeq;
      try {
        const ko = await toKoreanText(en);
        if (seq !== trSeq) return;                         // 그새 입력이 바뀜
        $('#ptNameKo').value = ko;
        $('#ptTrMsg').textContent = '번역이 어색하면 고쳐 주세요. 이름은 소리대로 써요 · Edit if it looks wrong';
      } catch (e) {
        if (seq !== trSeq) return;
        $('#ptNameKo').value = H.englishToHangul(en.replace(/[^A-Za-z ]/g, ' '));
        $('#ptTrMsg').textContent = '번역기를 쓸 수 없어 소리대로 바꿨어요. 직접 고쳐 주세요 · Translator offline, please edit';
      }
      renderName();
    }, TR_DELAY_MS);
  }

  function onNameInput() {
    kind = detectKind($('#ptName').value);
    $('#ptConvBox').hidden = kind !== 'english';
    if (kind === 'english') scheduleTranslate();
    else { clearTimeout(trTimer); trSeq++; $('#ptTrMsg').textContent = ''; }
    renderName();
  }

  /** only = 이름 없이 그림만 (그림은 종이 가운데) */
  async function confirmName(only = false) {
    if ($(only ? '#ptNoName' : '#ptNameOk').disabled) return;
    $('#ptNameOk').disabled = $('#ptNoName').disabled = true;
    try {
      await closeSession();
      session = await HS.api.portraitStart(only ? '' : nameText());
    } catch (e) {
      renderName();
      $('#ptNameErr').textContent = e.message;
      return;
    }
    show('photo');
  }

  /* ── 2) 사진 ── */
  function showPhoto() {
    const svg = session.qr_svg || qrSvg(session.url);      // 서버 SVG(python qrcode)가 없으면 브라우저에서 그림 (vendor/qrcode.js)
    $('#ptQr').innerHTML = svg || '';
    $('#ptQr').hidden = !svg;
    $('#ptUrl').textContent = session.url;
    msg('');
    startCamera();
    startPoll();
  }

  /** 주소 → QR SVG 문자열 (vendor/qrcode.js). 라이브러리가 없으면 '' (화면은 주소 글자만) */
  function qrSvg(text) {
    if (!text || typeof window.qrcode !== 'function') return '';
    try {
      const q = window.qrcode(0, 'M');
      q.addData(text);
      q.make();
      return q.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
    } catch (e) {
      console.error(e);
      return '';
    }
  }

  function msg(t, err) { const m = $('#ptPhotoMsg'); m.textContent = t; m.classList.toggle('err', !!err); }

  async function startCamera() {
    stopCamera();
    const v = $('#ptVideo');
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      $('#ptShoot').disabled = true;
      msg('이 PC에서 카메라를 쓸 수 없어요. 휴대폰 QR로 보내 주세요 · No camera, please use the QR code');
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' }, audio: false });
      if (step !== 'photo') { stopCamera(); return; }
      v.srcObject = stream;
      v.hidden = false;                                   // 원본 영상은 안 보이게(.pt-src) 두고 붓 그림으로 바꿔 보여 줌
      $('#ptLive').hidden = false;
      live = HS.brushLive.start(v, $('#ptLive'));
      $('#ptShoot').disabled = false;
    } catch (e) {
      console.warn('[portrait] 카메라 열기 실패', e);
      $('#ptShoot').disabled = true;
      msg('카메라를 열지 못했어요. 휴대폰 QR로 보내 주세요 · Camera unavailable, please use the QR code');
    }
  }

  function stopCamera() {
    if (live) { live.stop(); live = null; }
    $('#ptLive').hidden = true;
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = null;
    const v = $('#ptVideo');
    v.srcObject = null;
    v.hidden = true;
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  /** 누른 순간 화면에 떠 있던 그림 그대로 (카운트다운 없음, 12/16). 서버 그림이 아직 없었으면 지금 영상을 찍어 보냄 */
  async function shoot() {
    if (shooting || !stream || !session) return;
    shooting = true;
    $('#ptShoot').disabled = true;
    const cam = live;
    let blob = cam ? cam.freeze() : null;
    const shown = !!blob;
    try {
      if (!blob) {
        const v = $('#ptVideo');
        const cv = document.createElement('canvas');
        cv.width = v.videoWidth; cv.height = v.videoHeight;
        cv.getContext('2d').drawImage(v, 0, 0);
        blob = await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.92));
      }
      busy(true);
      handleState(await HS.api.portraitPhoto(session.token, blob, shown));
    } catch (e) {
      msg(`사진을 보내지 못했어요 · Upload failed (${e.message})`, true);
    } finally {
      busy(false);
      shooting = false;
      if (step === 'photo') { if (cam) cam.resume(); $('#ptShoot').disabled = !stream; }
    }
  }

  function busy(on) { $('#ptBusy').hidden = !on; }

  function startPoll() {
    stopPoll();
    pollTimer = setInterval(async () => {
      if (!session || step !== 'photo' || shooting) return;
      try { handleState(await HS.api.portraitGet(session.token)); } catch (e) {
        if (e.status === 404) { msg('시간이 지났어요. 이름부터 다시 해 주세요 · Session expired', true); stopPoll(); }
      }
    }, P().POLL_MS);
  }
  function stopPoll() { clearInterval(pollTimer); pollTimer = null; }

  /** 서버 세션 상태 → 화면 (웹캠·휴대폰 공통) */
  function handleState(d) {
    if (step !== 'photo') return;
    if (d.state === 'processing') { busy(true); msg('휴대폰 사진을 받았어요. 바꾸는 중… · Converting your photo…'); return; }
    busy(false);
    if (d.state === 'error') { msg(d.error || '변환하지 못했어요', true); return; }
    if (d.state === 'ready' && d.job) { job = d.job; show('preview'); }
    HS.app.resetIdle();
  }

  /* ── 3) 미리보기 ── */
  function showPreview() {
    stopCamera();
    stopPoll();
    HS.paper.renderPortrait($('#ptPaper'), job);
    const s = job.stats || {};
    const min = s.est_time_s ? Math.max(1, Math.round(s.est_time_s / 60)) : null;
    $('#ptStats').textContent = `획 ${s.strokes ?? job.portrait.strokes.length}개` + (job.name.cells.length ? ` + 글 ${job.name.cells.length}글자` : '')
      + (min ? ` · 약 ${min}분 (추정) · about ${min} min` : '');
    $('#ptBelow').textContent = '';
  }

  function draw() {
    if (!job) return;
    // 작업 파일은 그리기를 시작한 사진만 서버에 남긴다 (실패해도 그리기는 계속)
    if (session) HS.api.portraitDraw(session.token).catch((e) => console.warn('[portrait] 작업 파일 저장 실패:', e));
    HS.writing.start({ mode: 'portrait', text: job.name.text, pron: '', meaning: '', portrait: job });
  }

  /* ── 단계 전환 ── */
  function show(s) {
    step = s;
    const order = ['name', 'photo', 'preview'];
    $$('#scr-portrait .pt-steps li').forEach((li) => {
      const i = order.indexOf(li.dataset.step), k = order.indexOf(s);
      li.classList.toggle('on', i === k);
      li.classList.toggle('done', i < k);
    });
    $$('#scr-portrait .pt-pane').forEach((p) => { p.hidden = p.dataset.pane !== s; });
    busy(false);
    if (s === 'name') { stopCamera(); stopPoll(); job = null; renderName(); setTimeout(() => $('#ptName').focus(), 80); }
    if (s === 'photo') { job = null; HS.paper.renderPortrait($('#ptPaper'), previewOf(session.name, session.layout)); showPhoto(); }
    if (s === 'preview') showPreview();
    $('#ptBelow').textContent = s === 'photo' ? '사진은 저장하지 않아요. 그리기를 누르면 그림 선과 이름만 PC에 남아요 · Your photo is not stored; only the drawn lines and name are kept' : '';
  }

  async function closeSession() {
    const s = session;
    session = null;
    if (s) { try { await HS.api.portraitClose(s.token); } catch (_) {} }
  }

  async function retake() {
    // 같은 이름으로 새 세션 (QR도 새로): 휴대폰에서 예전 페이지로 다시 올려도 섞이지 않게
    const name = session ? session.name : nameText();     // '' = 그림만
    await closeSession();
    try { session = await HS.api.portraitStart(name); } catch (e) { show('name'); $('#ptNameErr').textContent = e.message; return; }
    show('photo');
  }

  async function checkReady() {
    try { ready = await HS.api.portraitStatus(); } catch (_) { ready = { ok: false, reason: '서버 응답 없음' }; }
    if (!ready.ok) console.warn('[portrait] 초상화 변환을 쓸 수 없음:', ready.reason);
  }

  return {
    init() {
      const card = $('#cardPortrait');
      if (!P().ENABLED) { card.hidden = true; } else { card.parentElement.classList.add('four'); }
      $('#ptName').addEventListener('input', onNameInput);
      $('#ptNameKo').addEventListener('input', renderName);
      $('#ptNameOk').addEventListener('click', () => confirmName());
      $('#ptNoName').addEventListener('click', () => confirmName(true));
      $('#ptShoot').addEventListener('click', shoot);
      $('#ptBackName').addEventListener('click', () => { closeSession(); show('name'); });
      $('#ptRetake').addEventListener('click', retake);
      $('#ptDraw').addEventListener('click', draw);
    },
    async enter() {
      $('#ptName').value = '';
      $('#ptNameKo').value = '';
      $('#ptTrMsg').textContent = '';
      kind = 'empty';
      session = null;
      show('name');
      await checkReady();
      renderName();
    },
    leave() { stopCamera(); stopPoll(); shooting = false; if (step !== 'preview' || !HS.writing.busy()) closeSession(); },
    onEnter() {
      if (step === 'name') confirmName();
      else if (step === 'photo') shoot();
      else if (step === 'preview') draw();
    },
    onEsc() { HS.app.go('home'); },
  };
})();
