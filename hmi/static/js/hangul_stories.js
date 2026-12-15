/*
 * hangul_stories.js — 한글 이야기(짧은 사실)와 '아무거나' 무작위 문구 (2026-12-15)
 *
 * 1) 한글 이야기: 작성 중·완성 화면의 속담 자리에 짧게. 추천 문구를 골랐으면 지금처럼 속담, 그 밖에는 이 중 하나를 무작위로.
 *    내용은 널리 알려진 사실만 (훈민정음 해례본·국립국어원·국립한글박물관 안내 등에서 확인 가능한 것). 바꾸면 사실 여부를 다시 확인할 것.
 * 2) 무작위 문구: '원하는 글자' 화면의 '아무거나' 버튼. 로봇이 쓸 수 있는 글자만(available_chars·예외 글자 검사 통과),
 *    띄어쓰기 포함 최대 칸 수(18칸) 이하인 것만 고른다 — 화면이 HS.hangul.validate / maxCells로 다시 걸러서 씀.
 *
 *   HS.stories.pick()                 → {ko, en}  (같은 이야기가 연달아 나오지 않게)
 *   HS.stories.randomPhrase(okFn, cur) → {text, meaning} 또는 null (okFn(text)가 true인 것 중 cur 아닌 것)
 */
window.HS = window.HS || {};

HS.stories = (function () {
  const STORIES = [
    { ko: '훈민정음은 1443년 세종대왕이 만들고, 1446년에 세상에 알렸어요.', en: 'King Sejong created Hunminjeongeum in 1443 and proclaimed it in 1446.' },
    { ko: '훈민정음은 ‘백성을 가르치는 바른 소리’라는 뜻이에요.', en: 'Hunminjeongeum means “the correct sounds for teaching the people.”' },
    { ko: '처음 만들 때 한글은 28자였어요. 지금은 24자를 써요.', en: 'Hangul began with 28 letters; today 24 are used.' },
    { ko: '자음은 소리 낼 때 입과 혀, 목구멍의 모양을 본떠 만들었어요.', en: 'Consonants are shaped after the mouth, tongue and throat as they make the sound.' },
    { ko: 'ㄱ은 혀뿌리가 목구멍을 막는 모양을 본떴어요.', en: 'ㄱ shows the root of the tongue blocking the throat.' },
    { ko: 'ㄴ은 혀끝이 윗잇몸에 닿는 모양을 본떴어요.', en: 'ㄴ shows the tip of the tongue touching the upper gum.' },
    { ko: 'ㅁ은 입의 모양, ㅅ은 이의 모양을 본떴어요.', en: 'ㅁ is shaped like the mouth, and ㅅ like a tooth.' },
    { ko: 'ㅇ은 목구멍의 모양을 본떴어요.', en: 'ㅇ is shaped like the throat.' },
    { ko: '모음은 하늘(·), 땅(ㅡ), 사람(ㅣ)을 본떠 만들었어요.', en: 'Vowels come from heaven (·), earth (ㅡ) and human (ㅣ).' },
    { ko: '획을 더하면 소리가 세져요. ㄱ → ㅋ, ㄴ → ㄷ → ㅌ', en: 'Adding a stroke makes a stronger sound: ㄱ → ㅋ, ㄴ → ㄷ → ㅌ.' },
    { ko: '받침은 첫소리 자음을 다시 써요.', en: 'Final consonants reuse the initial consonant letters.' },
    { ko: '한 글자는 첫소리·가운뎃소리·끝소리를 모아 네모 안에 써요.', en: 'Each syllable stacks initial, medial and final sounds into one square block.' },
    { ko: '현대 한글로 만들 수 있는 글자는 11,172자예요.', en: 'Modern Hangul can form 11,172 syllable blocks.' },
    { ko: '『훈민정음』 해례본은 1997년 유네스코 세계기록유산이 되었어요.', en: 'The Hunminjeongeum Haerye was listed in UNESCO Memory of the World in 1997.' },
    { ko: '해례본에는 슬기로운 사람은 아침이 끝나기 전에 깨친다고 적혀 있어요.', en: 'The Haerye says a wise person can learn it before a morning is over.' },
    { ko: '대한민국의 한글날은 10월 9일, 공휴일이에요.', en: 'Hangul Day in South Korea is October 9, a public holiday.' },
    { ko: '‘한글’이라는 이름은 국어학자 주시경 선생이 널리 쓰기 시작했어요.', en: 'The name “Hangeul” was popularized by the linguist Ju Si-gyeong.' },
    { ko: 'ㆍ(아래아), ㅿ(반치음)처럼 지금은 쓰지 않는 옛 글자도 있어요.', en: 'Some old letters like ㆍ (arae-a) and ㅿ (banchieum) are no longer used.' },
    { ko: 'ㄲ ㄸ ㅃ ㅆ ㅉ 된소리는 같은 자음을 두 번 겹쳐 써요.', en: 'Tense consonants ㄲ ㄸ ㅃ ㅆ ㅉ double the same letter.' },
    { ko: '세종대왕의 얼굴은 만 원짜리 지폐에 있어요.', en: 'King Sejong appears on the 10,000-won banknote.' },
    { ko: '광화문광장에는 세종대왕 동상이 있어요.', en: 'A statue of King Sejong stands in Gwanghwamun Square.' },
    { ko: '궁체는 궁궐에서 여성들이 쓰던 한글 붓글씨에서 나왔어요.', en: 'Gungche is a brush style that grew from Hangul written by women in the royal palace.' },
    { ko: '한글은 소리를 그대로 적는 소리글자예요.', en: 'Hangul is a phonetic alphabet that writes down sounds.' },
    { ko: '한석봇이 쓰는 글씨는 조선궁서체를 바탕으로 했어요.', en: 'Hanseokbot writes in a style based on the Joseon Gungseo typeface.' },
  ];

  const PHRASES = [
    { text: '사랑해', meaning: 'I love you' },
    { text: '행복하세요', meaning: 'Be happy' },
    { text: '오늘도 좋은 하루', meaning: 'Have a good day today' },
    { text: '꿈은 이루어진다', meaning: 'Dreams come true' },
    { text: '고마워요', meaning: 'Thank you' },
    { text: '웃으면 복이 와요', meaning: 'Smile and luck will come' },
    { text: '건강하세요', meaning: 'Stay healthy' },
    { text: '늘 응원해', meaning: 'Always cheering for you' },
    { text: '함께라서 좋아', meaning: 'Glad we are together' },
    { text: '힘내요', meaning: 'Cheer up' },
    { text: '반가워요', meaning: 'Nice to meet you' },
    { text: '천천히 가도 괜찮아', meaning: 'It is okay to go slowly' },
    { text: '좋은 일만 가득', meaning: 'Only good things ahead' },
    { text: '새해 복 많이 받으세요', meaning: 'Happy New Year' },
    { text: '너는 빛나', meaning: 'You shine' },
    { text: '꽃길만 가자', meaning: 'Only flower-lined roads ahead' },
    { text: '소중한 너', meaning: 'Precious you' },
    { text: '다시 만나요', meaning: 'See you again' },
    { text: '별처럼 빛나라', meaning: 'Shine like a star' },
    { text: '마음이 따뜻해', meaning: 'A warm heart' },
    { text: '다 잘될 거야', meaning: 'Everything will be fine' },
    { text: '즐거운 여행', meaning: 'Have a fun trip' },
    { text: '한글 사랑', meaning: 'Love of Hangul' },
    { text: '오늘의 나를 응원해', meaning: 'Cheering for today’s me' },
    { text: '따뜻한 봄날', meaning: 'A warm spring day' },
    { text: '바람처럼 자유롭게', meaning: 'Free like the wind' },
    { text: '하루하루 감사해', meaning: 'Grateful for every day' },
    { text: '우리 오래 함께해', meaning: 'Let us stay together long' },
  ];

  let last = -1;
  function pick() {
    if (!STORIES.length) return null;
    let i = Math.floor(Math.random() * STORIES.length);
    if (STORIES.length > 1 && i === last) i = (i + 1) % STORIES.length;
    last = i;
    return STORIES[i];
  }

  function randomPhrase(okFn = () => true, current = '') {
    const pool = PHRASES.filter((p) => p.text !== current && okFn(p.text));
    return pool.length ? pool[Math.floor(Math.random() * pool.length)] : null;
  }

  function find(text) { return PHRASES.find((p) => p.text === text) || null; }

  return { pick, randomPhrase, find, STORIES, PHRASES };
})();
