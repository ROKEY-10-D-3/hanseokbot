// Shared by phone and kiosk. Crop locally, send only the selected rectangle.
window.selectArtRegion = async function (file) {
  const bitmap = await createImageBitmap(file, {imageOrientation: 'from-image'});
  const dialog = document.createElement('dialog');
  dialog.id = 'artRegion';
  dialog.style.cssText = 'border:0;border-radius:14px;padding:14px;background:#fff;color:#193e3b;text-align:center;max-width:92vw';
  dialog.innerHTML = '<strong>그릴 부분을 드래그하세요 · Drag to select</strong><canvas style="display:block;touch-action:none;cursor:crosshair;margin:12px auto;background:white"></canvas><form method="dialog" style="display:flex;gap:6px"><button value="cancel">취소</button><button value="all">전체 사용</button><button value="crop" disabled>선택 영역 사용</button></form>';
  const canvas = dialog.querySelector('canvas');
  const submit = dialog.querySelector('[value=crop]');
  dialog.querySelectorAll('button').forEach(b => {
    b.style.cssText = 'flex:1;padding:12px 6px;border-radius:8px;border:1px solid #19766c;color:#165c56;background:#effaf7;font-size:16px';
  });
  const scale = Math.min((innerWidth * .88 - 24)/bitmap.width, innerHeight*.60/bitmap.height);
  canvas.width = Math.max(1, Math.round(bitmap.width*scale));
  canvas.height = Math.max(1, Math.round(bitmap.height*scale));
  const ctx = canvas.getContext('2d');
  let start, box;
  function point(e) {
    const r = canvas.getBoundingClientRect();
    return [Math.max(0, Math.min(canvas.width, e.clientX-r.left)), Math.max(0, Math.min(canvas.height, e.clientY-r.top))];
  }
  function paint(e) {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    if (!start) return;
    const [x,y] = point(e);
    box = [Math.min(x,start[0]), Math.min(y,start[1]), Math.abs(x-start[0]), Math.abs(y-start[1])];
    submit.disabled = Math.min(box[2], box[3]) < 12;
    ctx.fillStyle = '#10262599';
    ctx.beginPath();
    ctx.rect(0,0,canvas.width,canvas.height);
    ctx.rect(...box);
    ctx.fill('evenodd');
    ctx.strokeStyle = '#06ffcf';
    ctx.lineWidth = 2;
    ctx.strokeRect(...box);
  }
  canvas.onpointerdown = e => { canvas.setPointerCapture(e.pointerId); start = point(e); paint(e); };
  canvas.onpointermove = e => { if (start) paint(e); };
  canvas.onpointerup = e => { if (start) paint(e); start = null; };
  canvas.onpointercancel = () => { start = null; submit.disabled = true; paint(); };
  document.body.appendChild(dialog);
  try {
    paint();
    dialog.showModal();
    await new Promise(resolve => { dialog.onclose = resolve; });
    if (dialog.returnValue === 'all') return file;
    if (dialog.returnValue !== 'crop' || submit.disabled) return null;
    const [x,y,w,h] = box.map((v,i) => v*(i%2 ? bitmap.height/canvas.height : bitmap.width/canvas.width));
    const k = Math.min(1, 2400/Math.max(w,h));
    canvas.width = Math.max(1,Math.round(w*k));
    canvas.height = Math.max(1,Math.round(h*k));
    ctx.drawImage(bitmap,x,y,w,h,0,0,canvas.width,canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve,'image/png'));
    if (!blob) throw new Error('영역 변환 실패');
    return new File([blob], file.name || '카메라.png', {type: 'image/png'});
  } finally {
    bitmap.close();
    dialog.remove();
  }
};
