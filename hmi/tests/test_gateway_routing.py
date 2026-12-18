"""게이트웨이: 작업 거절은 보낸 화면에만, 끝 알림은 작업을 보낸 길에서만 (12/18 검토)."""
import asyncio
import types

import ros_gateway as G


class FakeWS:
    def __init__(self):
        self.got = []

    async def send_text(self, data):
        self.got.append(data)


def _gw(loop):
    gw = G.Gateway.__new__(G.Gateway)
    gw.clients, gw.loop, gw.link = set(), loop, "connected"
    gw.last, gw.pen_at = {"robot": None, "detail": None}, 0.0
    gw.log = lambda *_: None
    return gw


def test_reject_goes_only_to_sender():
    loop = asyncio.new_event_loop()
    gw = _gw(loop)
    a, b = FakeWS(), FakeWS()
    gw.clients |= {a, b}
    gw.emit_to(b, "rejected", "로봇이 다른 작업 중")
    gw.emit("done", True)
    loop.run_until_complete(asyncio.sleep(0.05))
    assert len(a.got) == 1 and "done" in a.got[0]
    assert len(b.got) == 2 and "rejected" in b.got[0]
    gone = FakeWS()                                   # 끊긴 화면이면 모두에게
    gw.emit_to(gone, "rejected", "x")
    loop.run_until_complete(asyncio.sleep(0.05))
    assert any("rejected" in d for d in a.got)
    loop.close()


def test_action_job_reject_routed_to_origin_and_topic_done_ignored():
    loop = asyncio.new_event_loop()
    gw = _gw(loop)
    a, b = FakeWS(), FakeWS()
    gw.clients |= {a, b}
    link = G._RosLink(gw)
    link.use_action = True
    cbs = []

    class Fut:
        def __init__(self, res):
            self.res = res

        def result(self):
            return self.res

        def add_done_callback(self, fn):
            cbs.append((fn, self))

    link.WriteJob = types.SimpleNamespace(Goal=lambda **k: k)
    link.action = types.SimpleNamespace(send_goal_async=lambda g: Fut(types.SimpleNamespace(accepted=False)))
    gw._impl = link
    assert gw.handle({"op": "write_text", "text": "가"}, origin=b) is True
    assert link.job_via == "action"
    fn, f = cbs.pop()
    fn(f)
    loop.run_until_complete(asyncio.sleep(0.05))
    assert a.got == [] and any("rejected" in d for d in b.got)
    loop.close()
