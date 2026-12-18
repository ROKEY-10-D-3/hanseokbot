"""labels.py — 서버 값 → 화면 글자. 서버(CSV)와 PyQt 관리자 창이 같이 쓴다.

잠금 사유는 웹(static/js/lock.js REASONS)에도 같은 글자가 있다. 어긋나면 tests/test_labels_match_web.py가 실패한다.
관람객도 보는 글이라 rosbridge·DB 같은 말은 쓰지 않는다 (자세한 내용은 잠금 detail에 남음).
"""
MODE_KO = {"name": "이름", "word": "원하는 글자", "star": "K-스타", "portrait": "붓 초상화"}
RESULT_KO = {"writing": "작성 중", "done": "완료", "failed": "실패", "timeout": "시간 초과"}
REASON_KO = {
    "pen_drop": "붓펜 낙하", "network": "로봇 통신 끊김", "timeout": "작성 시간 초과", "result_unknown": "결과 미확인",
    "robot_error": "로봇 오류", "estop": "비상정지 버튼이 눌림", "admin_stop": "관리자가 정지함",
    "pendant_control": "펜던트로 조작 중", "robot_silent": "로봇 응답 없음", "write_failed": "작성 실패",
    "server": "서버 연결 끊김",
}
