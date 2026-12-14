# 궁서체 획순 비교 · v11 → v12 → v13 (compare_page_v3)

단어(예: `웹쓰값렉`)를 넣으면 글자마다 **표준 획순(hangul-writer) · smooth_v11 · smooth_v12 · 채택 smooth_v13**의 획 순서·방향을 나란히 보여 주는 페이지입니다.

화면은 팀 비교 페이지(`../compare_page_v1`, PR #12)를 그대로 쓰고 비교 버전만 바꿨습니다. v11·v12 비교 페이지(`../compare_page_v2`)는 그대로 둡니다.

## 여는 법
- **`gungseo_compare_v13.html`** 한 파일을 더블클릭(데이터 포함, 인터넷 없이 열림, 약 1.8 MB).
- 문서 사이트: https://rokey-10-d-3.github.io/hanseokbot/glyph_data/outputs/compare_page_v3/gungseo_compare_v13.html (main 병합 후)
- 기본 표시는 표준·v11·v12·v13. 위쪽 버전 단추로 옛 채택 v2도 켤 수 있습니다.

## 이 페이지에서 바뀐 것 (v2 페이지 대비)
- 비교 버전에 **smooth_v13**(현재 채택) 추가
- 판정별 글자 모음: **v12 → v13에서 획이 바뀐 글자**(48자), 판정이 좋아진/나빠진 글자
- 배경 회색 모양 = v13을 붓 폭으로 그린 것(폰트 외곽선 아님)
- 판정(12/14 검사기, 통과/검토/오류): 표준 641/0/12, v2 441/16/215, v11 651/4/17, v12 654/4/14, v13 670/1/1

## 다시 만들기
```
cd glyph_data
python3 scripts/make_compare_page_v13.py
```
`data.json`(올리지 않음)과 `index.html`, `gungseo_compare_v13.html`을 새로 씁니다. 화면을 고치려면 `compare_page_v1/index.html`(팀 원본)을 고친 뒤 다시 만듭니다.
