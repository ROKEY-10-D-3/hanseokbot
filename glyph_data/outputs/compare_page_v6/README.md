# 궁서체 획순·IoU 비교 · v15 → v16 (compare_page_v6)

단어를 넣으면 글자마다 **표준 획순 · 이전 채택 smooth_v15 · 채택 smooth_v16**의 획 순서·방향과 IoU를 나란히 보여 주는 페이지입니다. 버전 단추로 v13·v14도 켤 수 있습니다.

## 여는 법
**`gungseo_compare_v16.html`** 한 파일을 더블클릭합니다(데이터 포함, 약 5 MB). `index.html`은 `data.json`을 따로 불러오므로 웹 서버에서만 열립니다.

## v5 페이지와 다른 점
- 글자마다 IoU 표시, 버전 단추에 평균 IoU 표시
- 회색 배경이 폰트 원본 글자 모양입니다. 색으로 안 덮인 회색이 획이 못 채운 곳입니다.
- 「판정별 글자 모음」의 특별 모음: **v15 → v16에서 IoU가 많이 오른 순**, **v16 IoU가 낮은 순**

## 다시 만들기
```
cd glyph_data
python3 scripts/make_compare_page_v16.py
```
