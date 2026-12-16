/*
 * screens/name.js — ② 내 이름 쓰기
 *
 * - 한글 이름 입력 → 변환 없이 그대로 미리보기, 발음은 표시하지 않음
 * - 영어 이름 입력 → 외래어 표기법 규칙(hangul.js)으로 한글 변환 → '수정 가능한 입력창'에 넣고
 *                    미리보기 아래에 글자별 로마자 발음 표시 (한글을 고치면 발음도 같이 바뀜)
 * - 한글·영어가 섞이거나 다른 문자가 있으면 안내하고 확인 버튼을 막는다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.name = (function () {
  const { $ } = HS.ui;
  const H = HS.hangul;
  let kind = 'empty';

  /** 로봇에 보낼 최종 한글 (앞뒤 공백 제거, 연속 공백 하나로) */
  function finalText() {
    const raw = kind === 'english' ? $('#nameKo').value : $('#nameInput').value;
    return raw.trim().replace(/\s+/g, ' ');
  }

  /** 미리보기·발음·오류·버튼 상태를 지금 입력에 맞게 다시 그린다. */
  function render() {
    const text = finalText();
    let err = '';
    if (kind === 'mixed') err = '한글과 영어를 섞어 쓸 수 없어요 · Please use only English or only Korean';
    else if (kind === 'invalid') {
      const bad = [...new Set([...$('#nameInput').value].filter((ch) => !/[가-힣A-Za-z ]/.test(ch)))];
      err = `영어 또는 한글만 입력해 주세요: ${bad.join(' ')} · Letters only (English or Korean)`;
    }
    let ok = false, badChars = [];
    if (!err && kind !== 'empty') {
      const v = H.validate(text, HS.data.exceptions, HS.data.available);
      ok = v.ok;
      badChars = v.bad;                          // 예외 글자는 미리보기에서 빨간색
      if (!v.ok && text) err = `${v.msg} · ${v.msgEn}`;
    }
    $('#nameErr').textContent = err;
    $('#nameInput').classList.toggle('bad', !!err && kind !== 'english');
    $('#nameKo').classList.toggle('bad', !!err && kind === 'english');
    $('#nameOk').disabled = !ok;

    const showKo = (kind === 'english') ? text : (kind === 'korean' ? text : '');
    HS.ui.setPaper($('#namePaper'), showKo, { bad: badChars });
    // 발음은 영어 이름일 때만 (요청서 1-2)
    const pron = kind === 'english' && text ? H.romanize(text) : '';
    $('#namePron').textContent = pron;
    $('#namePronLbl').textContent = pron ? '발음 / Pronunciation' : '';
  }

  /** 이름 입력창이 바뀔 때: 한글/영어 판별, 영어면 한글로 변환해 수정창에 넣는다. */
  function onNameInput() {
    const v = $('#nameInput').value;
    kind = H.detectName(v);
    $('#nameConvBox').hidden = kind !== 'english';
    if (kind === 'english') $('#nameKo').value = H.englishToHangul(v);
    render();
  }

  function confirm() {
    if ($('#nameOk').disabled) return;
    const text = finalText();
    HS.writing.start({
      mode: 'name',
      text,
      pron: kind === 'english' ? H.romanize(text) : '',
      meaning: '',
    });
  }

  return {
    init() {
      $('#nameInput').addEventListener('input', onNameInput);
      $('#nameKo').addEventListener('input', render);
      $('#nameOk').addEventListener('click', confirm);
    },
    enter() {
      $('#nameInput').value = '';
      $('#nameKo').value = '';
      onNameInput();
      setTimeout(() => $('#nameInput').focus(), 80);
    },
    onEnter: confirm,
    onEsc() { HS.app.go('home'); },
  };
})();
