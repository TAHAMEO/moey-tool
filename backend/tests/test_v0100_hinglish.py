"""0.10.0: Hinglish captions write the English words of Hindi speech in English, and leave Hindi words Hindi."""

import pytest

from clipforge.speech import hinglish, loanwords


@pytest.mark.parametrize(("spoken", "shown"), [
    ("सैटेलाइट", "satellite"), ("ऑफिस", "office"), ("बिजनेस", "business"), ("कॉन्फिडेंस", "confidence"), ("ट्रेडिंग", "trading"), ("सीईओ", "CEO"),
    ("अमेरिका", "America"), ("वॉलेट", "wallet"), ("क्रिएटर", "creator"), ("वैक्सीन", "vaccine"), ("टेंपरेचर", "temperature"), ("डायनासोर", "dinosaur"),
])
def test_english_words_are_spelt_in_english(spoken, shown):
    assert hinglish.word(spoken) == shown


def test_words_found_by_their_sound_are_not_on_the_list():
    for spoken, shown in (("सैटेलाइट", "satellite"), ("वैक्सीन", "vaccine"), ("टेंपरेचर", "temperature"), ("ग्रेविटी", "gravity")):
        assert spoken not in loanwords.COMMON and not hinglish.known(spoken)
        assert loanwords.english(spoken) == shown


def test_hindi_words_stay_hindi():
    line = """वह हम आप कौन क्यों कहाँ थोड़ा बुरा बड़ा नया पुराना सुंदर गरीब घर खिड़की दीवार रास्ता पहाड़ नदी समुद्र आसमान तारा चाँद सूरज पानी पेड़ फूल जानवर शेर हाथी घोड़ा बकरी मछली आदमी
        औरत लड़का भाई बहन राजा रानी किसान मालिक चोर लड़ाई प्यार उम्मीद डर मेहनत हार जीत किस्मत दुआ शादी मौत बीमारी दवा दर्द खून आँख कान नाक बाल हाथ पैर पेट कमर कर्ज़ बचत सामान सुबह शाम
        सर्दी बीस तीस सौ सच झूठ अंदर बाहर पास दूर बीच दुनिया कहानी किताब सरकार देश गाँव सड़क सीमा सेना इतिहास काला नीला चीनी दूध चाय मिला लगा डाला काटना"""
    changed = {w: loanwords.english(w) for w in line.split() if loanwords.english(w)}
    assert changed == {}


def test_sentence_and_plurals():
    assert hinglish.text("वैज्ञानिकों ने सैटेलाइट का डेटा देखा।") == "vaigyanikon ne satellite ka data dekha."
    assert hinglish.text("कैमरों टीचरों कंपनियों") == "cameras teachers companies"


def test_f_and_ph():
    assert hinglish.text("काफी सफर माफ") == "kaafi safar maaf"
    assert hinglish.text("फल फूल सफल") == "phal phool safal"


def test_captions_keep_their_times():
    spoken = [{"text": "मेरा", "start": 0.0, "end": 0.3}, {"text": "स्टार्टअप", "start": 0.3, "end": 0.9}]
    assert hinglish.words(spoken) == [{"text": "Mera", "start": 0.0, "end": 0.3}, {"text": "startup", "start": 0.3, "end": 0.9}]


def test_an_odd_word_breaks_nothing():
    for odd in ("", "।", "ॐ", "्", "ड़", "ऴ", "abc", "१२३"):
        hinglish.text(odd)
        loanwords.english(odd)
