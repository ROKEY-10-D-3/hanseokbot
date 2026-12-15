"""호환용 (2026-12-15): 기울여 깊게 잡기가 write_text.py의 기본이 되어, 이 파일은 write_text.py를 그대로 부른다.

12/14에 만든 기울여 잡기 시험 파일(사례 ④⑤). 옵션·동작은 write_text.py와 같다 (--tilt, --grip-z 등).
예전 수직 잡기는 write_text.py --vertical. 새로 쓸 때는 write_text.py를 바로 쓰면 된다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from write_text import main  # noqa: E402

if __name__ == '__main__':
    main()
