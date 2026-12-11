"""Verify provenance, export fidelity and report completeness without rerunning geometry."""
import argparse
import csv
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()


class Links(HTMLParser):
    def __init__(self): super().__init__(); self.links=[]
    def handle_starttag(self,tag,attrs):
        self.links.extend(v for k,v in attrs if k in ['href','src'])


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    args=parser.parse_args(); out=args.output
    summary=json.loads((out/'summary.json').read_text())
    manifest=json.loads((ROOT/'data/chosun_gs/manifest.json').read_text())
    assert sha(ROOT/manifest['source_archive'])==manifest['source_sha256']
    for name,expected in summary['input_sha256'].items():
        assert sha(ROOT/'data/chosun_gs'/name)==expected
    for name,expected in summary['code_sha256'].items():
        assert sha(ROOT/'src/hangeul_audit'/name)==expected
    rows=read_csv(out/'diagnostics.csv'); status=read_csv(out/'status.csv')
    assert len(rows)==summary['success_count']
    assert len(status)==summary['requested_count']
    assert sum(r['status']=='failed' for r in status)==summary['failed_count']
    assert len({r['char'] for r in rows})==len(rows)
    for r in rows:
        assert 0<=float(r['iou'])<=1
        t=float(r['target_area_fu2']); e=float(r['excess_area_fu2']); m=float(r['missing_area_fu2'])
        assert abs((t-m)/(t+e)-float(r['iou']))<1e-12
        assert abs(e/t-float(r['excess_ratio']))<1e-12
        assert abs(m/t-float(r['missing_ratio']))<1e-12
        image=out/'previews'/f'{r["codepoint"]}.png'
        with Image.open(image) as im:
            assert im.size==(1120,364); im.verify()
        assert (out/'outlines'/f'{r["codepoint"]}.svg').is_file()
    html=Links();html.feed((out/'index.html').read_text())
    for link in html.links:
        assert (out/link).is_file(),link
    fine=read_csv(out/'resolution_check.csv'); reps=json.loads((out/'representatives.json').read_text())
    assert {r['char'] for r in fine}=={r['char'] for r in reps['glyphs']}
    for r in fine:
        for key in ['iou','excess_ratio','missing_ratio','boundary_mean_fu','target_area_fu2']:
            assert abs(float(r['fine_'+key])-float(r['coarse_'+key])-float(r['delta_'+key]))<1e-12
    source=json.loads((ROOT/'data/chosun_gs/glyphData.json').read_text())
    points=read_csv(out/'source_points.csv'); n=0
    chars={r['char'] for r in status}; scale=summary['settings']['mm_per_em']/summary['settings']['units_per_em']
    for c in sorted(chars):
        for i,s in enumerate(source[c]['s']):
            for j,p in enumerate(s['p']):
                r=points[n]; n+=1
                assert (r['char'],int(r['source_path_index']),int(r['source_point_index']))==(c,i,j)
                for key,value in zip(['x_fu','y_fu','width_fu'],p): assert float(r[key])==value
                for key,value in zip(['x_mm','y_mm','width_mm'],p): assert abs(float(r[key])-value*scale)<1e-12
                assert float(r['radius_fu'])==p[2]/2
                assert float(r['source_r'])==s.get('r',0)
                assert float(r['source_d'])==s['d'] and float(r['source_a'])==s['a']
                assert float(r['source_t'])==source[c]['t']
                assert r['order_validated']=='False'
    assert n==len(points)
    result={'passed':True,'characters_verified':len(rows),'source_points_verified':n,
            'resolution_cases_verified':len(fine),'local_links_verified':len(html.links),
            'checks':['archive/input/code SHA-256','unique rows and statuses','area/IoU consistency',
                      'PNG integrity and SVG existence','local HTML links','resolution deltas',
                      'all exported source coordinates/widths/timing/priority and unit conversions']}
    (out/'verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__': main()
