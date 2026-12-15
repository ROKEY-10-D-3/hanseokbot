"""
translator.py — 영어 → 한국어 오프라인 번역 (인터넷 없이, CPU)

엔진: Argos Translate 영→한 모델(translate-en_ko-*.argosmodel)을
      ctranslate2 + sentencepiece로 직접 돌린다.
      (argostranslate 패키지를 통째로 깔면 stanza·torch까지 따라와 수 GB가 되므로,
       모델 파일만 받아 필요한 두 라이브러리로 읽는다.)

준비 (인터넷 되는 곳에서 한 번): hmi/tools/setup_translate.sh
  → pip: ctranslate2, sentencepiece
  → 모델: hmi/models/translate-en_ko-1_1/  (압축을 푼 폴더. 커밋하지 않음)
  모델 위치는 HANSEOKBOT_TRANSLATE_MODEL 환경 변수로 바꿀 수 있다.

이름 예외
  이름은 뜻으로 번역하지 않고 소리대로 쓴다(Tom → 톰). 화면이 이름과 그 한글 표기를
  names={"Tom": "톰"} 으로 넘기면, 번역 전에 이름을 숫자 자리표시(7, 8, …)로 바꿔 두었다가
  번역 결과에서 다시 한글 이름으로 되돌리고, 뒤에 붙은 조사(을/를, 이/가 …)를 받침에 맞게 고친다.
  모델이 자리표시를 빠뜨리면 이름을 문장 앞에 붙인다(이름이 사라지지 않게).
  (12/15 QA) 그 전에 두 가지를 먼저 본다: ① 자주 쓰는 문구 사전 PHRASES(이름을 빼고 찾음),
  ② 이름을 그대로 둔 채 번역해 모델이 영어 이름을 남기면 그 자리를 한글 이름으로 바꿈(자리표시가 문장을 망가뜨리는 일 방지).
  문장 끝 마침표가 없으면 붙여서 번역한다(짧은 입력 품질), 반복 출력은 no_repeat_ngram_size로 막는다.

쓰는 곳
  server.py  POST /api/translate  (원하는 글자 화면, 붓 초상화 옆 글귀 등 화면 어디서나)
  다른 파이썬 코드에서:  from translator import translate;  translate("I love you, Tom", {"Tom": "톰"})
"""

from __future__ import annotations

import os
import re
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Callable, Dict, List, Optional

HERE = Path(__file__).resolve().parent
MODELS_DIR = HERE / "models"
MAX_INPUT = 200            # 영어 입력 최대 글자 수 (종이에는 18칸까지라 이보다 길 일이 없음)


class TranslatorUnavailable(RuntimeError):
    """라이브러리나 모델이 없어 번역할 수 없음 (화면은 '직접 한글로 입력'으로 안내)."""


# ───────────────────────── 엔진 (모델 읽기·번역) ─────────────────────────
def find_model_dir() -> Optional[Path]:
    """모델 폴더(model/model.bin 과 sentencepiece.model 이 있는 곳)를 찾는다."""
    env = os.environ.get("HANSEOKBOT_TRANSLATE_MODEL")
    roots = [Path(env)] if env else []
    roots.append(MODELS_DIR)
    for root in roots:
        if not root.exists():
            continue
        cands = [root] + sorted(root.glob("*en_ko*")) + sorted(root.glob("*/*en_ko*"))
        for d in cands:
            if (d / "model" / "model.bin").exists() and (d / "sentencepiece.model").exists():
                return d
    return None


class ArgosEngine:
    """Argos 모델 폴더 하나를 읽어 문장 목록을 번역한다."""

    def __init__(self, model_dir: Path, threads: int = 0):
        try:
            import ctranslate2
            import sentencepiece
        except ImportError as e:
            raise TranslatorUnavailable(f"번역 라이브러리가 없습니다 ({e.name}). tools/setup_translate.sh 를 실행하세요") from e
        self.sp = sentencepiece.SentencePieceProcessor(model_file=str(model_dir / "sentencepiece.model"))
        self.tr = ctranslate2.Translator(str(model_dir / "model"), device="cpu",
                                         inter_threads=1, intra_threads=threads or min(4, os.cpu_count() or 1))
        self.lock = threading.Lock()

    def __call__(self, sentences: List[str]) -> List[str]:
        toks = [self.sp.encode(s, out_type=str) for s in sentences]
        with self.lock:
            # no_repeat_ngram_size: 같은 낱말을 끝없이 되풀이하는 출력(예: '에마 리엄 리엄 리엄 …')을 막는다
            res = self.tr.translate_batch(toks, beam_size=4, max_decoding_length=128, replace_unknowns=True,
                                          no_repeat_ngram_size=3)
        return [self.sp.decode(r.hypotheses[0]) for r in res]


_engine: Optional[Callable[[List[str]], List[str]]] = None
_engine_err: str = ""
_engine_lock = threading.Lock()


def get_engine() -> Callable[[List[str]], List[str]]:
    """엔진을 처음 쓸 때 한 번 읽는다(1~3초). 실패하면 TranslatorUnavailable."""
    global _engine, _engine_err
    with _engine_lock:
        if _engine is None:
            d = find_model_dir()
            if d is None:
                _engine_err = "번역 모델이 없습니다 (hmi/models/). tools/setup_translate.sh 를 실행하세요"
                raise TranslatorUnavailable(_engine_err)
            _engine = ArgosEngine(d)
        return _engine


def set_engine(engine: Optional[Callable[[List[str]], List[str]]]) -> None:
    """테스트용: 가짜 엔진을 끼운다 (None이면 다음에 다시 모델을 찾음)."""
    global _engine
    with _engine_lock:
        _engine = engine
    _cache.clear()


def status() -> dict:
    """화면·관리자용 상태: 번역 가능 여부와 이유."""
    try:
        get_engine()
        return {"ok": True, "model": str(find_model_dir() or "custom")}
    except TranslatorUnavailable as e:
        return {"ok": False, "error": str(e)}


# ───────────────────────── 한글 조사 맞추기 ─────────────────────────
def has_batchim(word: str) -> bool:
    ch = word[-1] if word else ""
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _rieul_batchim(word: str) -> bool:
    ch = word[-1] if word else ""
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 == 8


# (받침 있을 때, 없을 때)
_PARTICLES = [("으로", "로"), ("이랑", "랑"), ("이여", "여"), ("이야", "야"), ("아", "야"),
              ("을", "를"), ("이", "가"), ("은", "는"), ("과", "와")]
_PARTICLE_RE = "|".join(sorted({p for pair in _PARTICLES for p in pair}, key=len, reverse=True))


def fix_particle(name: str, particle: str) -> str:
    """이름 뒤 조사를 받침에 맞춘다: 톰+를 → 톰을, 메리+을 → 메리를. ('으로'는 ㄹ받침이면 '로')"""
    bat = has_batchim(name)
    for yes, no in _PARTICLES:
        if particle in (yes, no):
            if yes == "으로" and _rieul_batchim(name):
                return "로"
            return yes if bat else no
    return particle


# ───────────────────────── 번역 (이름 예외 포함) ─────────────────────────
_SENT_RE = re.compile(r"[^.!?]+[.!?]*")
_cache: "OrderedDict[tuple, str]" = OrderedDict()
_CACHE_MAX = 500


def clean_korean(text: str) -> str:
    """로봇이 쓸 수 있게 완성된 한글과 띄어쓰기만 남긴다 (문장부호·영어·숫자 제거)."""
    t = re.sub(r"[^가-힣\s]", " ", text)
    return re.sub(r"\s+", " ", t).strip()


# 자주 쓰는 짧은 문구: 모델이 짧은 입력에서 엉뚱한 말을 내는 경우가 많아(예: Congratulations → '모든 사진 보기')
# 키오스크에서 흔한 인사·응원 문구는 사전으로 바로 바꾼다. 키는 소문자, 문장부호 없이.
PHRASES: Dict[str, str] = {
    "i": "나", "hello": "안녕하세요", "hi": "안녕", "goodbye": "안녕히 가세요", "bye": "안녕",
    "welcome": "환영합니다", "welcome to korea": "한국에 오신 것을 환영합니다",
    "thank you": "감사합니다", "thanks": "고마워요", "thank you so much": "정말 감사합니다",
    "thank you mom": "엄마 고마워요", "thank you dad": "아빠 고마워요",
    "i love you": "사랑해요", "love you": "사랑해요", "i love you so much": "정말 사랑해요",
    "love you forever": "영원히 사랑해요", "i miss you": "보고 싶어요", "miss you": "보고 싶어요",
    "love yourself": "너 자신을 사랑하라", "love": "사랑", "peace": "평화", "hope": "희망",
    "family": "가족", "friendship": "우정", "friends": "친구", "happiness": "행복", "dream": "꿈",
    "happy birthday": "생일 축하해요", "congratulations": "축하합니다", "congrats": "축하해요",
    "happy wedding": "결혼 축하해요", "happy new year": "새해 복 많이 받으세요",
    "merry christmas": "메리 크리스마스", "good luck": "행운을 빌어요", "good morning": "좋은 아침이에요",
    "be happy": "행복하세요", "stay happy": "늘 행복하세요", "stay strong": "힘내세요", "cheer up": "힘내요",
    "you can do it": "할 수 있어요", "never give up": "포기하지 마세요", "fighting": "화이팅",
    "dream big": "꿈은 크게", "best friends forever": "영원한 친구", "live laugh love": "살고 웃고 사랑하라",
    "carpe diem": "오늘을 즐겨라", "you are my sunshine": "너는 나의 햇살", "with love": "사랑을 담아",
    "i love korea": "한국을 사랑해요", "seoul": "서울", "korea": "한국",
    "have a nice day": "좋은 하루 보내세요", "happy anniversary": "기념일 축하해요", "see you again": "또 만나요",
}


def _phrase_key(text: str) -> str:
    return " ".join(re.sub(r"[^a-z\s]", " ", text.lower().replace("’", "'").replace("'", "")).split())


def _with_period(sentence: str) -> str:
    """문장 끝에 마침표가 없으면 붙인다. 이 모델은 마침표 없는 짧은 입력에서 엉뚱한 말을 잘 낸다
    (Thank you → '이름', Peace → '(주)정민' / 마침표를 붙이면 '감사합니다', '평화')."""
    return sentence if re.search(r"[.!?]$", sentence) else sentence + "."


def _name_pattern(en: str, particle: bool = False):
    tail = r"(?:'s)?(?![A-Za-z])" + (r"\s?(" + _PARTICLE_RE + r")?" if particle else "")
    return re.compile(r"(?<![A-Za-z])" + re.escape(en) + tail, re.IGNORECASE)


def _placeholders(text: str, n: int) -> List[str]:
    """이름 자리표시: 입력에 없는 한 자리 숫자 (번역 모델은 숫자를 대개 그대로 옮긴다)."""
    digits = [d for d in "789654321" if d not in text]
    return digits[:n]


def translate(text: str, names: Optional[Dict[str, str]] = None, clean: bool = True) -> dict:
    """
    영어 → 한국어.
    names: {영어 이름: 한글 표기}. 이 단어들은 번역하지 않고 한글 표기를 그대로 넣는다.
    clean: True면 결과에서 한글·띄어쓰기만 남긴다 (로봇이 쓸 글자).
    돌려줌: {"ko": 결과, "raw": 모델 원문 출력, "names_kept": 자리표시가 살아남았는지}
    """
    text = " ".join(str(text or "").split())[:MAX_INPUT]
    names = {k.strip(): v.strip() for k, v in (names or {}).items() if k and k.strip() and v and v.strip()}
    if not text:
        return {"ko": "", "raw": "", "names_kept": True}

    key = (text, tuple(sorted(names.items())), clean)
    if key in _cache:
        _cache.move_to_end(key)
        return dict(_cache[key])

    def done(ko_text: str, raw_text: str, kept: bool = True) -> dict:
        out = {"ko": clean_korean(ko_text) if clean else ko_text.strip(), "raw": raw_text, "names_kept": kept}
        _cache[key] = out
        if len(_cache) > _CACHE_MAX:
            _cache.popitem(last=False)
        return dict(out)

    # 0) 자주 쓰는 문구 사전 (이름이 섞여 있으면 이름을 빼고 찾고, 이름은 앞에 붙인다: Happy birthday, Sarah → 세라 생일 축하해요)
    rest, found = text, []
    for en, ko_name in sorted(names.items(), key=lambda kv: -len(kv[0])):
        m = _name_pattern(en).search(rest)
        if m:
            found.append((m.start(), ko_name))
            rest = _name_pattern(en).sub(" ", rest)
    pk = _phrase_key(rest)
    if pk in PHRASES:
        lead = " ".join(n for _, n in sorted(found))
        return done((lead + " " + PHRASES[pk]).strip(), "(문구 사전)")

    # 1) 먼저 그대로 번역해 본다. 모델이 영어 이름을 그대로 두면(Tom은 Anna를 …) 그 자리를 한글 이름으로 바꾼다.
    #    숫자 자리표시는 문장을 망가뜨리는 경우가 있어서(Tom loves Anna → '8 사 7') 이쪽을 먼저 쓴다.
    if names and re.search(r"[A-Za-z]", rest):
        sents0 = [_with_period(s.strip()) for s in _SENT_RE.findall(text) if s.strip()] or [_with_period(text)]
        raw0 = " ".join(get_engine()(sents0)).strip()
        present = {en: k for en, k in names.items() if _name_pattern(en).search(text)}
        if re.search(r"[가-힣]", raw0) and present and all(_name_pattern(en).search(raw0) for en in present):
            ko = raw0
            for en, k in sorted(present.items(), key=lambda kv: -len(kv[0])):
                ko = _name_pattern(en, particle=True).sub(
                    lambda m, k=k: k + (fix_particle(k, m.group(1)) if m.group(1) else ""), ko)
            return done(ko, raw0)

    # 2) 이름 → 숫자 자리표시 (긴 이름부터, 단어 경계로, 대소문자 무시)
    work = text
    slots: List[tuple] = []          # (자리표시, 한글 이름)
    marks = _placeholders(text, len(names))
    for (en, ko), mark in zip(sorted(names.items(), key=lambda kv: -len(kv[0])), marks):
        pat = re.compile(r"(?<![A-Za-z])" + re.escape(en) + r"(?:'s)?(?![A-Za-z])", re.IGNORECASE)
        if pat.search(work):
            work = pat.sub(mark, work)
            slots.append((mark, ko))
    # 이름만 입력한 경우(예: "Tom")는 번역하지 않는다
    if slots and not re.search(r"[A-Za-z]", work):
        ko = work
        for mark, name in slots:
            ko = ko.replace(mark, name)
        out = {"ko": clean_korean(ko) if clean else ko, "raw": ko, "names_kept": True}
        _cache[key] = out
        return dict(out)

    # 2) 번역 (문장 단위)
    sents = [_with_period(s.strip()) for s in _SENT_RE.findall(work) if s.strip()] or [_with_period(work)]
    raw = " ".join(get_engine()(sents)).strip()

    # 3) 자리표시 → 한글 이름 (+ 조사 맞추기). 빠졌으면 앞에 붙인다.
    ko = raw
    for mark, _ in slots:       # '7 및 8'(Emma and Liam) → '7과 8' : 이름 사이 '및'은 와/과로 (아래에서 받침에 맞춤)
        ko = re.sub(re.escape(mark) + r" 및 ", mark + "과 ", ko)
    kept = True
    missing = []
    for mark, name in slots:
        pat = re.compile(re.escape(mark) + r"(?![0-9])(" + _PARTICLE_RE + r")?")
        if pat.search(ko):
            ko = pat.sub(lambda m: name + (fix_particle(name, m.group(1)) if m.group(1) else ""), ko)
        else:
            kept = False
            missing.append(name)
    if missing:
        ko = " ".join(missing) + " " + ko
    return done(ko, raw, kept)


if __name__ == "__main__":       # 터미널에서 바로 시험: python3 translator.py "I love you, Tom" Tom=톰
    import sys
    args = sys.argv[1:] or ["I love you."]
    nm = dict(a.split("=", 1) for a in args[1:] if "=" in a)
    print(translate(args[0], nm))
