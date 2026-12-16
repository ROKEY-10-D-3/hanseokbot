/*
 * brushlive.js — 웹캠 영상을 실시간 '붓 먹선' 그림으로 바꿔 캔버스에 그린다 (붓 초상화 사진 단계 미리보기)
 *
 * 방식: portrait/claude/lineart.py xdog_response()와 같은 XDoG(Winnemöller 2012)를 브라우저에서 작게(가로 320px) 계산
 *   회색조 → 밝기 늘이기(대비 보정) → 가우시안 두 번(σ, kσ) → d = (1+p)·g1 − p·g2 → 먹 = 1 + tanh(φ(d − ε)) (d < ε)
 *   → 프레임 사이 평균(깜빡임 줄이기) → 한지색 바탕에 먹색.
 * 위 그림은 바탕이고, 서버(hmi/portrait.py live)가 찍었을 때와 같은 방식으로 바꾼 먹 그림이 오면 그것을 보여 준다 (12/16).
 *   한 장 보내고 답이 오면 다음 장을 보낸다. 얼굴이 없거나 서버가 늦으면(STALE_MS) 다시 바탕 그림.
 *
 *   const live = HS.brushLive.start(videoEl, canvasEl);   // 시작
 *   const shot = live.freeze();                            // 화면을 멈추고, 떠 있던 서버 그림의 사진(Blob). 바탕 그림이었으면 null
 *   live.resume();                                         // 다시 움직임
 *   live.stop();                                           // 끝
 */
window.HS = window.HS || {};

HS.brushLive = (function () {
  const W = 480;                         // 계산 해상도 (가로). 화면에는 CSS로 늘려서 보여 줌
  const SIGMA = 1.0, K = 1.6, P = 20, EPS = 0.02, PHI = 10;
  const SMOOTH = 0.45;                   // 이전 프레임 비중 (깜빡임 줄이기)
  const SEND_W = 640, GAP_MS = 60;       // 서버로 보내는 크기 (가로), 장 사이 쉬는 시간
  const STALE_MS = 2500;                 // 서버 그림이 이보다 오래되면 바탕 그림으로
  const RETRY_MS = 1000;                 // 서버가 그림을 못 줄 때 다시 물어보는 간격
  const PAPER = [251, 247, 236];         // --paper (#fbf7ec)
  const INK = [29, 26, 23];              // --ink-deep (#1d1a17)

  /** 1차원 가우시안 커널 */
  function kernel(sigma) {
    const r = Math.max(1, Math.ceil(sigma * 3));
    const k = new Float32Array(2 * r + 1);
    let s = 0;
    for (let i = -r; i <= r; i++) { k[i + r] = Math.exp(-(i * i) / (2 * sigma * sigma)); s += k[i + r]; }
    for (let i = 0; i < k.length; i++) k[i] /= s;
    return k;
  }

  /** 분리형 가우시안 (가로 → 세로), 가장자리는 끝 값 반복 */
  function blur(src, w, h, k, tmp, out) {
    const r = (k.length - 1) >> 1;
    for (let y = 0; y < h; y++) {
      const row = y * w;
      for (let x = 0; x < w; x++) {
        let s = 0;
        for (let i = -r; i <= r; i++) {
          const xx = x + i < 0 ? 0 : x + i >= w ? w - 1 : x + i;
          s += src[row + xx] * k[i + r];
        }
        tmp[row + x] = s;
      }
    }
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        let s = 0;
        for (let i = -r; i <= r; i++) {
          const yy = y + i < 0 ? 0 : y + i >= h ? h - 1 : y + i;
          s += tmp[yy * w + x] * k[i + r];
        }
        out[y * w + x] = s;
      }
    }
  }

  function start(video, canvas) {
    const k1 = kernel(SIGMA), k2 = kernel(SIGMA * K);
    const grab = document.createElement('canvas');
    const gctx = grab.getContext('2d', { willReadFrequently: true });
    const ctx = canvas.getContext('2d');
    let w = 0, h = 0, gray, tmp, g1, g2, prev, img, raf = 0, stopped = false, frozen = false;
    let shown = null;                     // 지금 떠 있는 서버 그림을 만든 사진
    let servedAt = -Infinity;             // 마지막 서버 그림 시각

    function setup() {
      w = W;
      h = Math.round(W * video.videoHeight / video.videoWidth);
      grab.width = canvas.width = w;
      grab.height = canvas.height = h;
      const n = w * h;
      gray = new Float32Array(n); tmp = new Float32Array(n);
      g1 = new Float32Array(n); g2 = new Float32Array(n); prev = null;
      img = ctx.createImageData(w, h);
    }

    function frame() {
      if (stopped) return;
      raf = requestAnimationFrame(frame);
      if (frozen || performance.now() - servedAt < STALE_MS) return;        // 서버 그림을 보여 주는 중
      if (video.readyState < 2 || !video.videoWidth) return;
      if (!w || canvas.width !== w || h !== Math.round(W * video.videoHeight / video.videoWidth)) setup();
      gctx.drawImage(video, 0, 0, w, h);
      const px = gctx.getImageData(0, 0, w, h).data;
      // 회색조 + 밝기 늘이기 (어두운 방·역광에서도 선이 나오게: 하위 2%~상위 98%를 0~1로)
      let lo = 1, hi = 0;
      for (let i = 0, j = 0; i < gray.length; i++, j += 4) {
        const v = (0.299 * px[j] + 0.587 * px[j + 1] + 0.114 * px[j + 2]) / 255;
        gray[i] = v;
        if ((i & 7) === 0) { if (v < lo) lo = v; if (v > hi) hi = v; }
      }
      const span = Math.max(0.15, hi - lo);
      for (let i = 0; i < gray.length; i++) gray[i] = (gray[i] - lo) / span;
      blur(gray, w, h, k1, tmp, g1);
      blur(gray, w, h, k2, tmp, g2);
      if (!prev) prev = new Float32Array(gray.length).fill(1);
      const d = img.data;
      for (let i = 0, j = 0; i < gray.length; i++, j += 4) {
        const e = (1 + P) * g1[i] - P * g2[i];
        let v = e >= EPS ? 1 : 1 + Math.tanh(PHI * (e - EPS));      // 1 = 종이, 0 = 먹
        v = SMOOTH * prev[i] + (1 - SMOOTH) * v;
        prev[i] = v;
        const ink = v < 0.5 ? 1 : v < 0.75 ? (0.75 - v) * 4 : 0;   // 붓 먹처럼 진하게 끊어지는 선
        d[j] = PAPER[0] + (INK[0] - PAPER[0]) * ink;
        d[j + 1] = PAPER[1] + (INK[1] - PAPER[1]) * ink;
        d[j + 2] = PAPER[2] + (INK[2] - PAPER[2]) * ink;
        d[j + 3] = 255;
      }
      ctx.putImageData(img, 0, 0);
    }
    raf = requestAnimationFrame(frame);

    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    async function serve() {
      const c = document.createElement('canvas');
      while (!stopped) {
        let ok = false;
        try {
          if (!frozen && video.readyState >= 2 && video.videoWidth) {
            c.width = SEND_W;
            c.height = Math.round(SEND_W * video.videoHeight / video.videoWidth);
            c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
            const shot = await new Promise((r) => c.toBlob(r, 'image/jpeg', 0.9));
            const ink = shot && await HS.api.portraitLive(shot);
            if (ink) {
              const bmp = await createImageBitmap(ink);
              if (stopped) return;
              if (frozen) { bmp.close(); continue; }       // 멈춘 뒤 도착한 그림은 안 씀
              canvas.width = bmp.width; canvas.height = bmp.height;
              ctx.drawImage(bmp, 0, 0);
              bmp.close();
              servedAt = performance.now();
              shown = shot;
              ok = true;
            }
          }
        } catch (e) { /* 서버가 없으면 바탕 그림만 */ }
        await sleep(ok ? GAP_MS : RETRY_MS);
      }
    }
    serve();
    function freeze() {
      frozen = true;
      return performance.now() - servedAt < STALE_MS ? shown : null;
    }
    return { freeze, resume() { frozen = false; }, stop() { stopped = true; cancelAnimationFrame(raf); ctx.clearRect(0, 0, canvas.width, canvas.height); } };
  }

  return { start };
})();
