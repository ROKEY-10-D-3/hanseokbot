/*
 * screens/portrait.js — ③-2 붓 초상화: 글·사진(한 페이지) → 확인 → 그리기
 *
 * 1) 글·사진 (12/17: 이름 페이지와 사진 페이지를 합침)
 *    - 글: 이름이나 짧은 글. 안 쓰면 그림만 종이 가운데. 영어는 한글로 바꿔 수정 가능. 띄어쓰기 빼고 PORTRAIT.NAME_MAX(8)글자.
 *      자리는 서버 portrait.layout() 하나 (/api/portrait/layout): 그림 오른쪽 끝에 세로쓰기.
 *    - 그리는 범위(얼굴만·어깨까지·옷깃까지)와 캐릭터·그림(얼굴 인식 없이 어두운 선 그대로, 거울상 아님)
 *    - 오른쪽 종이: 카메라 그림을 고른 범위로 초상화 칸에, 글을 글 칸에 = 그려질 자리·크기 그대로 (brushlive.js). 첫 그림 전에는 로딩
 *    - 사진은 웹캠(누르면 떠 있던 그 장면) 또는 휴대폰 QR. 둘 다 같은 서버 세션(portrait_api.py)에 붙고, 글·범위를 바꾸면 세션도 바꾼다
 * 2) 확인: 로봇이 그릴 획 그대로(paper.js renderPortrait) + 예상 시간. 다시 찍기 / 이대로 그리기
 * 3) 이대로 그리기 → HS.writing.start({mode:'portrait', text:이름, portrait:job}) (작성 중·완성 화면은 글씨와 같음)
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.portrait = (function () {
  const { $, $$ } = HS.ui;
  const H = HS.hangul;
  const P = () => HS.CONFIG.PORTRAIT;
  let kind = 'empty';
  let goodName = '';         // 지금 쓸 수 있는 글 ('' = 그림만). 잘못됐거나 번역 중이면 null
  let live = null;           // 실시간 미리보기 (brushlive.js)
  let step = 'photo';
  let inside = false;        // 이 화면에 있는지 (서버 답을 기다리는 사이 나갔을 수 있음)
  let session = null;        // {token, name, url, qr_svg}
  let job = null;            // 변환 결과
  let stream = null;         // 웹캠
  let pollTimer = null;
  let shooting = false;
  let scope = 'face';        // 그리는 범위 (portrait.py SCOPES). 손님마다 처음 값으로
  let ready = { ok: true, reason: '' };   // 서버 변환 준비 상태 (/api/portrait/status)

  /* ── 글 ── */
  function nameText() {
    const raw = kind === 'english' ? $('#ptNameKo').value : $('#ptName').value;
    return raw.trim().replace(/\s+/g, ' ');
  }

  let layoutTimer = null, layoutSeq = 0;

  function renderName() {
    const text = nameText();
    const n = H.countChars(text);
    let err = '';
    $('#ptNameCount').textContent = n ? `${n} / ${P().NAME_MAX}` : '';
    $('#ptNameCount').classList.toggle('over', n > P().NAME_MAX);
    if (kind === 'mixed') err = '한글과 영어를 섞어 쓸 수 없어요 · Please use only English or only Korean';
    else if (kind === 'invalid') err = '영어 또는 한글만 입력해 주세요 · Letters only (English or Korean)';
    else if (text) {
      const v = H.validate(text, HS.data.exceptions, HS.data.available);
      if (!v.ok) err = `${v.msg} · ${v.msgEn}`;
      else if (n > P().NAME_MAX) err = `${P().NAME_MAX}글자까지 쓸 수 있어요 · Up to ${P().NAME_MAX} letters`;
    }
    goodName = err || (kind === 'english' && (!text || translating)) ? null : text;
    if (!ready.ok) err = '지금은 붓 초상화를 쓸 수 없어요 (관리자에게 알려 주세요) · Not available now';
    $('#ptNameErr').textContent = err;
    renderShoot();
    clearTimeout(layoutTimer);
    if (goodName === null) return;                                 // 고칠 때까지 종이는 앞 모습 그대로
    const seq = ++layoutSeq, want = goodName;
    layoutTimer = setTimeout(async () => {                         // 입력이 멈춘 뒤 0.2초
      try {
        const lay = await HS.api.portraitLayout(want);
        if (seq !== layoutSeq || step !== 'photo' || !inside) return;
        renderPaper(want, lay);
        await syncName();
      } catch (e) {
        if (seq !== layoutSeq || e.status === 409) return;         // 409 = 사진을 바꾸는 중: 끝나면 handleState가 다시 보냄
        goodName = null;
        $('#ptNameErr').textContent = e.message;
        renderShoot();
      }
    }, 200);
  }

  /** 종이: 빈 초상화 칸(점선) + 글. 실시간 그림은 초상화 칸 전체(서버가 칸 그대로 그려 보냄), 로딩 표시는 칸 안(여유 pad)에 맞춘다 */
  function renderPaper(text, lay) {
    HS.paper.renderPortrait($('#ptPaper'), { portrait: { strokes: [], box: lay.box }, name: { text, cells: lay.cells } });
    const [pw, ph] = lay.paper, [bx, by, side] = lay.box;
    [['#ptLive', 0], ['#ptLoad', lay.pad]].forEach(([id, pad]) => Object.assign($(id).style, {
      left: `${(bx + pad) / pw * 100}%`, top: `${(by + pad) / ph * 100}%`, width: `${(side - 2 * pad) / pw * 100}%`, height: `${(side - 2 * pad) / ph * 100}%`,
    }));
  }

  /** 세션의 글을 화면과 같게. 순서대로 하나씩 보내고, 이미 그림이 있으면 새 배치의 그림(job)이 담긴 상태를 돌려준다 */
  let nameQueue = Promise.resolve();
  function syncName() {
    const run = async () => {
      const s = session, want = goodName;
      if (!s || want === null || s.name === want) return null;
      const d = await HS.api.portraitName(s.token, want);
      s.name = want;
      return d;
    };
    const p = nameQueue.then(run);
    nameQueue = p.catch(() => {});
    return p;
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
  let trTimer = null, trSeq = 0, translating = false;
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
    translating = true;
    trSeq++;                                              // 앞 번역이 늦게 와도 버림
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
      translating = false;
      renderName();
    }, TR_DELAY_MS);
  }

  function onNameInput() {
    kind = detectKind($('#ptName').value);
    $('#ptConvBox').hidden = kind !== 'english';
    if (kind === 'english') scheduleTranslate();
    else { clearTimeout(trTimer); trSeq++; translating = false; $('#ptTrMsg').textContent = ''; }
    renderName();
  }

  /* ── 범위 ── */
  function renderScope() {
    const pic = ['picture', 'lineart', 'sheet'].includes(scope);
    $('#ptName').disabled = $('#ptNameKo').disabled = ['sheet','group'].includes(scope);
    $$('#ptScope [data-scope]').forEach((b) => {
      b.classList.toggle('on', b.dataset.scope === scope);
      b.setAttribute('aria-pressed', b.dataset.scope === scope);
    });
    $('#ptLive').classList.toggle('pt-flat', pic);
    $('#ptLive').style.objectFit = 'contain';
    $('#ptShootHint').textContent = ['sheet','group'].includes(scope)
      ? '글 없이 최대 크기 · 촬영 후 자동 배치 · Full sheet without text'
      : scope === 'lineart'
      ? '흰 배경의 검은 선화를 휴대폰에서 원본으로 보내 주세요 · Upload black lines on white'
      : scope === 'detail'
      ? '한 사람의 얼굴을 크게 담아 주세요. 촬영 후 눈과 입을 정리해요 · One face, refined after capture'
      : pic
      ? '캐릭터 그림을 카메라 앞에 들어 주세요. 검은 선이 또렷할수록 좋아요 · Hold up a picture with clear dark lines'
      : '화면 위 카메라를 보고 정면으로 앉아 주세요 · Look at the camera above the screen';
  }

  async function pickScope(v) {
    if (v === scope || shooting || !session || !$('#ptBusy').hidden) return;      // 사진을 바꾸는 중이면 그대로
    if (['sheet','group'].includes(v) && $('#ptName').value.trim()) {
      msg('종이 가득 그리려면 글을 먼저 비워 주세요 · Clear the text first', true);
      return;
    }
    const old = scope;
    const use = (s) => { scope = s; renderScope(); if (live) live.setScope(s); };
    use(v);
    msg('');
    try { await HS.api.portraitScope(session.token, v); } catch (e) {               // 휴대폰으로 올 사진용
      if (scope === v) use(old);
      msg(`범위를 바꾸지 못했어요 · ${e.message}`, true);
    }
  }

  /* ── 사진 ── */
  /** 새 세션. QR 주소는 늘 같아서 휴대폰 페이지를 열어 둔 채 계속 보낼 수 있다 (12/17) */
  async function newSession() {
    await closeSession();
    const s = await HS.api.portraitStart(goodName || '', scope);
    if (!inside) { HS.api.portraitClose(s.token).catch(() => {}); return false; }
    session = s;
    const svg = s.qr_svg || qrSvg(s.url);                  // 서버 SVG(python qrcode)가 없으면 브라우저에서 그림 (vendor/qrcode.js)
    $('#ptQr').innerHTML = svg || '';
    $('#ptQr').hidden = !svg;
    $('#ptUrl').textContent = s.url;
    renderPaper(s.name, s.layout);
    renderShoot();
    return true;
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
  function busy(on) { $('#ptBusy').hidden = !on; }
  function renderShoot() {
    const readyForFile = session && ready.ok && goodName !== null && !shooting;
    $('#ptFile').disabled = !readyForFile;
    $('#ptShoot').disabled = !stream || !readyForFile;
  }

  /** 종이 위 안내: 첫 그림 전 로딩 / 얼굴·그림이 안 보임 / 카메라 없음. st = 'ok'면 숨김 */
  function renderLoad(st) {
    const pic = ['picture', 'lineart', 'sheet'].includes(scope);
    $('#ptLoad').hidden = st === 'ok';
    $('#ptLoad').classList.toggle('wait', st !== 'loading');
    $('#ptLoadMsg').innerHTML = {
      loading: '미리보기를 준비하고 있어요<br>Getting the preview ready',
      none: pic ? '그림을 카메라에 비춰 주세요<br>Show a picture to the camera' : '얼굴을 카메라에 비춰 주세요<br>Show your face to the camera',
      nocam: '휴대폰으로 사진을 보내 주세요<br>Please send a photo from your phone',
    }[st] || '';
  }

  async function startCamera() {
    stopCamera();
    const v = $('#ptVideo');
    renderLoad('loading');
    const fail = (t) => { renderLoad('nocam'); renderShoot(); msg(t); };
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      fail('이 PC에서 카메라를 쓸 수 없어요. 휴대폰 QR로 보내 주세요 · No camera, please use the QR code');
      return;
    }
    try {
      const got = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' }, audio: false });
      if (step !== 'photo' || !inside || stream) { got.getTracks().forEach((t) => t.stop()); return; }
      stream = got;
      v.srcObject = stream;
      v.hidden = false;
      $('#ptLive').hidden = false;
      live = HS.brushLive.start(v, $('#ptLive'), scope, renderLoad);
      renderShoot();
    } catch (e) {
      console.warn('[portrait] 카메라 열기 실패', e);
      if (step === 'photo' && inside) fail('카메라를 열지 못했어요. 휴대폰 QR로 보내 주세요 · Camera unavailable, please use the QR code');
    }
  }

  function stopCamera() {
    if (live) { live.stop(); live = null; }
    $('#ptLive').hidden = true;
    $('#ptLoad').hidden = true;
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = null;
    const v = $('#ptVideo');
    v.srcObject = null;
    v.hidden = true;
  }

  /** 누른 순간 종이에 떠 있던 그림 그대로 (카운트다운 없음, 12/16). 떠 있는 그림이 없으면 지금 영상을 찍어 보냄 */
  async function shoot(file = null) {
    if ($(file ? '#ptFile' : '#ptShoot').disabled || shooting || !inside || step !== 'photo') return;
    const current = session;
    shooting = true;
    renderShoot();
    const cam = live;
    let blob = file || (cam ? cam.freeze() : null);
    let shown = !file && !!blob;
    try {
      if (!blob) {
        const v = $('#ptVideo');
        const cv = document.createElement('canvas');
        cv.width = v.videoWidth; cv.height = v.videoHeight;
        cv.getContext('2d').drawImage(v, 0, 0);
        blob = await new Promise((r) => cv.toBlob(r, 'image/jpeg', 0.92));
      }
      if ($('#ptCrop').checked) {
        blob = await selectArtRegion(blob);
        if (!blob) return;
        shown = false;
      }
      if (!inside || session !== current) return;
      busy(true);
      await syncName();
      const result = await HS.api.portraitPhoto(current.token, blob, shown, scope, file?.name || '');
      if (session === current) await handleState(result);
    } catch (e) {
      msg(`사진을 보내지 못했어요 · Upload failed (${e.message})`, true);
    } finally {
      busy(false);
      shooting = false;
      if (step === 'photo' && cam) cam.resume();
      renderShoot();
    }
  }

  function startPoll() {
    stopPoll();
    let asking = false;
    pollTimer = setInterval(async () => {
      if (!session || step !== 'photo' || shooting || asking) return;
      asking = true;
      const s = session;
      try {
        const d = await HS.api.portraitGet(s.token);
        if (s === session && !shooting) await handleState(d);
      } catch (e) {
        if (e.status === 404 && s === session && inside) await newSession().catch(() => {});      // 10분이 지남 → 세션만 새로 (QR은 그대로)
      } finally { asking = false; }
    }, P().POLL_MS);
  }
  function stopPoll() { clearInterval(pollTimer); pollTimer = null; }

  /** 서버 세션 상태 → 화면 (웹캠·휴대폰 공통) */
  async function handleState(d) {
    if (step !== 'photo' || !inside) return;
    if (d.state === 'processing') { busy(true); msg('휴대폰 사진을 받았어요. 바꾸는 중… · Converting your photo…'); HS.app.resetIdle(); return; }
    if (!shooting) busy(false);
    if (d.state === 'error') { msg(d.error || '변환하지 못했어요', true); return; }
    if (d.state !== 'ready' || !d.job) return;
    if (goodName === null) { msg('사진을 받았어요. 글을 고치면 이어서 보여 드려요 · Photo received, please fix the text', true); return; }
    const renamed = await syncName();                      // 휴대폰 사진이 오는 사이 글을 바꿨으면 새 배치로
    if (step !== 'photo' || !inside) return;
    job = (renamed && renamed.job) || d.job;
    const link = $('#ptDownload');
    link.hidden = !job.preview;
    link.href = HS.api.portraitPreviewUrl(session.token);
    link.download = d.preview_name || '한석봇_예상.png';
    show('preview');
    HS.app.resetIdle();
  }

  /* ── 확인 ── */
  function showPreview() {
    stopCamera();
    stopPoll();
    HS.paper.renderPortrait($('#ptPaper'), job);
    const s = job.stats || {};
    const min = s.est_time_s ? Math.max(1, Math.round(s.est_time_s / 60)) : null;
    $('#ptStats').textContent = `획 ${s.strokes ?? job.portrait.strokes.length}개` + (job.name.cells.length ? ` + 글 ${job.name.cells.length}글자` : '')
      + (s.faces ? ' · 얼굴 ' + s.faces + '명' : '')
      + (s.ink_mm ? ' · ' + (s.rotation ? '세로' : '가로') + ' ' + s.ink_mm.map(Math.round).join('×') + ' mm' : '')
      + (s.precision ? ' · 붓펜 측정표 기준 예상도' : '')
      + (min ? ` · 약 ${min}분 (추정) · about ${min} min` : '');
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
    const order = ['photo', 'preview'];
    $$('#scr-portrait .pt-steps li').forEach((li) => {
      const i = order.indexOf(li.dataset.step), k = order.indexOf(s);
      li.classList.toggle('on', i === k);
      li.classList.toggle('done', i < k);
    });
    $$('#scr-portrait .pt-pane').forEach((p) => { p.hidden = p.dataset.pane !== s; });
    busy(false);
    $('#ptBelow').textContent = s === 'photo' ? '원본은 저장하지 않아요 · Original photos are not stored' : 'PNG를 저장하면 이 기기에 남아요 · Downloads stay on this device';
    if (s === 'preview') showPreview();
  }

  /** 글·사진 페이지를 연다 (처음, 다시 찍기). 글·범위는 그대로 둔다 */
  async function openPhoto() {
    job = null;
    $('#ptDownload').removeAttribute('href');
    msg('');
    show('photo');
    renderScope();
    renderShoot();
    if (!ready.ok) return;
    startCamera();
    try { if (!(await newSession())) return; } catch (e) { msg(e.message, true); return; }
    startPoll();
  }

  async function closeSession() {
    const s = session;
    session = null;
    if (s) { try { await HS.api.portraitClose(s.token); } catch (_) {} }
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
      $('#ptShoot').addEventListener('click', () => shoot());
      $('#ptFile').addEventListener('click', () => $('#ptPick').click());
      $('#ptPick').addEventListener('change', e => {
        const file = e.target.files[0];
        e.target.value = '';
        if (file) shoot(file);
      });
      // Enter = 찍기 (12/18 사용자 요청). 사진 단계에서만, 한글 조합 중·누르고 있기·잠금·관리자 가림 중에는 안 함
      document.addEventListener('keydown', (e) => {
        if (document.querySelector('dialog[open]') || e.key !== 'Enter' || e.isComposing || e.repeat || !inside || step !== 'photo') return;
        if (HS.lock.isLocked() || HS.app.mode() === 'admin') return;
        e.preventDefault();
        shoot();                                            // 단추가 꺼져 있으면(카메라·이름 확인 전) shoot()이 그냥 돌아감
      });
      $$('#ptScope [data-scope]').forEach((b) => b.addEventListener('click', () => pickScope(b.dataset.scope)));
      $('#ptRetake').addEventListener('click', openPhoto);
      $('#ptDraw').addEventListener('click', draw);
    },
    async enter() {
      inside = true;
      $('#ptName').value = '';
      $('#ptNameKo').value = '';
      $('#ptCrop').checked = false;
      scope = 'face';
      session = null;
      HS.paper.renderPortrait($('#ptPaper'), null);
      onNameInput();
      await checkReady();
      if (!inside) return;
      renderName();
      await openPhoto();
    },
    leave() { document.getElementById('artRegion')?.close(); inside = false; stopCamera(); stopPoll(); shooting = false; if (step !== 'preview' || !HS.writing.busy()) closeSession(); },
  };
})();
