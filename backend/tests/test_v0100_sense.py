"""0.10.0: a clip has to make sense to somebody who hasn't heard the rest."""

import pytest

from clipforge.media import sense


def _judge(*texts, i=0, j=None, **kw):
    made = sense.lines(texts)
    return sense.judge(made, i, len(texts) - 1 if j is None else j, **kw)


@pytest.mark.parametrize("text", [
    "And how is that design going to work for them?", "He told me to leave the room.", "Those two things changed the company.",
    "As I said before, the price went up.", "Yeah, exactly.", "Because of that we lost the client.", "So why is that?",
    "जैसा कि मैंने बताया, यह ज़रूरी है।", "Jaisa maine kaha, wahi baat hai."])
def test_a_start_that_points_back_is_seen(text):
    assert sense.line(text).leans >= 0.6


@pytest.mark.parametrize("text", [
    "Most people think that money makes you happy.", "When I was nineteen I lost everything I owned.",
    "Why do companies still ask for a resume?", "My father told me he would never come back.", "You should never sign a contract on a Friday."])
def test_a_start_that_stands_alone_is_left_in_peace(text):
    assert sense.line(text).leans <= 0.3


@pytest.mark.parametrize("text", ["I think about it in, like, two or three categories.", "And then I went to the", "For example, take a look at Google.",
                                  "What would you do then?", "The thing it gives me."])
def test_an_unfinished_end_is_seen(text):
    assert sense.line(text).hangs >= 0.6


@pytest.mark.parametrize("text", ["How are you doing? Thanks for having me.", "Please like and subscribe.", "Where can folks learn more about your work?",
                                  "Use the code SAVE for ten percent off.", "Aaj ke episode mein aapka swagat hai."])
def test_greetings_and_adverts_are_no_clip(text):
    assert sense.line(text).house


def test_a_whole_story_beats_a_piece_of_one():
    whole = _judge("When I was nineteen I lost all my money in one night.", "I had borrowed ten thousand dollars from my brother.",
                   "He never asked me for a single dollar back.", "That's why I never gamble again.")
    piece = _judge("He never asked for it back.", "And so that was how those things went.", "I also think there are three reasons.")
    assert whole.sense > 0.75 > 0.5 > piece.sense and whole.interest > piece.interest  # noqa: PLR0133
    assert "It tells a story" in whole.reasons()


def test_the_talk_going_on_after_the_end_counts_against_it():
    talk = ("Nobody talks about how lonely success is.", "I worked every day for ten years.", "It cost me my marriage.", "And because of that my kids stopped calling.")
    assert _judge(*talk, j=2).end < _judge(*talk[:3], "What did you do then?", j=2).end


def test_a_sentence_without_its_capital_is_the_rest_of_another_one():
    talk = ["This is one.", "Here is two.", "Then comes three.", "The fourth follows.", "Five is here.", "experimentation in production is hard."]
    assert sense.lines(talk)[5].leans >= 0.6
    assert sense.lines([t.lower() for t in talk])[5].leans < 0.6  # a transcript without capitals says nothing about it
