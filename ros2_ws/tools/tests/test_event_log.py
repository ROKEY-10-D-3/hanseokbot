"""사건 기록: 사람이 읽을 문장, 원인(직전 두산 알람) 붙이기, 쓸데없는 알람 빼기."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import event_log as E  # noqa: E402
import fsm_core as F  # noqa: E402


def test_1216_failure_reads_clearly(tmp_path):
    ev = E.EventLog(tmp_path / 'a' / E.FILE)
    ev.alarm(2, 7171, '0')                                     # 연결할 때마다 나오는 알람 → 안 남김
    r = F.JobRecord(1, '응우엔', n_strokes=11)
    ev.record(r)
    ev.alarm(2, 1205, '[CheckUnavailableBlendRad] …')
    r.done_strokes = 7
    ev.record(r)                                               # 획마다 불려도 남기지 않음
    ev.error(F.RobotFault('E9', '공중 이동: 로봇이 출발하지 않음'), {'char': '엔', 'char_stroke': 2, 'char_strokes': 5})
    r.status = 'failed'
    ev.record(r)
    got = E.read(ev.path)
    assert [d['kind'] for d in got] == ['job', 'alarm', 'error', 'job']
    e = got[2]
    assert e['title'] == "'엔' 2/5획을 쓰다가 로봇이 명령대로 움직이지 않음"
    assert '거부' in e['cause'] and '홈 이동' in e['todo'] and e['detail'].startswith('E9')
    assert '7/11획' in got[3]['detail']


def test_unknown_stays_raw_and_old_alarm_not_blamed(tmp_path):
    ev = E.EventLog(tmp_path / E.FILE)
    ev.alarm(3, 9999, 'Something')
    ev._alarm = (ev._alarm[0] - E.ALARM_LINK_S - 1, ev._alarm[1])
    ev.error(F.RobotFault('E99', '처음 보는 오류'))
    a, e = E.read(ev.path)
    assert '9999' in a['title'] and 'Something' in a['title'] and e['cause'] == '' and e['title'] == '처음 보는 오류'


def test_every_fault_code_has_help_and_log_never_raises(tmp_path):
    for c in ('E1', 'E2', 'E3', 'E4', 'E5', 'E6', 'E7', 'E9', 'E11', 'E14', 'E16', 'E17'):
        assert all(E.explain(c))
    warns = []
    (tmp_path / 'f').write_text('')
    E.EventLog(tmp_path / 'f' / 'x.jsonl', warn=warns.append).add('job', 'ok', 'x')      # 폴더를 못 만듦
    assert warns
