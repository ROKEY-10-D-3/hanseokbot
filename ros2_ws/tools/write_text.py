"""호환용 별칭 (2026-12-15): 글씨 쓰기 본체는 write_text_tilt.py로 합쳤다 (붓펜은 늘 기울여 깊게 잡기, robot.yaml tilt_grip).

`import write_text`와 `python3 write_text.py ...` 둘 다 write_text_tilt.py와 똑같이 동작한다 — 로봇 노드 브랜치
(hanseokbot_node.py·robot_io.py), brush_lut/draw_lines.py, 예전 문서·명령 메모가 이 이름을 쓰기 때문.
새 코드는 write_text_tilt를 import할 것. 위 사용처가 모두 바뀌면 이 파일은 지워도 된다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import write_text_tilt as _impl  # noqa: E402

if __name__ == '__main__':
    _impl.main()
else:
    sys.modules[__name__] = _impl          # import write_text → 같은 모듈 객체 (함수·상수·전역 모두 공유)
