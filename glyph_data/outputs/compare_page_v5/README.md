# 궁서체 획순 비교 · v13 → v14 → v15 (compare_page_v5)

단어(예: `뭐해괜찮아`)를 넣으면 글자마다 **표준 획순(hangul-writer) · smooth_v13 · smooth_v14 · 채택 smooth_v15**의 획 순서·방향을 나란히 보여 주는 페이지입니다. v15에서 새로 넣은 100자도 표준과 비교할 수 있습니다.

화면은 팀 비교 페이지(`../compare_page_v1`, PR #12)를 그대로 쓰고 비교 버전만 바꿨습니다. 이전 비교 페이지(`../compare_page_v2`~`v4`)는 그대로 둡니다.

## 여는 법
- **`gungseo_compare_v15.html`** 한 파일을 더블클릭(데이터 포함, 인터넷 없이 열림, 약 2.7 MB).
- 문서 사이트: https://rokey-10-d-3.github.io/hanseokbot/glyph_data/outputs/compare_page_v5/gungseo_compare_v15.html (main 병합 후)
- 기본 표시는 표준·v13·v14·v15. 위쪽 버전 단추로 v2·v11·v12도 켤 수 있습니다.

## 이 페이지에서 바뀐 것 (v4 페이지 대비)
- 비교 버전에 **smooth_v15**(현재 채택, v14 + 자주 쓰는 글자 100자 = 772자, 일상 단어 빈도 상위) 추가
- 표준 획순을 772자로 늘림(`../ext_v2/hw_772.strokes.json`: 저장소 650자 표준과 같은 hangul-writer 규칙, 기존 653자는 똑같음)
- 판정별 글자 모음: **v15에서 새로 넣은 글자(100자)**, v14 → v15에서 판정이 좋아진/나빠진 글자
- 판정(12/15 검사기, 통과/검토/오류): 표준 758/0/14(인쇄체 ㅂ 기둥 R3), v13 670/1/1, v14 671/0/1, v15 771/0/1

## 다시 만들기
```
cd glyph_data
python3 scripts/make_compare_page_v15.py
```
