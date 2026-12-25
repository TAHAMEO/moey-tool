# SPDX-License-Identifier: GPL-3.0-or-later
"""How words are pronounced, from eSpeak NG. A small program of its own.

eSpeak NG is free software under the GNU GPL, version 3 or later, and so is this file. CLIPFORGE does not load it: it
starts this program, writes one JSON line per request to it and reads one back, as it does with FFmpeg. eSpeak NG comes
from the "espeakng-loader" package; its source code is at https://github.com/espeak-ng/espeak-ng.

    {"lang": "hi", "text": "नमस्ते"}  ->  {"phonemes": "nəmˈʌsteː"}
"""
import ctypes
import json
import re
import sys

MARKS = ";:,.!?¡¿—…\"«»“”()"
SAME = {"،": ",", "؛": ";", "؟": "?", "۔": ".", "।": ".", "॥": ".", "\n": ".", "–": "—"}


def plain(path):
    """The path as eSpeak NG can open it: on Windows it reads no letters outside the system's code page (a user name
    in Hindi or Urdu letters), the short 8.3 name always works."""
    if sys.platform == "win32" and not path.isascii():
        short = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(path, short, 1024):
            return short.value
    return path


def load():
    import espeakng_loader

    lib = ctypes.cdll.LoadLibrary(str(espeakng_loader.get_library_path()))
    lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
    lib.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_int]
    if lib.espeak_Initialize(2, 0, plain(str(espeakng_loader.get_data_path())).encode(), 0) < 0:
        raise RuntimeError("eSpeak NG did not start")
    return lib


def say(lib, text):
    rest, out = ctypes.c_char_p(text.encode()), []
    while rest.value:
        out.append((lib.espeak_TextToPhonemes(ctypes.byref(rest), 1, 0x02) or b"").decode())
    return re.sub(r"\([a-z-]+\)", "", " ".join(out)).replace("\u200d", "").strip()


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    lib, voice = load(), None
    for line in sys.stdin:
        try:
            asked = json.loads(line)
            if asked["lang"] != voice:
                if lib.espeak_SetVoiceByName(asked["lang"].encode()) != 0:
                    raise ValueError("no such language")
                voice = asked["lang"]
            text = "".join(SAME.get(c, c) for c in asked["text"])
            parts = re.split(f"([{re.escape(MARKS)}]+)", text)
            made = "".join(p[:1] + " " if i % 2 else say(lib, p) if p.strip() else " " for i, p in enumerate(parts))
            answer = {"phonemes": re.sub(r"\s+", " ", made).replace(" ,", ",").strip()}
        except Exception as exc:  # noqa: BLE001 - answered, so the other side never waits
            answer = {"error": str(exc)[:200]}
        sys.stdout.write(json.dumps(answer, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
