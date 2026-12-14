# 궁서체 획순 비교 · v11 → v12 (compare_page_v2)

단어(예: `가나틀질`)를 넣으면 글자마다 **표준 획순(hangul-writer) · smooth_v11 · 채택 smooth_v12**의 획 순서·방향을 나란히 보여 주는 페이지입니다. 그림을 따로 만들지 않아도 아무 글자나 바로 확인할 수 있습니다.

화면은 팀 비교 페이지(`../compare_page_v1`, PR #12)를 그대로 쓰고 비교 버전만 바꿨습니다. 기능(한 획씩 보기, 쓰는 순서대로 그리기, 판정별 글자 모음, 획순 원칙)은 같습니다.

## 여는 법
- **`gungseo_compare_v12.html`** 한 파일을 더블클릭(데이터 포함, 인터넷 없이 열림, 약 1.4 MB).
- 문서 사이트: https://rokey-10-d-3.github.io/hanseokbot/glyph_data/outputs/compare_page_v2/gungseo_compare_v12.html (main 병합 후)
- 위쪽 버전 단추로 **이전 채택 v2**도 켤 수 있습니다(기본은 표준·v11·v12).

## 이 페이지에서 바뀐 것 (v1 대비)
- 비교 버전: 표준 · 이전 채택 v2 · smooth_v11 · 현재 채택 smooth_v12
- 판정별 글자 모음: **v11 → v12에서 획이 바뀐 글자**(61자), 판정이 좋아진/나빠진 글자
- 배경 회색 모양 = v12를 붓 폭으로 그린 것(폰트 외곽선 아님)
- 판정은 모든 버전을 지금 검사기(12/14)로 다시 채점: 표준 641/0/12, v2 441/16/215, v11 651/4/17, v12 654/4/14 (통과/검토/오류)

## 다시 만들기
```
cd glyph_data
python3 scripts/make_compare_page_v12.py
```
`data.json`(올리지 않음)과 `index.html`, `gungseo_compare_v12.html`을 새로 씁니다. 화면을 고치려면 `compare_page_v1/index.html`(팀 원본)을 고친 뒤 다시 만듭니다. 원본이 바뀌어 바꿀 곳을 못 찾으면 스크립트가 멈춥니다.
