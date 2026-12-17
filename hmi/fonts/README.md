# fonts — 조선궁서체 넣는 곳

`ChosunGs.TTF`(조선궁서체, 조선일보사)를 이 폴더에 **직접** 넣으세요.

```
hmi/fonts/ChosunGs.TTF
```

- 저장소의 `glyph_data/data/chosun_gs/chosun.ttf`와 같은 조선궁서체입니다. 그 파일을 복사해 쓰고, 같은 파일을 두 번 올리지 않도록 이 폴더의 폰트는 커밋하지 않습니다(`hmi/.gitignore`). 조건: `glyph_data/data/chosun_gs/LICENSE.md`
- 파일 이름이 다르면 `static/css/base.css` 맨 위 `@font-face`의 경로를 고치세요.
- 폰트가 없어도 화면은 동작합니다. 그때는 대체 명조 글꼴로 보이고, 서버 시작 시 경고가 한 줄 나옵니다.
