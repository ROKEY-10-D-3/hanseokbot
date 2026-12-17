"""
portrait_api.py — 붓 초상화 메뉴의 서버 쪽 (사진 받기 → 획 변환 → 화면에 돌려주기)

사진은 두 가지 길로 들어온다. 둘 다 같은 '초상화 세션'(이름 + 토큰)에 붙는다.
  ① 키오스크 웹캠 (기본):  화면이 getUserMedia로 찍어 JPEG를  POST /api/portrait/sessions/{token}/photo  (localhost 서버)
  ② 휴대폰 QR (보조):       QR → http://<이 PC의 LAN IP>:8001/p/{token}  → 휴대폰 페이지에서 사진 골라 POST /p/{token}
     이 업로드용 서버(upload_app)는 LAN에 열리지만 경로가 두 개뿐이고, 화면이 만든 토큰(추측 불가, 10분 유효)이 있어야 한다.
     DB·관리자 API는 여전히 127.0.0.1(본 서버)에만 있다.

화면(localhost)이 쓰는 API
  GET    /api/portrait/status                         변환 준비 여부 {ok, reason, upload_url_base}
  GET    /api/portrait/layout?name=홍길동              이름 칸·초상화 칸 배치 (사진 전 미리보기)
  POST   /api/portrait/sessions        {name}         세션 만들기 → {token, url, qr_svg, expires_s}
  GET    /api/portrait/sessions/{token}               상태 {state: waiting|processing|ready|error, job?, error?, source?}
  POST   /api/portrait/sessions/{token}/photo         (본문 = 사진 바이트) 웹캠 사진 → 바로 변환해 상태 반환 (?shown=1: 미리보기에 떠 있던 장면)
  POST   /api/portrait/live                           (본문 = 카메라 한 장) 미리보기용 먹 그림 JPEG, 없으면 204 (저장 안 함)
  POST   /api/portrait/sessions/{token}/draw          '이대로 그리기' → 이때만 작업 파일(hmi/portraits/…json) 저장
  DELETE /api/portrait/sessions/{token}               세션 닫기 (다시 찍기·처음으로)

원본 사진은 저장하지 않는다. '이대로 그리기'를 누른 변환 결과(획 좌표·이름)만 hmi/portraits/<시각>_<토큰>.json에 남긴다
(로봇을 손으로 다시 돌릴 때: python3 ros2_ws/tools/draw_portrait.py hmi/portraits/<파일>.json --plan).
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import threading
import time
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

import portrait

HERE = Path(__file__).resolve().parent
JOB_DIR = Path(os.environ.get("HANSEOKBOT_PORTRAIT_DIR") or HERE / "portraits")
SESSION_TTL_S = 10 * 60          # QR·세션 유효 시간
MAX_PHOTO_BYTES = 15 * 1024 * 1024
MAX_SESSIONS = 20
UPLOAD_PORT = int(os.environ.get("HANSEOKBOT_UPLOAD_PORT") or 8001)

router = APIRouter()
_sessions: dict[str, dict] = {}
_slock = threading.Lock()


class SessionIn(BaseModel):
    name: str


_SKIP_IFACE = ("lo", "docker", "br-", "veth", "virbr", "tun", "tap", "wg", "zt", "tailscale", "cni", "flannel", "vmnet", "vbox")


def _iface_addrs() -> list[tuple[str, str]]:
    """[(인터페이스, IPv4)] — `ip -4 -o addr` (리눅스). 못 읽으면 빈 목록."""
    import subprocess
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    res = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[2] == "inet":
            res.append((parts[1], parts[3].split("/")[0]))
    return res


def pick_lan(addrs: list[tuple[str, str]]) -> str | None:
    """휴대폰이 닿을 만한 주소 고르기 (12/15: 도커·VPN 주소 172.x가 QR에 들어가던 것).
    도커·가상·VPN 인터페이스는 빼고, 와이파이(wl*) → 유선(en*/eth*) → 그 밖, 같은 순위면 192.168 → 10 → 172 순."""
    def rank(item):
        name, ip = item
        kind = 0 if name.startswith("wl") else 1 if name.startswith(("en", "eth")) else 2
        net = 0 if ip.startswith("192.168.") else 1 if ip.startswith("10.") else 2
        return kind, net
    ok = [(n, ip) for n, ip in addrs if not n.startswith(_SKIP_IFACE) and not ip.startswith(("127.", "169.254."))]
    return min(ok, key=rank)[1] if ok else None


def lan_host() -> str:
    """휴대폰이 접속할 이 PC의 주소. HANSEOKBOT_LAN_HOST가 있으면 그것, 없으면 와이파이·유선 인터페이스 주소(pick_lan),
    그것도 없으면 기본 경로의 IP(패킷은 안 보냄)."""
    env = os.environ.get("HANSEOKBOT_LAN_HOST")
    if env:
        return env
    ip = pick_lan(_iface_addrs())
    if ip:
        return ip
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))          # UDP connect: 라우팅만 정하고 아무것도 보내지 않음
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def upload_url(token: str) -> str:
    return f"http://{lan_host()}:{UPLOAD_PORT}/p/{token}"


def qr_svg(text: str) -> str | None:
    """QR 코드 SVG 문자열. qrcode 패키지가 없으면 None (화면이 vendor/qrcode.js로 직접 그림, 12/15)."""
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return None
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return img.to_string(encoding="unicode")


def _prune():
    now = time.time()
    for t in [t for t, s in _sessions.items() if now - s["created"] > SESSION_TTL_S]:
        _sessions.pop(t, None)
    while len(_sessions) > MAX_SESSIONS:
        _sessions.pop(min(_sessions, key=lambda t: _sessions[t]["created"]))


def _get(token: str) -> dict:
    with _slock:
        _prune()
        s = _sessions.get(token)
    if s is None:
        raise HTTPException(404, "세션이 없거나 시간이 지났습니다")
    return s


def _public(s: dict) -> dict:
    out = {"state": s["state"], "name": s["name"], "source": s.get("source"),
           "expires_s": max(0, int(SESSION_TTL_S - (time.time() - s["created"])))}
    if s["state"] == "ready":
        out["job"] = s["job"]
    if s["state"] == "error":
        out["error"] = s["error"]
    return out


def _process(s: dict, data: bytes, source: str, **opts) -> dict:
    """사진 → 획 변환 (요청 스레드에서, 약 1초). 실패는 세션 상태 error로 남긴다(화면이 안내)."""
    if not data:
        raise HTTPException(400, "사진이 비어 있습니다")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "사진이 너무 큽니다 (15 MB 이하)")
    s.update(state="processing", source=source, error=None, job=None)
    try:
        job = portrait.convert(data, s["name"], **opts)
    except portrait.PortraitError as e:
        s.update(state="error", error=str(e))
        return _public(s)
    except Exception as e:                      # 모델 없음 등: 관리자가 봐야 할 오류
        s.update(state="error", error=f"변환 실패: {type(e).__name__}: {e}")
        return _public(s)
    finally:
        del data                                # 원본 사진은 남기지 않음
    job["token"] = s["token"]
    # 작업 파일은 여기서 쓰지 않는다: '이대로 그리기'를 누른 사진만 남긴다 (POST …/draw).
    # 다시 찍기·중간에 그만둔 사진의 얼굴 선화가 파일로 쌓이지 않게 (12/15 QA B12)
    s.update(state="ready", job=job)
    return _public(s)


def save_job(s: dict) -> str | None:
    """그리기 시작한 작업을 hmi/portraits/<시각>_<토큰>.json으로 남긴다 (로봇을 손으로 다시 돌릴 때 draw_portrait.py가 읽음)."""
    job = s.get("job")
    if not job:
        return None
    if job.get("file"):                          # 같은 사진을 두 번 그리면 파일은 하나
        return job["file"]
    try:
        JOB_DIR.mkdir(parents=True, exist_ok=True)
        path = JOB_DIR / f"{time.strftime('%Y%m%d_%H%M%S')}_{s['token']}.json"
        path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        job["file"] = str(path)
        return job["file"]
    except OSError as e:                        # 기록을 못 남겨도 그리기는 가능
        print(f"⚠ 초상화 작업 파일 저장 실패: {e}")
        return None


# ───────── 화면(localhost)용 ─────────
@router.get("/api/portrait/status")
def portrait_status():
    ok, reason = portrait.available()
    return {"ok": ok, "reason": reason, "upload": f"http://{lan_host()}:{UPLOAD_PORT}/p/…"}


@router.get("/api/portrait/layout")
def portrait_layout(name: str = ""):
    """이름만 정했을 때 화면 미리보기용 배치 (초상화 칸·이름 칸). 변환 때와 같은 portrait.layout()."""
    try:
        return portrait.layout(" ".join(name.split()))
    except portrait.PortraitError as e:
        raise HTTPException(400, str(e))


@router.post("/api/portrait/live")
async def live_preview(request: Request):
    """카메라 미리보기: 찍었을 때와 같은 방식의 먹 그림. 얼굴이 없거나 바쁘면 204 (화면은 브라우저 XDoG로). 사진은 남기지 않는다."""
    data = await request.body()
    if not data or len(data) > 2_000_000:
        raise HTTPException(400, "미리보기 사진 크기가 맞지 않습니다")
    from starlette.concurrency import run_in_threadpool
    out = await run_in_threadpool(portrait.live, data)
    return Response(out, media_type="image/jpeg", headers={"Cache-Control": "no-store"}) if out else Response(status_code=204)


@router.post("/api/portrait/sessions")
def create_session(b: SessionIn):
    name = " ".join((b.name or "").split())
    if name and not portrait.HANGUL_NAME_RE.fullmatch(name):           # 빈 이름 = 글씨 없이 그림만 (종이 가운데)
        raise HTTPException(400, "이름은 완성된 한글과 띄어쓰기만 쓸 수 있습니다")
    try:
        portrait.name_cells(name)
    except portrait.PortraitError as e:
        raise HTTPException(400, str(e))
    token = secrets.token_urlsafe(9)
    s = {"token": token, "name": name, "created": time.time(), "state": "waiting", "job": None, "error": None}
    with _slock:
        _prune()
        _sessions[token] = s
    url = upload_url(token)
    return {"token": token, "name": name, "layout": portrait.layout(name), "url": url, "qr_svg": qr_svg(url),
            "expires_s": SESSION_TTL_S}


@router.get("/api/portrait/sessions/{token}")
def get_session(token: str):
    return _public(_get(token))


@router.post("/api/portrait/sessions/{token}/photo")
async def kiosk_photo(token: str, request: Request, shown: bool = False):
    """웹캠 사진. shown=1 = 미리보기에 떠 있던 그 장면 (보인 선 그대로). 화면이 거울상이라 그림도 거울상으로 (12/16)."""
    s = _get(token)
    data = await request.body()
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(lambda: _process(s, data, "webcam", shown=shown, mirror=True))


@router.post("/api/portrait/sessions/{token}/draw")
def start_draw(token: str):
    """화면에서 '이대로 그리기'를 눌렀을 때: 그 사진의 작업 파일만 남긴다."""
    s = _get(token)
    if s["state"] != "ready" or not s.get("job"):
        raise HTTPException(409, "그릴 그림이 아직 없습니다")
    return {"ok": True, "file": save_job(s)}


@router.delete("/api/portrait/sessions/{token}")
def close_session(token: str):
    with _slock:
        _sessions.pop(token, None)
    return {"ok": True}


# ───────── 휴대폰(LAN)용: 경로 두 개만 ─────────
upload_app = FastAPI(title="한석봇 사진 올리기", docs_url=None, redoc_url=None, openapi_url=None)

MOBILE_PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>한석봇 · 붓 초상화 사진 올리기</title>
<style>
 body{font-family:system-ui,-apple-system,"Noto Sans KR",sans-serif;background:#f6f1e7;color:#2b2622;margin:0;padding:24px;text-align:center}
 h1{font-size:22px;margin:8px 0 4px} .en{color:#7a6f66;font-size:14px}
 .btn{display:block;box-sizing:border-box;width:100%;max-width:360px;margin:18px auto 0;padding:16px;border:0;border-radius:14px;
      background:#1f7a74;color:#fff;font-size:18px;font-weight:700}
 .btn.sub{background:#fff;color:#1f7a74;border:2px solid #1f7a74}
 #msg{margin-top:20px;font-size:16px;min-height:48px} .err{color:#b8312f}
 img{max-width:240px;max-height:240px;border-radius:12px;margin-top:16px;display:none}
 .note{margin-top:28px;font-size:12px;color:#7a6f66}
</style></head><body>
<h1>붓 초상화 사진 올리기</h1>
<div class="en">Upload one photo for your brush portrait</div>
<div style="margin-top:14px">글 · Text: <b id="nm">__NAME__</b></div>
<img id="pv" alt="">
<label class="btn" for="cam">📷 사진 찍기 · Take a photo</label>
<input id="cam" type="file" accept="image/*" capture="user" hidden>
<label class="btn sub" for="pick">🖼 앨범에서 고르기 · Choose from album</label>
<input id="pick" type="file" accept="image/*" hidden>
<div id="msg">얼굴이 정면으로 크게 나온 사진 한 장을 골라 주세요<br><span class="en">A clear, front-facing photo works best</span></div>
<div class="note">사진은 저장하지 않아요. 그리기를 누르면 그림 선과 이름만 PC에 남아요 · The photo is not stored; only the drawn lines and name are kept</div>
<script>
const msg = document.getElementById('msg');
const say = (t, err) => { msg.innerHTML = t; msg.className = err ? 'err' : ''; };
async function shrink(file) {             // 긴 변 1280 px JPEG로 (회전 정보 반영, 업로드 빠르게)
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: 'from-image' });
    const s = Math.min(1, 1280 / Math.max(bmp.width, bmp.height));
    const c = document.createElement('canvas');
    c.width = Math.round(bmp.width * s); c.height = Math.round(bmp.height * s);
    c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
    return await new Promise((r) => c.toBlob(r, 'image/jpeg', 0.9));
  } catch (_) { return file; }             // 브라우저가 못 줄이면 원본 그대로
}
async function send(file) {
  if (!file) return;
  say('보내는 중… · Uploading…');
  const blob = await shrink(file);
  const pv = document.getElementById('pv'); pv.src = URL.createObjectURL(blob); pv.style.display = 'inline-block';
  try {
    const r = await fetch(location.pathname, { method: 'POST', body: blob, headers: { 'Content-Type': 'application/octet-stream' } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return say((d.detail || '보내지 못했어요') + ' · Upload failed', true);
    if (d.state === 'ready') say('✅ 보냈어요! 키오스크 화면을 봐 주세요<br><span class="en">Done! Please look at the kiosk screen</span>');
    else say((d.error || '변환하지 못했어요') + '<br>다른 사진으로 다시 해 주세요', true);
  } catch (e) { say('연결이 끊겼어요. 키오스크와 같은 와이파이인지 확인해 주세요 · Network error', true); }
}
document.getElementById('cam').onchange = (e) => send(e.target.files[0]);
document.getElementById('pick').onchange = (e) => send(e.target.files[0]);
</script></body></html>"""


@upload_app.get("/p/{token}", response_class=HTMLResponse)
def mobile_page(token: str):
    try:
        s = _get(token)
    except HTTPException:
        return HTMLResponse("<meta name=viewport content='width=device-width'><p style='padding:24px;font-size:18px'>"
                            "QR 코드 시간이 지났어요. 키오스크에서 다시 시작해 주세요.<br>This QR code has expired.</p>", 404)
    from html import escape
    return MOBILE_PAGE.replace("__NAME__", escape(s["name"]))


@upload_app.post("/p/{token}")
async def mobile_photo(token: str, request: Request):
    s = _get(token)
    if s["state"] == "processing":
        raise HTTPException(409, "변환 중입니다. 잠시 후 다시 보내 주세요")
    data = await request.body()
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(_process, s, data, "phone")
