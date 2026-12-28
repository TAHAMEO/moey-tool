"""0.12.0: translation without an AI model (speech/offline_translate.py)."""

from __future__ import annotations

import hashlib

import pytest

from clipforge.providers.base import NoProviderAvailable
from clipforge.providers.hub import hub
from clipforge.speech import caption_language, narration
from clipforge.speech import offline_translate as free


@pytest.fixture
def no_model(monkeypatch):
    def nobody(*_a, **_k):
        raise NoProviderAvailable("none")
    monkeypatch.setattr(hub, "complete_json", nobody)


@pytest.mark.parametrize(("text", "language"), [
    ("I lost forty thousand dollars and nobody told me the truth.", "en"), ("Perdí cuarenta mil dólares y nadie me dijo la verdad.", "es"), ("Ich habe das Geld verloren und es war nicht der Fehler von mir.", "de"),
    ("Je ne sais pas ce que tu veux de moi.", "fr"), ("मुझे सच किसी ने नहीं बताया।", "hi"), ("مجھے کسی نے سچ نہیں بتایا۔", "ur"), ("لم يخبرني أحد بالحقيقة", "ar"), ("Никто не сказал мне правду", "ru"), ("Ніхто не сказав мені її", "uk"),
    ("Bhai mujhe kisi ne sach nahi bataya, kya karo ge aap, main to gaya", "roman")])
def test_the_language_is_recognised(text, language):
    assert free.language_of(text) == language


def test_words_are_cut_at_the_best_known_pair():
    rank = {"\u2581h": -1.0, "he": -2.0, "ll": -1.5, "\u2581he": -0.5, "llo": -0.7, "\u2581hello": -0.1}
    assert free.cut("hello hellx", rank) == ["\u2581hello", "\u2581he", "ll", "x"]
    assert free.cut("", rank) == []


def test_the_pieces_are_read_out_of_the_file(tmp_path):
    import struct

    def piece(text: str, score: float, kind: int | None = None) -> bytes:
        raw = text.encode()
        inner = b"\x0a" + bytes([len(raw)]) + raw + b"\x15" + struct.pack("<f", score) + (bytes([0x18, kind]) if kind else b"")
        return b"\x0a" + bytes([len(inner)]) + inner
    file = tmp_path / "m"
    file.write_bytes(piece("<unk>", 0, 2) + piece("\u2581da", -3.5) + piece("ß", -7.25) + b"\x12\x03abc" + b"\x18\x96\x01")
    assert free._pieces(file) == {"\u2581da": -3.5, "ß": -7.25}


@pytest.mark.parametrize(("said", "written"), [
    ("I lost forty thousand dollars in one year", "I lost 40,000 dollars in one year"), ("two hundred and fifty cars", "250 cars"), ("born in nineteen ninety-eight", "born in 1998"), ("in twenty twenty", "in 2020"),
    ("a hundred people", "100 people"), ("three million views", "3 million views"), ("one hundred twenty thousand five hundred", "120,500"), ("one two three go", "one two three go"), ("one and a half million", "1.5 million"), ("half a million", "0.5 million"), ("twelve eggs", "twelve eggs"), ("someone said tension", "someone said tension")])
def test_numbers_go_in_as_digits(said, written):
    assert free.digits(said) == written


@pytest.mark.parametrize(("before", "after", "gone"), [
    ("I lost 40,000 dollars", "Ich habe 40.000 Dollar verloren", []), ("I lost 40,000 dollars", "Bir yılda 40 bin dolar", []), ("in 1998, 250 cars", "2008 में 250 कारें", ["1998"]), ("17 people", "१७ लोग", []), ("3.5 percent", "3,5 Prozent", []), ("17 people, 5 left", "17 Leute, fünf gingen", ["5"])])
def test_a_lost_number_is_noticed(before, after, gone):
    assert free.lost(before, after) == gone
    assert free.doubtful(before, after) == any(int(n) > 12 for n in gone)


@pytest.mark.parametrize(("after", "wrong"), [("हमने 3 लाख कमाए", True), ("हमने 30 लाख कमाए", False), ("हमने ३० लाख कमाए", False), ("हमने तीन लाख कमाए", True), ("আমরা 3 কোটি পেয়েছি", True), ("ہم نے 30 لاکھ کمائے", False), ("ہم نے 3 ملین کمائے", False), ("हमने तीन हजार कमाए", True), ("Wir haben 3 Millionen verdient", False), ("हमने 3,000,000 कमाए", False)])
def test_lakh_and_crore_are_checked_by_what_they_mean(after, wrong):
    assert free.doubtful("We made three million", after) == wrong


def test_the_owner_is_told_which_number_to_look_at(no_model, monkeypatch):
    monkeypatch.setattr(free, "translate", lambda lines, language, **k: ["Er verkaufte 2008 Autos." for _ in lines])
    words = [{"text": w, "start": n * 0.3, "end": n * 0.3 + 0.25} for n, w in enumerate(["He", "sold", "cars", "in", "1998."])]
    _, note = caption_language.captions(words, 3.0, "de")
    assert "read them once" in note and "Look at the numbers in: “Er verkaufte 2008 Autos.”" in note


def test_what_comes_out_is_written_neatly():
    assert free._neat("Hallo , Welt !", "de", "x") == "Hallo, Welt!"
    assert free._neat("Quoi ?", "fr", "x") == "Quoi ?"
    assert free._neat("یہ سچ ہے.", "ur", "x") == "یہ سچ ہے۔"
    assert free._neat("“So war es.", "de", "So it was.") == "So war es."
    assert free._neat("<unk>", "de", "before") == "before"


def test_it_is_only_asked_when_no_model_is_connected(no_model, monkeypatch):
    asked = []
    monkeypatch.setattr(free, "translate", lambda lines, language, **k: asked.append((lines, language)) or [f"{x} auf Deutsch" for x in lines])
    said = [narration.Line(0, 2, "Hello there"), narration.Line(2, 4, "Bye now")]
    assert caption_language.translate(said, "de") == free.NAME
    assert [x.translated for x in said] == ["Hello there auf Deutsch", "Bye now auf Deutsch"] and asked == [(["Hello there", "Bye now"], "de")]
    said = [narration.Line(0, 2, "Hello there")]
    assert narration.translate(said, "hi") == free.NAME and said[0].translated == "Hello there auf Deutsch"


@pytest.mark.parametrize(("text", "language", "why"), [("I know that you have it", "ta", "isn't good enough in Tamil"), ("Bhai kya kar raha hai aap ka", "de", "Latin letters"), ("ನನಗೆ ಯಾರೂ ಸತ್ಯ ಹೇಳಲಿಲ್ಲ", "de", "doesn't know the language")])
def test_what_it_cannot_do_is_said(no_model, text, language, why):
    with pytest.raises(narration.CantTranslate, match=why) as told:
        caption_language.translate([narration.Line(0, 2, text)], language)
    assert "AI model" in str(told.value)


def test_a_small_computer_is_not_brought_to_a_stop(monkeypatch):
    from clipforge.providers import local_ai

    monkeypatch.setattr(local_ai, "total_memory_gb", lambda: 4.0)
    with pytest.raises(free.NotPossible, match="too little memory"):
        free.translate(["I know that you have it"], "de")


def test_the_same_language_stays_as_it_is():
    assert free.translate(["I know that you have it"], "en") == ["I know that you have it"]


def _server(monkeypatch, files: dict[str, bytes]):
    import httpx

    calls: list[str] = []

    class Answer:
        def __init__(self, data: bytes): self.data = data
        def __enter__(self): return self
        def __exit__(self, *_a): return False
        def raise_for_status(self): pass
        def iter_bytes(self, n: int): yield from (self.data[i:i + n] for i in range(0, len(self.data), n))
    monkeypatch.setattr(httpx, "stream", lambda _m, url, **_k: calls.append(url.rsplit("/", 1)[1]) or Answer(files[url.rsplit("/", 1)[1]]))
    return calls


def test_only_the_right_files_are_kept(monkeypatch, tmp_path):
    monkeypatch.undo()
    monkeypatch.setattr(free, "folder", lambda: tmp_path / "t")
    good = {"a.json": b"one", "b.bin": b"two" * 1000}
    monkeypatch.setattr(free, "FILES", {k: (len(v), hashlib.sha256(v).hexdigest()) for k, v in good.items()})
    _server(monkeypatch, good | {"b.bin": b"xxx" * 1000})
    with pytest.raises(free.NotPossible, match="arrive whole"):
        free.fetch()
    assert not free.ready() and [p.name for p in (tmp_path / "t").iterdir()] == ["a.json"]
    calls, told = _server(monkeypatch, good), []
    free.fetch(lambda p, text: told.append((p, text)))
    assert free.ready() and calls == ["b.bin"] and told[-1][0] == 1.0 and "only once" in told[-1][1]
