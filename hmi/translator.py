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
            res = self.tr.translate_batch(toks, beam_size=4, max_decoding_length=128, replace_unknowns=True)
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

    # 1) 이름 → 숫자 자리표시 (긴 이름부터, 단어 경계로, 대소문자 무시)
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
    sents = [s.strip() for s in _SENT_RE.findall(work) if s.strip()] or [work]
    raw = " ".join(get_engine()(sents)).strip()

    # 3) 자리표시 → 한글 이름 (+ 조사 맞추기). 빠졌으면 앞에 붙인다.
    ko = raw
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
    out = {"ko": clean_korean(ko) if clean else ko.strip(), "raw": raw, "names_kept": kept}

    _cache[key] = out
    if len(_cache) > _CACHE_MAX:
        _cache.popitem(last=False)
    return dict(out)


if __name__ == "__main__":       # 터미널에서 바로 시험: python3 translator.py "I love you, Tom" Tom=톰
    import sys
    args = sys.argv[1:] or ["I love you."]
    nm = dict(a.split("=", 1) for a in args[1:] if "=" in a)
    print(translate(args[0], nm))
