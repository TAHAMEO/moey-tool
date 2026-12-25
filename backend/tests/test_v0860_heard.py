"""0.8.6: commands said aloud in Hindi, the way the speech recognition really wrote them down."""

import pytest

from clipforge.brain import controls, heard, leftoff, smalltalk


@pytest.mark.parametrize("written,meant", [
    ("चोप हो जाओ।", "quiet"), ("आवास बंद करो।", "quiet"), ("औराम करो।", "off"), ("बंद होजा", "off"), ("चोप होजा।", "quiet"),
])
def test_the_switch_is_understood_as_it_was_heard(written, meant):
    assert controls.power(heard.mend(written)) == meant


@pytest.mark.parametrize("written,values", [
    ("काप्शन बड़े करो।", {"clips.caption_size": "large"}),
    ("खब्षन बड़े करो।", {"clips.caption_size": "large"}),
    ("काप्शन नीचे करो।", {"clips.caption_place": "low"}),
    ("कैप्षिन उपर रख हो", {"clips.caption_place": "high"}),
    ("मुझेख बंद करो।", {"clips.use_licensed_music": False}),
])
def test_settings_are_understood_as_they_were_heard(written, values):
    wishes = controls.wishes(heard.mend(written))[0]
    assert [w.values for w in wishes] == [values]


@pytest.mark.parametrize("written,page", [("शेदिल खलो।", "/schedule"), ("तेमपले दिखाओ", "/templates"), ("सेटिंग्स क्लो", "/settings")])
def test_pages_are_understood_as_they_were_heard(written, page):
    assert controls.page(heard.mend(written))[0] == page


def test_a_question_about_the_work_is_understood_as_it_was_heard():
    assert leftoff.asked(heard.mend("कुन्सा काम बागी है?")) == "todo"
    assert leftoff.asked(heard.mend("हम कहार रुके थे?"))


@pytest.mark.parametrize("talk", """तुम्हारा दिन कैसा रहा|मेरी अम्मी की तबीयत ठीक नहीं है|आज बहुत गर्मी है|अली का फ़ोन आया था|मुझे भूख लगी है|कल मैं लाहौर जाऊँगा|तुम बहुत अच्छे हो|मेरा दोस्त बीमार है|मैं थक गया हूँ
क्या हाल है|शुक्रिया यार|मुझे नींद आ रही है|बारिश हो रही है|तुम कौन हो|भाई ये गाना कमाल का है|मेरी बहन की शादी है|वज़न कैसे कम करूँ|अब्बू बाज़ार गए हैं|सब ठीक हो जाएगा|How was your day?|captions neeche karo|""".replace("\n", "|").split("|"))
def test_talk_is_left_as_it_was_heard(talk):
    """A friend who says that their mother is ill has not asked for memes to be switched off."""
    assert heard.mend(talk) == talk


@pytest.mark.parametrize("text,meant", [
    ("थोड़ी देर सो जाओ", "off"), ("thori der so jao", "off"), ("abhi so jao", "off"), ("go to sleep for a while", "off"), ("تھوڑی دیر چپ ہو جاؤ", "quiet"), ("be quiet for now", "quiet"),
    ("मैं थोड़ी देर सो जाता हूँ", ""), ("thodi der baad post karo", ""), ("main abhi so raha hoon", ""), ("abhi video band karo", ""),
])
def test_for_a_while_is_still_the_same_wish(text, meant):
    assert controls.power(text) == meant


@pytest.mark.parametrize("text", ["stop", "ruk jao", "bas", "bas karo", "ruko ruko", "acha bas yaar", "रुको", "रुक जाओ।", "बस करो।", "رک جاؤ۔", "بس"])
def test_stop_ends_the_talk_in_every_spelling(text):
    assert smalltalk.ends_call(text)


@pytest.mark.parametrize("text", ["bas ek clip banao", "ruk jao kal tak", "sab roko", "bas itna hi batao", "bus kab aati hai", "bas theek hoon", "video rok do", "बस में हूँ"])
def test_an_order_with_stop_in_it_does_not_end_the_talk(text):
    assert not smalltalk.ends_call(text)
