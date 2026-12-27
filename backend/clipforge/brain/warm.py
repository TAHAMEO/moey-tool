"""Everything an answer needs, loaded while the call is still being picked up (0.8.8).

The first sentence after a start was answered seconds late: only then were the word tables made, the memory opened and the voice
and the ears loaded. Now that happens in the background the moment a call begins, and again after a long quiet time."""

from __future__ import annotations

import atexit
import logging
import threading
import time

import numpy as np

log = logging.getLogger(__name__)
AGAIN_S = 600  # the ears and the voice are put away after a quiet time (hear.IDLE_S, tts.IDLE_S)
_lock = threading.Lock()
_last = {"at": -AGAIN_S}
_ending = threading.Event()


def _work(voice, language: str) -> None:
    from ..memory.service import get_memory
    from ..speech import hear, tts
    from . import chat, controls, knows

    def ears() -> None:
        if all(hear.ready(n) for n in hear.SIZES_MB):
            faint = np.random.default_rng(0).normal(0, 0.02, hear.RATE).astype(np.float32)
            hear.language_of(faint)
            hear._quick(faint, language, "Chiku")

    def mouth() -> None:
        if tts.ready(voice):
            tts.speak("ठीक है।" if voice.language == "hi" else "Okay.", voice)

    for step in (lambda: (knows.find("clip"), controls.power("clip")), ears, mouth, chat.get_graph, lambda: get_memory().recall("clip", user_id="-", limit=1)):
        if _ending.is_set():
            return
        try:
            step()
        except Exception as exc:  # noqa: BLE001 - only a head start; the answer itself says what is missing
            log.info("warming up: %s", exc)


def _end(at_work: threading.Thread) -> None:
    """The program ends: the step at work is finished first; a model torn away while it loads brings the whole program down."""
    _ending.set()
    at_work.join(20)


def call(voice, language: str = "en") -> bool:
    """Load it all in the background. False: it was done a moment ago."""
    with _lock:
        if time.monotonic() - _last["at"] < AGAIN_S:
            return False
        _last["at"] = time.monotonic()
    thread = threading.Thread(target=_work, args=(voice, language), name="warm-up", daemon=True)
    thread.start()
    atexit.register(_end, thread)
    return True
