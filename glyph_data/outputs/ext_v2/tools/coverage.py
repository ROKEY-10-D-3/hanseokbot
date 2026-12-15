"""글자 범위(coverage) 측정 (2026-12-15): 로봇이 쓸 수 있는 글자로 실제 이름·단어를 얼마나 쓸 수 있나.

자료 (저장소에 넣지 않음 — 처음 실행 때 내려받아 --cache 폴더에 둠):
  - 일상 단어: hermitdave/FrequencyWords content/2018/ko/ko_50k.txt (OpenSubtitles2018 영화·드라마 자막에서 센 한국어 단어
    5만 개와 나온 횟수, 내용 CC BY-SA 4.0). 단어를 음절로 쪼개 횟수만큼 더해 음절 빈도도 만든다.
  - 사람 이름: 위키데이터(CC0)에서 국적 대한민국·1960년 이후 출생 인물의 한국어 이름표(2~4자 한글만).
지표: 글자 = 전체 글자 중 쓸 수 있는 글자 비율, 통째로 = 이름·단어 전체를 막힘 없이 쓸 수 있는 비율(일상 단어는 나온 횟수로 가중).
usage: python3 outputs/ext_v2/tools/coverage.py --cache DIR 이름=glyphData_hangul.json [이름=...]
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

UA = {'User-Agent': 'glyph-coverage-check/0.1'}
SUB = 'https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/ko/ko_50k.txt'
WD = ('SELECT ?l WHERE { ?p wdt:P27 wd:Q884; wdt:P31 wd:Q5; wdt:P569 ?b. FILTER(YEAR(?b)>=1960) '
      '?p rdfs:label ?l. FILTER(LANG(?l)="ko") } LIMIT 60000')


def fetch(url, path, headers=None):
    if not path.exists():
        req = urllib.request.Request(url, headers={**UA, **(headers or {})})
        path.write_bytes(urllib.request.urlopen(req, timeout=180).read())
    return path.read_text(encoding='utf-8')


def main():
    cache = Path(sys.argv[sys.argv.index('--cache') + 1]); cache.mkdir(parents=True, exist_ok=True)
    sets = [a.split('=', 1) for a in sys.argv[1:] if '=' in a]
    words = []
    for line in fetch(SUB, cache / 'ko_50k.txt').splitlines():
        w, n = line.rsplit(' ', 1)
        if re.fullmatch('[가-힣]+', w):
            words.append((w, int(n)))
    names = [n.strip() for n in fetch('https://query.wikidata.org/sparql?' + urllib.parse.urlencode({'query': WD}),
                                      cache / 'people.csv', {'Accept': 'text/csv'}).splitlines()[1:]]
    names = [n for n in names if re.fullmatch('[가-힣]{2,4}', n)]
    data = {'사람 이름': (names, [1] * len(names)), '일상 단어': ([w for w, _ in words], [n for _, n in words])}
    print(f'자료: 사람 이름 {len(names)}개, 일상 단어 {len(words)}개')
    res = {}
    for label, path in sets:
        have = set(json.loads(Path(path).read_text()))
        for k, (items, wt) in data.items():
            syl = sum(w * len(s) for s, w in zip(items, wt)); ok = sum(w * sum(c in have for c in s) for s, w in zip(items, wt))
            full = sum(w for s, w in zip(items, wt) if all(c in have for c in s)) / sum(wt)
            res.setdefault(k, {})[label] = (round(100 * ok / syl, 1), round(100 * full, 1))
            print(f'{k} {label}({len(have)}자): 글자 {100 * ok / syl:.1f}%  통째로 {100 * full:.1f}%')
    print(json.dumps(res, ensure_ascii=False))


if __name__ == '__main__':
    main()
