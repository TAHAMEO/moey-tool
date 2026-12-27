"""Has somebody finished speaking, or are they only looking for the next word? (0.8.8)

Everybody stops for a moment in the middle of a sentence ("make three shorts and … put memes in them"). A fixed wait is wrong both
ways: short, it cuts people off; long, every answer comes late. So the words decide: after a whole sentence the answer starts at
once, after "and …" it waits. Plain word lists, no model: English, Hindi and Hinglish."""

from __future__ import annotations

import re

#: Nobody ends a sentence with these: more is coming.
_OPEN_EN = frozenset(["and", "or", "but", "because", "so", "if", "when", "while", "then", "that", "which", "who", "the", "a", "an", "my", "your", "his", "her", "our", "their", "this", "these", "those", "to", "for", "from", "with", "without", "of", "in", "on", "at", "by", "into", "about", "as", "than", "is", "are", "was", "were", "be", "been", "am", "i", "i'm", "we", "you", "he", "she", "they", "it's", "there's", "can", "could", "will", "would", "should", "shall", "may", "might", "must", "do", "does", "did", "don't", "doesn't", "have", "has", "had", "want", "wanna", "need", "let", "make", "put", "get", "give", "very", "really", "just", "also", "like", "uh", "um", "umm", "erm", "hmm", "er", "well", "actually", "basically", "maybe", "first", "second", "between", "under", "over", "after", "before", "during", "every", "each", "some", "any", "no", "not", "only", "even"])
_OPEN_HI = frozenset(["और", "या", "लेकिन", "मगर", "पर", "क्योंकि", "कि", "तो", "अगर", "जब", "जो", "जैसे", "जैसा", "ताकि", "फिर", "इसलिए", "बल्कि", "वरना", "का", "की", "के", "को", "से", "में", "ने", "तक", "मेरा", "मेरी", "मेरे", "मुझे", "हमारा", "हमारी", "हमारे", "इस", "उस", "एक", "दो", "तीन", "कोई", "कुछ", "वो", "वह", "ये", "यह", "बहुत", "थोड़ा", "ज़रा", "सिर्फ़", "सिर्फ", "बस", "मतलब", "यानी", "अच्छा", "उसको", "इसको", "उसका", "इसका", "aur", "ya", "lekin", "magar", "par", "kyunki", "kyuki", "ki", "ke", "ka", "ko", "se", "mein", "mai", "ne", "tak", "to", "agar", "jab", "jo", "jaise", "taake", "phir", "fir", "isliye", "balke", "warna", "mera", "meri", "mere", "mujhe", "humara", "is", "us", "ek", "koi", "kuch", "wo", "woh", "ye", "yeh", "bahut", "thoda", "zara", "sirf", "matlab", "yani"])
#: "agar video lambi ho" waits for its "to …"
_IF = re.compile(r"^\W*(if|when|because|agar|jab|kyunki|अगर|जब|क्योंकि)(?=\W)(?!.*(\bthen\b|,|\bto\b|\btoh\b|(?<![\u0900-\u097f])तो(?![\u0900-\u097f])))", re.IGNORECASE)
#: said in full by themselves, though they end in a word from above
_WHOLE = re.compile(
    r"\W*(what (is|are) (this|that|it|these|those)|who (are|is) (you|this|that|it|he|she)|how are you|(is|was) (it|that|this) (on|in|over)|(turn|switch) (it|that|this|them|everything) (on|off)|go on|come on|"
    r"(tell|show|help|call|hear|wake) me|(what|how) about (it|that|this|me)|(yes|no|okay|ok|hi|hello|hey|bye|thanks|thank you|stop|wait)|what (can|do|should|could) (you|i|we) do|i (do|did|can|will|don't|can't|won't)|"
    r"(अच्छा|बस|ठीक है|हाँ|नहीं|जी)|(achha?|bas|theek hai|haan?|nahi|ji)|(और|aur) (बताओ|सुनाओ|batao|sunao)|.*(कौन|क्या|कहाँ|कब|कैसे|क्यों) (हो|है|हैं|था|थी))\W*", re.IGNORECASE)
#: a sentence that is an order or a question in itself
_ENDS = re.compile(r"(?<![\w\u0900-\u097f])(हो|है|हैं|हूँ|था|थी|थे|करो|दो|लो|कीजिए|दीजिए|बनाओ|हटाओ|लगाओ|खोलो|बताओ|सुनाओ|दिखाओ|भेजो|रोको|जाओ|चाहिए|क्या|गया|गई|गए|सकते|सकता|सकती|रहा|रही|रहे|करना|होगा|होगी|लगेंगे|लगेगा|"
                   r"ho|hai|hain|hun|hoon|tha|thi|karo|do|lo|kijiye|dijiye|banao|hatao|lagao|kholo|batao|sunao|dikhao|bhejo|roko|jao|chahiye|kya|gaya|gayi|karna|hoga|lagega|"
                   r"please|now|today|tomorrow|tonight|again|thanks|bye|off|instagram|youtube|tiktok|facebook|whatsapp)\W*$", re.IGNORECASE)


def finished(text: str) -> str:
    """"yes": a whole sentence, answer now. "no": it goes on, wait. "maybe": anything else."""
    text = (text or "").strip()
    words = re.findall(r"[\w'\u0900-\u097f]+", text.lower())
    if not words:
        return "maybe"
    if text.endswith(("...", "…", ",", "-", "–")):
        return "no"
    if _WHOLE.fullmatch(text):
        return "yes"
    last = words[-1]
    if _IF.search(text):
        return "no"
    asked = text.endswith(("?", "؟"))
    hindi = bool(re.search(r"[\u0900-\u097f]", text))
    if last in (_OPEN_HI if hindi else _OPEN_EN) or not hindi and last in _OPEN_HI and any(w in _OPEN_HI or w in ("hai", "karo", "video", "clip", "shorts") for w in words[:-1]) and last not in ("to", "is", "us", "par"):
        # "क्लिप दो": "give" or "two"; "what is it on?" is a question the ears marked as one
        return "yes" if hindi and last == "दो" and len(words) > 2 else "maybe" if asked else "no"
    if _ENDS.search(text) or asked:
        return "yes"
    return "yes" if text.endswith((".", "!", "।")) and len(words) >= 3 else "maybe"
