"""translator.py 시험 — 진짜 모델 없이 가짜 엔진으로 이름 예외·조사·정리 규칙을 확인한다.
(진짜 모델 시험: tools/setup_translate.sh 후 python3 translator.py "I love you, Tom" Tom=톰)"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import translator as T  # noqa: E402

FAKE = {   # 번역 전 문장 끝에 마침표를 붙이므로(짧은 입력 품질) 키도 마침표로 끝난다
    "I really love you, 7.": "7, 정말 사랑해.",
    "I love 7.": "나는 7를 사랑해",
    "8 and 7 are friends.": "8와 7는 친구다",
    "Happy holidays.": "즐거운 휴일",
    "I really love you, Tom.": "정말 사랑해, 톰.",
    "Thank you a lot, 7.": "고마워요",    # 모델이 자리표시를 빠뜨린 경우
    "Hello. Nice to meet you!": "안녕하세요. 만나서 반가워요!",
    "Tom loves Anna.": "Tom은 Anna를 좋아합니다.",   # 모델이 영어 이름을 그대로 둔 경우
    "8 loves 7.": "8 사 7",                           # 자리표시를 쓰면 문장이 망가지던 실제 출력
    "7 and 8.": "7 및 8 및 8 및 8.",
    "Emma and Liam.": "엠마와 리암.",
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
    assert T.translate("I really love you, Tom.", {"Tom": "톰"})["ko"] == "톰 정말 사랑해"


def test_without_name_model_translates_meaning():
    assert T.translate("I really love you, Tom.")["ko"] == "정말 사랑해 톰"


def test_particle_fixed_to_batchim():
    assert T.translate("I love Tom", {"Tom": "톰"})["ko"] == "나는 톰을 사랑해"
    assert T.translate("I love Mary", {"Mary": "메리"})["ko"] == "나는 메리를 사랑해"


def test_two_names_and_particles():
    r = T.translate("Tom and Mary are friends", {"Tom": "톰", "Mary": "메리"})
    assert r["ko"] == "톰과 메리는 친구다"


def test_missing_placeholder_puts_name_first():
    r = T.translate("Thank you a lot, Jane", {"Jane": "제인"})
    assert r["ko"] == "제인 고마워요" and r["names_kept"] is False


def test_name_only_is_not_translated():
    assert T.translate("Tom", {"Tom": "톰"})["ko"] == "톰"
    assert calls == []


def test_clean_removes_punctuation():
    assert T.translate("Hello. Nice to meet you!")["ko"] == "안녕하세요 만나서 반가워요"


def test_cache():
    T.translate("Happy holidays")
    T.translate("Happy holidays")
    assert len(calls) == 1


def test_unavailable_without_model(tmp_path, monkeypatch):
    T.set_engine(None)
    monkeypatch.setattr(T, "MODELS_DIR", tmp_path)
    monkeypatch.delenv("HANSEOKBOT_TRANSLATE_MODEL", raising=False)
    with pytest.raises(T.TranslatorUnavailable):
        T.translate("Hello there, my friend")   # 문구 사전에 없는 문장 (사전은 모델 없이도 됨)
    assert T.status()["ok"] is False


def test_fix_particle():
    assert T.fix_particle("빌", "으로") == "로"
    assert T.fix_particle("톰", "로") == "으로"
    assert T.fix_particle("메리", "이") == "가"


# ── 12/15 QA에서 실제 모델로 찾은 문제의 회귀 시험 ──
def test_period_added_before_translation():
    T.translate("I love Tom", {"Tom": "톰"})
    assert all(x.endswith(".") for c in calls for x in c)


def test_names_kept_in_english_by_model_are_replaced_first():
    # 자리표시(8 loves 7)를 쓰면 '8 사 7'로 망가지던 문장: 모델이 이름을 그대로 두면 그 자리를 바꾼다
    assert T.translate("Tom loves Anna", {"Tom": "톰", "Anna": "애나"})["ko"] == "톰은 애나를 좋아합니다"


def test_and_between_names_and_repetition_trimmed_by_particle():
    assert T.translate("Emma and Liam", {"Emma": "에마", "Liam": "리엄"})["ko"].startswith("에마와 리엄")


def test_phrase_table_for_short_greetings():
    assert T.translate("Congratulations")["ko"] == "축하합니다"
    assert T.translate("Thank you!")["ko"] == "감사합니다"
    assert T.translate("Happy birthday, Sarah", {"Sarah": "세라"})["ko"] == "세라 생일 축하해요"
    assert calls == []


def test_engine_uses_no_repeat_option():
    import inspect
    assert "no_repeat_ngram_size" in inspect.getsource(T.ArgosEngine.__call__)
