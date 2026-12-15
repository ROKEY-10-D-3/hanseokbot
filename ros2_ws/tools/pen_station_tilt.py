"""호환용 (2026-12-15): 기울여 깊게 잡기가 pen_station.py의 기본이 되어, 이 파일은 pen_station.py를 그대로 부른다.

12/14에 만든 기울여 잡기 시험 파일(사례 ④⑤). 옵션·동작은 pen_station.py와 같다 (--tilt, --grip-z 등).
예전 수직 잡기는 pen_station.py --vertical. 새로 쓸 때는 pen_station.py를 바로 쓰면 된다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pen_station import main  # noqa: E402

if __name__ == '__main__':
    main()
