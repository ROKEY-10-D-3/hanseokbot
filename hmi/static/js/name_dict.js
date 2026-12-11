/*
 * name_dict.js — 영어 이름 예외 사전 (철자와 발음이 달라 규칙으로는 틀리기 쉬운 이름)
 *
 * hangul.js의 englishToHangul()이 규칙보다 이 사전을 먼저 확인한다.
 * 추가 방법: 소문자 영어 이름을 키로, 외래어 표기법에 맞는 한글을 값으로 한 줄 추가한다.
 *   예)  'stephen': '스티븐',
 * 성·이름은 띄어쓰기 단위로 따로 찾으므로 한 단어씩 넣는다.
 * (이 사전은 화면 코드에 있다. 로봇이 못 쓰는 '예외 글자'(DB)와는 다른 것이다.)
 */
window.HS = window.HS || {};

HS.NAME_DICT = {
  // ── 요청서 예시 ──
  stephen: '스티븐', sean: '숀', michael: '마이클',
  // ── 남자 이름 ──
  john: '존', james: '제임스', david: '데이비드', daniel: '대니얼', joseph: '조지프', thomas: '토머스',
  christopher: '크리스토퍼', chris: '크리스', matthew: '매슈', andrew: '앤드루', joshua: '조슈아',
  ryan: '라이언', brian: '브라이언', kevin: '케빈', george: '조지', peter: '피터', paul: '폴',
  mark: '마크', steven: '스티븐', steve: '스티브', anthony: '앤서니', william: '윌리엄', richard: '리처드',
  charles: '찰스', robert: '로버트', edward: '에드워드', henry: '헨리', jacob: '제이컵', ethan: '이선',
  noah: '노아', liam: '리엄', lucas: '루카스', oliver: '올리버', alexander: '알렉산더', alex: '알렉스',
  benjamin: '벤저민', samuel: '새뮤얼', nathan: '네이선', adam: '애덤', eric: '에릭', jason: '제이슨',
  justin: '저스틴', tyler: '타일러', aaron: '에런', jonathan: '조너선', patrick: '패트릭', sam: '샘',
  tom: '톰', jack: '잭', leo: '레오', max: '맥스', luke: '루크', owen: '오언', isaac: '아이작',
  hugh: '휴', bob: '밥', bobby: '바비', rob: '롭', robbie: '로비', swift: '스위프트', ian: '이언', joe: '조', louis: '루이스', jose: '호세', carlos: '카를로스', juan: '후안',
  // ── 여자 이름 ──
  mary: '메리', sarah: '세라', emma: '에마', olivia: '올리비아', sophia: '소피아', sophie: '소피',
  emily: '에밀리', grace: '그레이스', chloe: '클로이', zoe: '조이', zoey: '조이', lily: '릴리',
  jessica: '제시카', jennifer: '제니퍼', elizabeth: '엘리자베스', anna: '애나', hannah: '해나',
  amy: '에이미', lucy: '루시', julia: '줄리아', rachel: '레이철', rebecca: '리베카', laura: '로라',
  karen: '캐런', nancy: '낸시', susan: '수전', linda: '린다', helen: '헬렌', claire: '클레어',
  catherine: '캐서린', katherine: '캐서린', kate: '케이트', ava: '에이바', mia: '미아', isabella: '이사벨라',
  charlotte: '샬럿', amelia: '어밀리아', ella: '엘라', natalie: '내털리', victoria: '빅토리아',
  alice: '앨리스', ellie: '엘리', megan: '메건', nicole: '니콜', michelle: '미셸', stephanie: '스테파니',
  maria: '마리아', sophy: '소피', ruby: '루비', jane: '제인', rose: '로즈', maya: '마야', leah: '리아',
  // ── 자주 쓰는 성 ──
  smith: '스미스', johnson: '존슨', williams: '윌리엄스', brown: '브라운', jones: '존스', miller: '밀러',
  davis: '데이비스', wilson: '윌슨', taylor: '테일러', anderson: '앤더슨', white: '화이트', martin: '마틴',
  garcia: '가르시아', lee: '리', clark: '클라크', lewis: '루이스', walker: '워커', young: '영', hall: '홀',
};
