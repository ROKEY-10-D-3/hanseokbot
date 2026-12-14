/*
 * screens/star.js — ③-1 K-스타 이름 쓰기
 *
 * - 탭(아이돌 / 캐릭터 / 드라마) → 그룹별 이름 버튼 (한글 이름은 조선궁서체, 아래 영어 이름)
 * - 고르면 화선지 미리보기 + 발음 + "영어 이름 · 그룹/작품". 확인을 누르면 로봇에 전송.
 * - 목록은 DB(stars)에서 온다. 관리자 '문구 관리 > K-스타 이름'에서 고친다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.star = (function () {
  const { $, $$, esc } = HS.ui;
  let tab = 'idol';
  let picked = null;     // 고른 stars 행

  /** 지금 탭의 이름들을 그룹별로 묶어 그린다. */
  function renderList() {
    $$('#starTabs .tab').forEach((t) => t.classList.toggle('on', t.dataset.tab === tab));
    const rows = HS.data.stars.filter((s) => s.tab === tab);
    const groups = [];
    rows.forEach((s) => {
      let g = groups.find((x) => x.name === s.grp);
      if (!g) groups.push(g = { name: s.grp, items: [] });
      g.items.push(s);
    });
    $('#starList').innerHTML = groups.length ? groups.map((g) => `
      <div class="star-group">
        <div class="star-grp">${esc(g.name)}</div>
        <div class="star-btns">${g.items.map((s) => `
          <button class="star-btn ${picked && picked.id === s.id ? 'on' : ''}" data-id="${s.id}">
            <div class="star-ko">${esc(s.name_ko)}</div>
            <div class="star-en">${esc(s.name_en)}</div>
          </button>`).join('')}
        </div>
      </div>`).join('') : '<div class="sub">등록된 이름이 없습니다 · No names yet</div>';
  }

  function renderPreview() {
    const text = picked ? picked.name_ko : '';
    const v = HS.hangul.validate(text, HS.data.exceptions, HS.data.available);
    HS.ui.setPaper($('#starPaper'), text, { bad: v.bad });   // 예외 글자는 빨간색
    $('#starPron').textContent = text ? HS.hangul.romanize(text) : '';
    $('#starInfo').textContent = picked ? [picked.name_en, picked.grp].filter(Boolean).join(' · ') : '';
    $('#starErr').textContent = picked && !v.ok ? `${v.msg} · ${v.msgEn}` : '';
    $('#starOk').disabled = !picked || !v.ok;
  }

  function confirm() {
    if ($('#starOk').disabled) return;
    HS.writing.start({
      mode: 'star',
      text: picked.name_ko,
      pron: $('#starPron').textContent,
      meaning: $('#starInfo').textContent,
    });
  }

  return {
    init() {
      $('#starTabs').addEventListener('click', (e) => {
        const t = e.target.closest('.tab');
        if (!t) return;
        tab = t.dataset.tab;
        renderList();
      });
      $('#starList').addEventListener('click', (e) => {
        const b = e.target.closest('.star-btn');
        if (!b) return;
        picked = HS.data.stars.find((s) => String(s.id) === b.dataset.id) || null;
        renderList();
        renderPreview();
      });
      $('#starOk').addEventListener('click', confirm);
    },
    enter() {
      tab = 'idol';
      picked = null;
      renderList();
      renderPreview();
    },
    onEnter: confirm,
    onEsc() { HS.app.go('home'); },
  };
})();
