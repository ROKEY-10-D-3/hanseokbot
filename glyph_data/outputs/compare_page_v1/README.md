# 궁서체 획순 비교 웹페이지 (compare_page_v1)

단어를 입력하면 글자마다 여러 버전의 획 데이터(획 순서·방향·판정)를 나란히 보여 주는 페이지입니다.
아이들에게 획순을 보여 주는 용도와, 팀이 버전끼리 비교하는 용도를 함께 생각해 만들었습니다.

> 후보를 많이 놓고 폰트 외곽선과 함께 보려면 팀 웹 뷰어(`scripts/make_viewer.py`, `outputs/viewer_v1`)를 쓰세요. 이 페이지는 **판정 이유 설명(버전마다 지금 검사기로 다시 채점), 한 획씩 따라 쓰기, 획순 원칙·출처**처럼 설명·교육용에 맞췄고, html 한 파일이라 받아서 바로 열 수 있습니다.

## 여는 법

- **`gungseo_compare.html`** 한 파일만 받아 더블클릭하면 됩니다(데이터가 파일 안에 들어 있어 인터넷·서버 없이 열림, 약 2.5 MB).
- `index.html`은 같은 폴더의 `data.json`을 불러오는 원본 틀입니다. `data.json`은 용량 때문에 올리지 않았으니 아래 명령으로 만듭니다.

## 기능

- **단어 보기**: 입력한 단어의 글자마다 버전별 획 그림(색·번호 = 쓰는 순서, 큰 점 = 붓을 대는 곳, 화살표 = 방향)과 판정(통과·검토·오류).
- **한 획씩 따라 쓰기**: 글자를 누르면 한 획씩 넘기며 방향 설명을 봄.
- **판정별 글자 모음**: 버전·판정별로 글자 모음, 12/11→12/12에 좋아진 글자, 버전마다 획 수가 다른 글자 등.
- **획순 원칙**: 획순 원칙과 근거, 판정 규칙 설명, 버전별로 숫자가 그렇게 나온 이유.

## 비교하는 버전 (판정은 모두 지금 검사기 `src/gungseo_strokes/checker.py`로 다시 채점)

| 버전 | 파일 | 통과/검토/오류 |
|---|---|---|
| 인쇄체 획순 (hangul-writer) | `data/references/hangul-writer-650.strokes.json` | 641/0/12 |
| Tegaki 첫 결과 | `data/chosun_gs/glyphData.json` | 4/11/635 |
| 팀원 레퍼런스 | `data/references/rokey-gungseo-autofix.strokes.json` | 390/78/182 |
| 팀 수동 수정 | `data/references/sujung.strokes.json` | 407/81/162 |
| 보정 레퍼런스 | `data/references/gungseo-sujung-fix2.strokes.json` | 272/33/345 |
| 이전 채택 (12/11) | `outputs/stroke_fix_v1/glyphData_best_hangul.json` | 411/39/203 |
| 현재 채택 (12/12) | `outputs/stroke_order_v2/glyphData_best_hangul.json` | 449/40/183 |

- 회색 배경 모양은 현재 채택 데이터를 붓 폭으로 그린 것입니다(폰트 외곽선 아님, 폰트는 저장소에 없음).
- 인쇄체 12자 오류(모두 R3, ㅂ+세로 모음)는 검사기 오탐으로 보입니다(추정, `plot_glyphs.py`로 확인 필요).
- 자동 판정만으로 획순이 맞다고 보지 않습니다. 의심되는 글자는 그림으로 확인하세요.

## 다시 만들기

```
cd glyph_data
PYTHONUTF8=1 python scripts/make_compare_page.py
```

`outputs/compare_page_v1/data.json`과 `gungseo_compare.html`을 새로 씁니다. 데이터 파일이 바뀌면(예: 자모 통일 결과) `scripts/make_compare_page.py`의 `VERSIONS`에 한 줄을 추가하면 비교 열이 늘어납니다.

## 출처

페이지 맨 아래 "출처"에 정리했습니다. 획 데이터(팀 저장소), Tegaki, mirodn/hangul-writer(MIT), 국어 1-1(2015 개정) 지도안, 찬찬한글(한국교육과정평가원), 국립국어원 새국어소식, 해랑한국어 영상 등.
