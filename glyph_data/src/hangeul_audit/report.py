"""Local, self-contained report (no external assets or services)."""
import html
import json
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

PALETTE=['#008577','#a947ba','#dd7b00','#1669c5','#c23b63','#6b7a00','#7b4b29']


def mask_rgb(mask, ink=(40,40,40)):
    a=np.full((*mask.shape,3),255,dtype=np.uint8); a[mask]=ink
    return Image.fromarray(a)


def preview(char, paths, target, swept, grid, row, font_path):
    cell=280; header=46; footer=38
    canvas=Image.new('RGB',(cell*4,header+cell+footer),'white'); draw=ImageDraw.Draw(canvas)
    font=ImageFont.truetype(str(font_path),30)
    draw.text((10,4),char,font=font,fill='black',anchor='lt')
    draw.text((60,10),f'U+{ord(char):04X}    IoU {row["iou"]:.4f}    excess {row["excess_ratio"]:.1%}    missing {row["missing_ratio"]:.1%}',fill='black')
    base=mask_rgb(target); center=mask_rgb(target,(222,222,222)); sweep=mask_rgb(swept)
    error=np.full((*target.shape,3),255,dtype=np.uint8)
    error[target & swept]=(105,105,105)
    error[swept & ~target]=(222,65,65)
    error[target & ~swept]=(42,116,210)
    images=[base,center,sweep,Image.fromarray(error)]
    fit=min((cell-18)/grid.width,(cell-28)/grid.height)
    w=max(1,round(grid.width*fit)); h=max(1,round(grid.height*fit))
    ox=(cell-w)//2; oy=header+18+(cell-28-h)//2
    for k,(label,img) in enumerate(zip(['TTF target','Source paths / starts / arrows','Swept circular pen','Red: excess / Blue: missing'],images)):
        draw.text((k*cell+8,header),label,fill='black')
        canvas.paste(img.resize((w,h),Image.Resampling.NEAREST),(k*cell+ox,oy))
    draw=ImageDraw.Draw(canvas)
    sx=w/(grid.width*grid.step); sy=h/(grid.height*grid.step)
    def xy(p): return (cell+ox+(p[0]-grid.x0)*sx,oy+(p[1]-grid.y0)*sy)
    for i,p in enumerate(paths):
        color=PALETTE[i%len(PALETTE)]; pts=[xy(q) for q in p]
        if len(p)>1:
            draw.line(pts,fill=color,width=2)
            lengths=np.linalg.norm(np.diff(p[:,:2],axis=0),axis=1)
            j=int(np.searchsorted(np.cumsum(lengths),lengths.sum()/2))
            a=np.array(pts[j]); b=np.array(pts[j+1]); v=b-a; n=np.linalg.norm(v)
            if n>0:
                v/=n; tip=(a+b)/2+v*4; side=np.array([-v[1],v[0]])
                draw.polygon([tuple(tip),tuple(tip-v*9+side*4),tuple(tip-v*9-side*4)],fill=color)
        x,y=pts[0]; draw.ellipse((x-3,y-3,x+3,y+3),fill=color)
        draw.text((x+4,y-9),str(i+1),fill=color)
    draw.text((8,header+cell+5),'Raw array order only; not validated handwriting order. No outline clipping.',fill='black')
    return canvas


def contact_sheets(rows, out, font_path, prefix='contact'):
    font=ImageFont.truetype(str(font_path),24)
    for page in range(math.ceil(len(rows)/100)):
        subset=rows[page*100:(page+1)*100]; cols=10; tile_w=140; tile_h=150
        sheet=Image.new('RGB',(cols*tile_w,math.ceil(len(subset)/cols)*tile_h),'white')
        draw=ImageDraw.Draw(sheet)
        for j,r in enumerate(subset):
            im=Image.open(out/'previews'/f'{r["codepoint"]}.png')
            # Fourth panel includes both excess and missing, not a clipped result.
            tile=im.crop((840,46,1120,326)).resize((125,125))
            x=(j%cols)*tile_w; y=(j//cols)*tile_h
            sheet.paste(tile,(x,y+25)); draw.text((x+3,y+1),r['char'],font=font,fill='black',anchor='lt')
            draw.text((x+38,y+5),f'{r["iou"]:.3f}',fill='black')
        sheet.save(out/f'{prefix}_{page+1:02d}.png')


def write_html(rows, summary, out):
    records=[]
    for r in rows:
        c=html.escape(r['char']); code=r['codepoint']; tags=html.escape(r['tags'])
        records.append(f'<tr data-char="{c}" data-tags="{tags}" data-iou="{r["iou"]}"><td>{c}<br>{code}</td><td>{r["iou"]:.4f}</td><td>{r["excess_ratio"]:.2%}</td><td>{r["missing_ratio"]:.2%}</td><td>{r["paths"]}/{r["points"]}<br>{tags}</td><td><a href="previews/{code}.png"><img loading="lazy" width="840" src="previews/{code}.png" alt="{c} 원본·경로·원형 영역·오차"></a><a href="outlines/{code}.svg">TTF SVG</a></td></tr>')
    top=f'''<!doctype html><html lang="ko"><meta charset="utf-8"><title>조선궁서체 전체 진단</title>
<style>body{{font-family:sans-serif;margin:24px;color:#222}} table{{border-collapse:collapse;width:100%}}th,td{{padding:8px;border-bottom:1px solid #ddd;text-align:left}}th{{position:sticky;top:0;background:#eee}}img{{max-width:100%;height:auto}} input,button,select{{padding:8px;margin:4px}}.legend{{padding:12px;background:#f3f3f3}}td:first-child{{font-size:22px}}small{{color:#555}}</style>
<h1>조선궁서체: 보정 전 전체 진단</h1>
<p>{len(rows)}자 · 평균 IoU {summary['metrics']['iou']['mean']:.4f} · 중앙값 {summary['metrics']['iou']['median']:.4f} · 실패 {summary['failed_count']}자</p>
<p class="legend">각 그림: TTF / 입력 경로·시작점·방향 / 원형 펜 이동 영역 / 오차.<br>회색=일치, 빨강=외부 초과, 파랑=내부 미충족. 외곽선 clipping 없음. 배열 순서는 올바른 필기 획순으로 검증되지 않았습니다.</p>
<p>격자 간격 {summary['settings']['step_fu']} font units ({summary['settings']['step_mm_at_requested_scale']:.3f} mm at {summary['settings']['mm_per_em']} mm/em). 반지름=width/2, 중심·반지름 선형 보간. 실제 붓 시뮬레이션이나 Tegaki 정확 재현이 아닙니다.</p>
<p><a href="REPORT.md">보고서·정의</a> · <a href="diagnostics.csv">전체 CSV</a> · <a href="summary.json">설정·통계</a> · <a href="representatives.json">대표군</a> · <a href="resolution_check.csv">해상도 비교</a></p>
<input id="q" placeholder="글자 또는 태그 검색"><select id="sort"><option value="char">문자순</option><option value="low">IoU 낮은 순</option><option value="high">IoU 높은 순</option></select><span id="count"></span>
<table><thead><tr><th>문자</th><th>IoU</th><th>초과/목표</th><th>미충족/목표</th><th>경로/점·태그</th><th>미리보기 (클릭 확대)</th></tr></thead><tbody>'''
    bottom='''</tbody></table><script>
const body=document.querySelector('tbody'), rows=[...body.rows], q=document.querySelector('#q'), sort=document.querySelector('#sort');
function update(){let visible=0;for(const r of rows){r.hidden=!(r.dataset.char+' '+r.dataset.tags).includes(q.value.trim());if(!r.hidden)visible++}const sorted=[...rows].sort((a,b)=>sort.value==='char'?a.dataset.char.localeCompare(b.dataset.char,'ko'):(sort.value==='low'?1:-1)*(Number(a.dataset.iou)-Number(b.dataset.iou)));for(const r of sorted)body.append(r);document.querySelector('#count').textContent=visible+'자';}
q.addEventListener('input',update);sort.addEventListener('change',update);update();</script></html>'''
    (out/'index.html').write_text(top+'\n'.join(records)+bottom,encoding='utf-8')
