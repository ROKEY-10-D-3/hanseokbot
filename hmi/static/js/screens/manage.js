/*
 * screens/manage.js — 관리자 '문구 관리' (DB 편집)
 *
 * 탭 3개: 추천 문구·속담 / K-스타 이름 / 예외 글자
 *  - 표에서 '수정' → 그 줄이 입력창으로 바뀜 → '저장' / '취소'
 *  - '+ 새로 추가' → 맨 위에 빈 입력 줄
 *  - '삭제' → 확인 창(HS.ui.confirm)에서 한 번 더 확인
 * 저장하면 DB에 바로 쓰고, 사용자 화면이 쓰는 목록(HS.data)도 다시 받아 바로 반영한다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.manage = (function () {
  const { $, $$, esc } = HS.ui;
  let kind = 'phrases';
  let editing = null;          // 수정 중인 행 id, 새 행은 'new'

  const TAB_KO = { idol: '아이돌', character: '캐릭터', drama: '드라마' };
  const KINDS = ['속담', '사자성어'];   // 추천 문구의 속담 종류 (화면에 '— 한국 속담' / '— 사자성어'로 표시)

  // 탭별 열 정의: key, 제목, 입력창 너비
  const COLS = {
    phrases: [
      ['text', '문구', 110], ['roman', '발음', 130], ['meaning', '뜻', 120],
      ['proverb', '속담', 220], ['proverb_en', '속담 영어', 220], ['kind', '종류', 110],
    ],
    stars: [
      ['tab', '탭', 100], ['grp', '그룹·작품', 190], ['name_ko', '한글 이름', 140], ['name_en', '영어 이름', 180],
    ],
    exceptions: [['ch', '예외 글자 (로봇이 쓸 수 없는 글자)', 160]],
  };

  const list = () => (kind === 'phrases' ? HS.api.phrases() : kind === 'stars' ? HS.api.stars() : HS.api.exceptions());

  /** 보기용 셀 */
  function viewCell(key, row) {
    if (key === 'tab') return esc(TAB_KO[row.tab] || row.tab);
    if (key === 'kind') return `<span class="nowrap">${esc(row.kind || '속담')}</span>`;
    if (key === 'text' || key === 'name_ko' || key === 'ch') return `<span class="gs-cell">${esc(row[key])}</span>`;
    return esc(row[key]);
  }

  /** 입력용 셀 */
  function editCell(key, row, width) {
    const v = row ? row[key] ?? '' : '';
    if (key === 'kind') {
      const cur = v || '속담';
      return `<select data-k="kind" class="cell-in">${KINDS.map((k) =>
        `<option value="${k}" ${cur === k ? 'selected' : ''}>${k}</option>`).join('')}</select>`;
    }
    if (key === 'tab') {
      return `<select data-k="tab" class="cell-in">${Object.entries(TAB_KO).map(([k, ko]) =>
        `<option value="${k}" ${v === k ? 'selected' : ''}>${ko}</option>`).join('')}</select>`;
    }
    return `<input data-k="${key}" class="cell-in" style="width:${width}px" value="${esc(v)}" ${key === 'ch' ? 'maxlength="1"' : ''}>`;
  }

  async function render() {
    $$('#manageTabs .subtab').forEach((t) => t.classList.toggle('active', t.dataset.kind === kind));
    let rows = [];
    try { rows = await list(); } catch (e) {
      $('#manageTable').innerHTML = `<div class="empty-row err">DB 서버에 연결할 수 없습니다 — ${esc(e.message)}</div>`;
      return;
    }
    const cols = COLS[kind];
    const head = `<tr>${cols.map((c) => `<th class="c-${c[0]}">${c[1]}</th>`).join('')}<th class="act"></th></tr>`;
    const newRow = editing === 'new'
      ? `<tr class="editing" data-id="new">${cols.map((c) => `<td class="c-${c[0]}">${editCell(c[0], null, c[2])}</td>`).join('')}
         <td class="act"><button class="lnk teal" data-act="save">저장</button><button class="lnk" data-act="cancel">취소</button></td></tr>`
      : '';
    const body = rows.map((r) => {
      if (editing === r.id) {
        return `<tr class="editing" data-id="${r.id}">${cols.map((c) => `<td class="c-${c[0]}">${editCell(c[0], r, c[2])}</td>`).join('')}
          <td class="act"><button class="lnk teal" data-act="save">저장</button><button class="lnk" data-act="cancel">취소</button></td></tr>`;
      }
      const edit = kind === 'exceptions' ? '' : '<button class="lnk teal" data-act="edit">수정</button>';
      const del = '<button class="lnk red" data-act="del">삭제</button>';
      return `<tr data-id="${r.id}">${cols.map((c) => `<td class="c-${c[0]}">${viewCell(c[0], r)}</td>`).join('')}<td class="act">${edit}${del}</td></tr>`;
    }).join('');
    $('#manageTable').innerHTML = (newRow || body)
      ? `<table class="tbl manage"><thead>${head}</thead><tbody>${newRow}${body}</tbody></table>`
      : '<div class="empty-row">항목이 없습니다. 오른쪽 위 "+ 새로 추가"로 넣으세요.</div>';
    const first = $('#manageTable tr.editing input');
    if (first) first.focus();
  }

  /** 수정·추가한 줄을 읽어 검사하고 저장한다. */
  async function save(tr) {
    const data = {};
    tr.querySelectorAll('[data-k]').forEach((el) => { data[el.dataset.k] = el.value.trim(); });
    // 로봇이 쓰는 글자는 완성형 한글·공백만
    const koKey = kind === 'phrases' ? 'text' : kind === 'stars' ? 'name_ko' : 'ch';
    const v = HS.hangul.validate(data[koKey], []);
    if (!v.ok) { HS.ui.toast(v.msg, 'warn'); return; }
    if (kind === 'phrases' && !data.roman) {
      data.roman = HS.hangul.romanize(data.text).replace(/ · /g, '-');   // 발음을 비워 두면 자동으로 채움
    }
    try {
      const id = tr.dataset.id;
      if (kind === 'phrases') { id === 'new' ? await HS.api.addPhrase(data) : await HS.api.updatePhrase(id, data); }
      else if (kind === 'stars') { id === 'new' ? await HS.api.addStar(data) : await HS.api.updateStar(id, data); }
      else { await HS.api.addException(data.ch); }
      editing = null;
      // 로봇이 아직 못 쓰는 글자가 있으면 저장은 하되 알린다 (관람객 화면에서 확인 버튼이 막힘)
      const av = kind === 'exceptions' ? { ok: true } : HS.hangul.validate(data[koKey], [], HS.data.available);
      HS.ui.toast(av.ok ? '저장했습니다' : `저장했지만 ${av.msg} (관람객 화면에서 막힘)`, av.ok ? '' : 'warn');
      await HS.app.reloadData();
      render();
    } catch (e) { HS.ui.toast('저장 실패: ' + e.message, 'warn'); }
  }

  /** 삭제: 화면 안 확인 창으로 한 번 묻고 지운다. */
  async function remove(id, label) {
    const what = { phrases: '추천 문구를', stars: 'K-스타 이름을', exceptions: '예외 글자를' }[kind];
    const ok = await HS.ui.confirm(`${what} 삭제할까요?`, `"${label}" — 삭제하면 사용자 화면에서도 바로 사라집니다.`, '삭제');
    if (!ok) return;
    try {
      if (kind === 'phrases') await HS.api.deletePhrase(id);
      else if (kind === 'stars') await HS.api.deleteStar(id);
      else await HS.api.deleteException(id);
      HS.ui.toast('삭제했습니다');
      await HS.app.reloadData();
      render();
    } catch (e) { HS.ui.toast('삭제 실패: ' + e.message, 'warn'); }
  }

  return {
    init() {
      $('#manageTabs').addEventListener('click', (e) => {
        const t = e.target.closest('.subtab');
        if (!t) return;
        kind = t.dataset.kind;
        editing = null;
        render();
      });
      $('#manageAdd').addEventListener('click', () => { editing = 'new'; render(); });
      $('#manageTable').addEventListener('click', (e) => {
        const b = e.target.closest('[data-act]');
        if (!b) return;
        const tr = b.closest('tr');
        const id = tr.dataset.id === 'new' ? 'new' : Number(tr.dataset.id);
        if (b.dataset.act === 'edit') { editing = id; render(); }
        if (b.dataset.act === 'cancel') { editing = null; render(); }
        if (b.dataset.act === 'save') save(tr);
        if (b.dataset.act === 'del') remove(id, tr.querySelector('.gs-cell') ? tr.querySelector('.gs-cell').textContent : '');
      });
      $('#manageTable').addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && e.target.matches('.cell-in')) save(e.target.closest('tr'));
        if (e.key === 'Escape') { editing = null; render(); }
      });
    },
    enter() { editing = null; render(); },
  };
})();
