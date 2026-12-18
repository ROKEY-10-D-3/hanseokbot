

def test_servo_off_after_link_loss_is_comm_fault():
    """랜선이 빠져 서보가 꺼지면 '닿음(E4)'이 아니라 통신 끊김(E3)으로 안내 (12/18 실기)."""
    import types
    import real_io as R
    io = R.RealIO.__new__(R.RealIO)
    io.r = types.SimpleNamespace(D=types.SimpleNamespace(get_robot_state=lambda: 3))
    io.authority_fault = lambda: None
    io.watcher = types.SimpleNamespace(disconnected=True)
    f = io.robot_state_fault()
    assert f.code == 'E3' and not f.can_move and '서보 켜기' in f.msg
    io.watcher.disconnected = False
    io.link_down = lambda: ''
    assert io.robot_state_fault().code == 'E4'          # 통신 흔적 없음 = 예전처럼 서보 꺼짐(E4)
    io.r.D.get_robot_state = lambda: 5
    io.link_down = lambda: '랜선 빠짐'
    assert io.robot_state_fault().code == 'E4'          # 보호정지는 그대로
