"""translator.py 시험 — 진짜 모델 없이 가짜 엔진으로 이름 예외·조사·정리 규칙을 확인한다.
(진짜 모델 시험: tools/setup_translate.sh 후 python3 translator.py "I love you, Tom" Tom=톰)"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import translator as T  # noqa: E402

FAKE = {
    "I love you, 7.": "7, 사랑해.",
    "I love 7": "나는 7를 사랑해",
    "8 and 7 are friends": "8와 7는 친구다",
    "Happy birthday": "생일 축하해",
    "I love you, Tom.": "사랑해, 톰.",
    "Thank you, 7": "고마워요",           # 모델이 자리표시를 빠뜨린 경우
    "Hello. Nice to meet you!": "안녕하세요. 만나서 반가워요!",
}
calls = []


def fake(sents):
    calls.append(list(sents))
    joined = " ".join(sents)
    if joined in FAKE:
        return [FAKE[joined]]
    return [FAKE.get(s, s) for s in sents]


@pytest.fixture(autouse=True)
def engine():
    T.set_engine(fake)
    calls.clear()
    yield
    T.set_engine(None)


def test_name_kept_by_sound():
    assert T.translate("I love you, Tom.", {"Tom": "톰"})["ko"] == "톰 사랑해"


def test_without_name_model_translates_meaning():
    assert T.translate("I love you, Tom.")["ko"] == "사랑해 톰"


def test_particle_fixed_to_batchim():
    assert T.translate("I love Tom", {"Tom": "톰"})["ko"] == "나는 톰을 사랑해"
    assert T.translate("I love Mary", {"Mary": "메리"})["ko"] == "나는 메리를 사랑해"


def test_two_names_and_particles():
    r = T.translate("Tom and Mary are friends", {"Tom": "톰", "Mary": "메리"})
    assert r["ko"] == "톰과 메리는 친구다"


def test_missing_placeholder_puts_name_first():
    r = T.translate("Thank you, Jane", {"Jane": "제인"})
    assert r["ko"] == "제인 고마워요" and r["names_kept"] is False


def test_name_only_is_not_translated():
    assert T.translate("Tom", {"Tom": "톰"})["ko"] == "톰"
    assert calls == []


def test_clean_removes_punctuation():
    assert T.translate("Hello. Nice to meet you!")["ko"] == "안녕하세요 만나서 반가워요"


def test_cache():
    T.translate("Happy birthday")
    T.translate("Happy birthday")
    assert len(calls) == 1


def test_unavailable_without_model(tmp_path, monkeypatch):
    T.set_engine(None)
    monkeypatch.setattr(T, "MODELS_DIR", tmp_path)
    monkeypatch.delenv("HANSEOKBOT_TRANSLATE_MODEL", raising=False)
    with pytest.raises(T.TranslatorUnavailable):
        T.translate("Hello")
    assert T.status()["ok"] is False


def test_fix_particle():
    assert T.fix_particle("빌", "으로") == "로"
    assert T.fix_particle("톰", "로") == "으로"
    assert T.fix_particle("메리", "이") == "가"
