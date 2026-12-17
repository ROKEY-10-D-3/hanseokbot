/*
 * screens/home.js — ① 첫 화면: 모드 선택 카드 (名 내 이름 / 字 원하는 글자 / 星 K-스타 이름 / 畵 붓 초상화)
 * 카드를 누르면 해당 입력 화면으로 간다. 훈민정음 서문은 index.html에 그대로 있다.
 */
window.HS = window.HS || {};
HS.screens = HS.screens || {};

HS.screens.home = {
  /** 처음 한 번: 카드 클릭 연결 */
  init() {
    HS.ui.$$('#scr-home .card').forEach((card) => {
      card.addEventListener('click', () => HS.app.go(card.dataset.go));
    });
  },
  enter() {},
};
