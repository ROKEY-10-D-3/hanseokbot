import db
import server


def test_practice_switch_preserves_history_and_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "practice.db")
    db.init_db()
    item = server.WriteLogIn(mode="word", text="사랑")
    first = server.start_write_session(item)["id"]
    server.set_recording(server.RecordingSetting(enabled=False))
    db.init_db()
    assert server.stats()["recording"] is False
    assert server.start_write_session(item)["id"] is None
    assert db.finish_write_log(first, "done")
    db.increment_pen()
    assert db.get_pen()["count"] == 1 and db.today_count() == 1
    assert len(db.list_write_logs()) == 1
    server.set_recording(server.RecordingSetting(enabled=True))
    assert server.start_write_session(item)["id"] > first
