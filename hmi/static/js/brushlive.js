/*
 * brushlive.js — 카메라 실시간 미리보기: 카메라 한 장을 서버로 보내고(hmi/portrait.py live) 초상화 칸 전체의 먹 그림을 받아
 * 종이의 초상화 칸에 그린다. 찍으면 서버가 이 먹 그림을 로봇 획으로 바꾼다 (선은 붓이 낼 수 있는 굵기까지만 가늘어짐).
 * 한 장 보내고 답이 오면 다음 장을 보낸다. 첫 그림이 올 때까지와 얼굴이 안 보일 때는 onState로 알린다 (화면이 로딩·안내 표시).
 *
 *   const live = HS.brushLive.start(videoEl, canvasEl, 'face', (st) => {});   // st: 'loading' | 'ok' | 'none'(얼굴·선 없음)
 *   live.setScope('collar');                               // 범위 바꾸기 (새 그림이 올 때까지 'loading')
 *   const shot = live.freeze();                            // 화면을 멈추고, 떠 있던 그림의 사진(Blob). 떠 있는 그림이 없으면 null
 *   live.resume();                                         // 다시 움직임
 *   live.stop();                                           // 끝
 */
window.HS = window.HS || {};

HS.brushLive = (function () {
  const SEND_W = 640, GAP_MS = 60;       // 서버로 보내는 크기 (가로), 장 사이 쉬는 시간
  const RETRY_MS = 500;                  // 그림을 못 받았을 때 다시 물어보는 간격
  const KEEP_MS = 1500;                  // 얼굴을 잠깐 놓쳐도 이만큼은 마지막 그림을 그대로 둔다 (깜빡임 막기)

  /** 바탕색을 투명하게: 종이 위에 먹만 보이도록 (바탕 = 가장 밝은 색) */
  function inkOnly(ctx, n) {
    const im = ctx.getImageData(0, 0, n, n), p = im.data;
    let top = 1;
    for (let i = 0; i < p.length; i += 4) if (p[i + 3] && p[i] > top) top = p[i];
    top -= 12;                                                             // JPEG 잡티
    for (let i = 0; i < p.length; i += 4) {
      if (!p[i + 3]) continue;
      p[i + 3] = Math.round(255 * Math.min(1, Math.max(0, 1 - p[i] / top) * 1.15));
      p[i] = p[i + 1] = p[i + 2] = 26;
    }
    ctx.putImageData(im, 0, 0);
  }

  function start(video, canvas, scope = 'face', onState = () => {}) {
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    let stopped = false, frozen = false, state = '';
    let shown = null, shownAt = -Infinity;                  // 지금 떠 있는 그림을 만든 사진, 그 시각

    function set(st) { if (st !== state) { state = st; onState(st); } }
    function clear(st) { shown = null; ctx.clearRect(0, 0, canvas.width, canvas.height); set(st); }

    async function once() {
      if (frozen || video.readyState < 2 || !video.videoWidth) return false;
      const c = document.createElement('canvas');
      c.width = SEND_W;
      c.height = Math.round(SEND_W * video.videoHeight / video.videoWidth);
      c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
      const shot = await new Promise((r) => c.toBlob(r, 'image/jpeg', 0.9));
      const asked = scope;
      const ink = shot && await HS.api.portraitLive(shot, asked);
      if (stopped || frozen || asked !== scope) return true;                    // 그사이 멈춤·범위 바뀜 → 버림
      if (!ink) { if (!shown || performance.now() - shownAt > KEEP_MS) clear('none'); return false; }
      const bmp = await createImageBitmap(ink);
      if (!stopped && !frozen && asked === scope) {
        // 그림 = 초상화 칸 전체 (정사각, portrait.py _paper)
        const n = canvas.width = canvas.height = Math.max(bmp.width, bmp.height);
        ctx.drawImage(bmp, (n - bmp.width) / 2, (n - bmp.height) / 2);
        if (asked !== 'group') inkOnly(ctx, n);
        shown = shot; shownAt = performance.now();
        set('ok');
      }
      bmp.close();
      return true;
    }
    (async () => {
      set('loading');
      while (!stopped) {
        let ok = false;
        try { ok = await once(); } catch (e) {              // 서버가 바쁘거나 없음: 오래되면 로딩으로
          if (!stopped && !frozen && shown && performance.now() - shownAt > 3 * KEEP_MS) clear('loading');
        }
        await sleep(ok ? GAP_MS : RETRY_MS);
      }
    })();

    return {
      freeze() { frozen = true; return shown; },
      resume() { frozen = false; },
      setScope(v) { scope = v; clear('loading'); },
      stop() { stopped = true; ctx.clearRect(0, 0, canvas.width, canvas.height); },
    };
  }

  return { start };
})();
