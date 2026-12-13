"""Words and phrases the clip finder looks for, per spoken language (0.8).

The clip finder judges a sentence by its words: does it open with a hook ("Why…", "The biggest
mistake…"), is it a call to subscribe, a move to the next topic, filler, a reference back to something
said earlier? 0.7 knew these only in English, so an Urdu talk had no hooks, no calls to action and no
fillers, and its function words ("ہے", "کے") counted as content. Here each language has its own lists:
English, Urdu (Nastaliq script), Hindi (Devanagari) and Roman Urdu/Hindi (Urdu or Hindi written in Latin
letters, as in most comments and many captions). Speech that mixes in English words (common in Urdu
and Hindi talks) also matches the English lists.

:func:`for_sentence` picks the lists for one sentence from the transcript's language and the
sentence's own script, so a mixed transcript is judged line by line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from . import textutils as tu


@dataclass(frozen=True)
class Markers:
    code: str
    stopwords: frozenset[str]
    fillers: frozenset[str]
    start_fillers: frozenset[str]
    discourse: frozenset[str]
    dangling_start: frozenset[str]
    hook_words: frozenset[str]
    emotion: dict[str, float] = field(hash=False)
    hook_openers: re.Pattern = field(hash=False)
    info_markers: re.Pattern = field(hash=False)
    conclusion_markers: re.Pattern = field(hash=False)
    cta: re.Pattern = field(hash=False)
    transition: re.Pattern = field(hash=False)
    callback: re.Pattern = field(hash=False)
    numbers: re.Pattern = field(hash=False)
    #: 0.8 (the rubric in eval/clips/RUBRIC.md): the start of a story ("When I was 19…"), a hook; words that
    #: need the screen ("as you can see", "click on"), which a Short can't show; housekeeping (greetings,
    #: "my name is", "does that answer your question?"), which is never a Short.
    story: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)
    screen: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)
    housekeeping: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)
    #: 0.8 prompt clipping (media/clip_prompt.py), what kind of moment a sentence belongs to: a joke or
    #: laughter; telling what happened (past tense: "I said", "we went", "تھا"); advice ("you should",
    #: "make sure", "چاہیے"); an opinion ("I think", "the problem is"); a fact (percent, research, crore).
    humor: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)
    narrative: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)
    advice: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)
    opinion: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)
    fact: re.Pattern = field(default=re.compile(r"(?!x)x"), hash=False)


_EN_STORY = re.compile(
    r"\b(when i was|i remember|i'?ll never forget|years ago|one day|the other day|let me tell you (a|about)|"
    r"i'?ll tell you (a|about)|i'?ll give you an example|let me give you an example|here'?s (a|the) story|"
    r"the story (is|goes|of)|true story|a friend of mine|growing up|i used to|"
    r"my (dad|mom|father|mother|wife|husband|son|daughter|grandmother|grandfather|grandma|grandpa|brother|sister|boss) "
    r"(once|used to|told|said|was)|i (once|actually) (had|was|got|met|saw|went))\b", re.IGNORECASE)
_EN_SCREEN = re.compile(
    r"\b(as you can see|you can see (here|this|it)|on (the|your|my) screen|(this|the next|the previous|that) slide|"
    r"click(ing|ed)? (on|the|here)|double[- ]click|drop[- ]?down|(this|the) (button|icon|tab|toolbar)|"
    r"you can (also )?(select|choose|drag|type in)|go ahead and (click|select|open)|let me show you|"
    r"i'?m going to (click|select|type|open|drag)|right here|over here|in this (graph|chart|diagram|picture|table)|"
    # Software walkthroughs ("you can also change the style", "you have the option to sort") and boards
    # ("down here on this third line I wrote"): they only make sense while watching.
    r"you (can|could) (also )?(change|set|sort|add|filter|adjust|edit|rename|toggle|enable|disable|switch|"
    r"pick|resize|expand|collapse)|you have the option to|"
    r"(this|the|that) (tile|dashboard|menu|panel|window|field|column|checkbox|sidebar|cell|dialog|tab|widget)s?|"
    r"(down|up) here|on (the|this) board|i (just )?(wrote|drew)|i'?ve (written|drawn)|"
    r"(this|that) (line|equation|term|vector|arrow|curve|formula|expression|figure|diagram))\b",
    re.IGNORECASE)
_EN_HOUSEKEEPING = re.compile(
    r"\b(hello (everyone|everybody|guys)|hi (everyone|everybody|guys)|welcome (back|to|everyone)|my name is|"
    r"thank(s| you)( very much| so much)? for (having|joining|watching|coming|being here|tuning in)|"
    r"good (morning|afternoon|evening),? (everyone|everybody|ladies)|ladies and gentlemen|(does|did) that (help|answer)|"
    r"next question|any (other |more |further )?questions|(we'?re|we are) (out of|running out of|short on) time|"
    r"let'?s take (a|one more|another|the next) question|before we (begin|start|get started)|without further ado|"
    r"(can|could) you hear me|let'?s get started)\b", re.IGNORECASE)

_EN_HUMOR = re.compile(
    r"(\[(laughter|laughs|laughing)\]|\((laughter|laughs|laughing)\)|\b(funny|hilarious|joke|jokes|joking|kidding|"
    r"laugh|laughed|laughing|haha|hahaha|lol|ridiculous|absurd|embarrassing|awkward)\b)", re.IGNORECASE)
_EN_NARRATIVE = re.compile(
    r"\b((i|we|he|she|they|my \w+) (was|were|had|went|said|told|asked|saw|got|came|thought|decided|started|"
    r"tried|called|walked|found|realized|realised|ended up|looked)|and then|so then|then (he|she|they|i|we)|"
    r"suddenly|all of a sudden|that (day|night|morning|evening|moment|year)|the next (day|morning|week)|"
    r"years later|at the time|back then)\b", re.IGNORECASE)
_EN_ADVICE = re.compile(
    r"\b(you (should|shouldn'?t|need to|have to|must|ought to|want to|don'?t need to|don'?t have to|can still|"
    r"(have|'ve|got) got to|gotta)|make sure|try to|don'?t ever|never ever|remember to|the key (is|to)|my advice|"
    r"the trick (is|to)|the secret (is|to)|step (one|two|1|2)|the first step|here'?s (how|what you)|how to|"
    r"if you want to|start by|stop (doing|trying)|do this|avoid|the best way to|i (would |'d )?(strongly )?recommend|"
    r"i (always )?tell (people|them|my|everyone)|what you (want|need|have) to do|"
    r"(is|are) (really |very |so |super )?important|the (biggest|most important|best|first|last) (thing|things|tip|lesson)s?)\b"
    r"|^(so |and |but |just |now )?(be|stop|start|try|keep|make|take|find|ask|focus|think about|remember|avoid|"
    r"don'?t|never|always|let go|learn|practice|write down)\b", re.IGNORECASE)
_EN_OPINION = re.compile(
    r"\b(i (really )?(think|believe|feel|reckon|guess)|in my (opinion|view|experience)|honestly|frankly|"
    r"the (problem|truth|thing|issue) (is|with)|i (don'?t|do not) (think|believe|agree)|i disagree|"
    r"overrated|underrated|unpopular|nonsense|ridiculous|wrong|myth|i hate|i love)\b", re.IGNORECASE)
_EN_FACT = re.compile(
    r"(%|\b(percent|per cent|percentage|study|studies|research|researchers|data|statistic|statistics|survey|"
    r"scientists|evidence|million|billion|trillion|average|doubled|tripled|times more|times less|"
    r"according to)\b)", re.IGNORECASE)


ENGLISH = Markers(
    code="en", stopwords=frozenset(tu.STOPWORDS), fillers=frozenset(tu.FILLERS), start_fillers=frozenset(tu.START_FILLERS),
    discourse=frozenset(tu.DISCOURSE), dangling_start=frozenset(tu.DANGLING_START), hook_words=frozenset(tu.HOOK_WORDS),
    emotion=dict(tu.EMOTION), hook_openers=tu.HOOK_OPENERS, info_markers=tu.INFO_MARKERS,
    conclusion_markers=tu.CONCLUSION_MARKERS, cta=tu.CTA_RE, transition=tu.TRANSITION_RE, callback=tu.CALLBACK_RE,
    numbers=tu.NUMBER_RE, story=_EN_STORY, screen=_EN_SCREEN, housekeeping=_EN_HOUSEKEEPING,
    humor=_EN_HUMOR, narrative=_EN_NARRATIVE, advice=_EN_ADVICE, opinion=_EN_OPINION, fact=_EN_FACT,
)

# Word boundaries for scripts where \b is unreliable (Urdu joins and spaces letters its own way):
# a phrase must start at the beginning of the text or after a space or punctuation, and end before one.
_B = r"(?:^|(?<=[\s\"'“”«»(\[،,.!?؟۔।:;-]))"
_E = r"(?=$|[\s\"'“”«»)\]،,.!?؟۔।:;-])"


def _phrases(items: str, *, start: bool = False) -> re.Pattern:
    """A pattern for whitespace-separated phrase alternatives ("a b|c d"), matched as whole words."""
    alts = "|".join(re.escape(p.strip()).replace(r"\ ", r"\s+") for p in items.split("|") if p.strip())
    return re.compile(("^" if start else _B) + f"(?:{alts})" + _E, re.IGNORECASE)


def _set(words: str) -> frozenset[str]:
    return frozenset(w for w in words.split() if w)


# ----------------------------------------------------------------------------------------- Urdu
_UR_STOP = _set("""
ہے ہیں تھا تھی تھے تھیں ہو ہوں ہوا ہوئی ہوئے ہوگا ہوگی ہوں گے کا کی کے کو سے میں نے پر اور یا بھی تو یہ وہ
اس ان اسے انہیں انہوں ایک کر کرنا کرتے کرتی کرتا کریں کیا کیے کئے گیا گئی گئے رہا رہی رہے جو جس جن جب
تک ہی نہ نہیں کہ کچھ سب اپنے اپنی اپنا آپ ہم مجھے ہمیں ہمارے ہماری ہمارا تم تمہیں میرے میری میرا اگر لیکن
مگر بہت والا والی والے ساتھ لیے لئے بعد پہلے اب یہاں وہاں کیوں کیسے کون کب ہر بس جی ہاں جاتا جاتی جاتے
سکتا سکتی سکتے دیا دی دیں دے دینا چاہیے ہوتا ہوتی ہوتے لگ لگا لگی لگے جیسے ایسے ویسے بارے کسی کوئی کوئ
ابھی پھر تب یوں اندر باہر اوپر نیچے طرح وغیرہ رکھ رکھا رکھی رکھے لے لیا لی لیں سکیں پاس جا جائے جائیں
""")
_UR_FILLERS = _set("مطلب یعنی اچھا بس ہاں نا ویسے دیکھیں سمجھے جی ام اں ہمم")
_UR_START_FILLERS = _set("مطلب یعنی اچھا ہاں بس ویسے ام اں ہمم")
_UR_DISCOURSE = _set("تو اور لیکن مگر اب اچھا دیکھیں سنیں چلیں ہاں بس جی ویسے پھر")
_UR_DANGLING = _set("یہ وہ اس ان اسی انہی پھر کیونکہ جو جس جن بھی اسلیے انہوں انہیں اسے")
_UR_HOOK_WORDS = _set("""
راز غلطی غلطیاں سب کبھی ہمیشہ سچ حقیقت کیوں کیسے آسان فوری مفت خطرناک حیران حیرت پہلا پہلی آخری صرف واحد اصل
سب سے بڑی بڑا اہم ضروری کامیابی ناکامی خبردار
""")
_UR_EMOTION = {
    "زبردست": 0.8, "کمال": 0.8, "شاندار": 0.7, "حیرت": 0.8, "حیران": 0.8, "خوفناک": 0.8, "ڈر": 0.6, "خوف": 0.7,
    "غصہ": 0.7, "خوش": 0.5, "خوشی": 0.6, "دکھ": 0.6, "افسوس": 0.6, "رونا": 0.7, "روئے": 0.7, "پیار": 0.6,
    "محبت": 0.6, "نفرت": 0.8, "مزہ": 0.6, "مزے": 0.6, "بہترین": 0.6, "بدترین": 0.8, "دردناک": 0.8, "درد": 0.6,
    "تکلیف": 0.6, "پریشان": 0.6, "پریشانی": 0.6, "شرم": 0.6, "فخر": 0.6, "ناکام": 0.6, "ناممکن": 0.7, "واہ": 0.8,
    "افسوسناک": 0.7, "خطرناک": 0.7, "خوبصورت": 0.6, "عجیب": 0.6, "مشکل": 0.4, "قربانی": 0.6, "موت": 0.7,
}
_UR_HOOK_OPENERS = _phrases(
    "کیا آپ|کیا آپ جانتے|کیا آپ کو معلوم|کیا آپ کو پتا|آج میں|آج ہم|آج آپ|سب سے بڑی|سب سے بڑا|سب سے اہم|سب سے زیادہ|"
    "اس کی وجہ|یہی وجہ|کیوں|کیسے|اگر آپ|کبھی بھی|کوئی نہیں|زیادہ تر لوگ|اکثر لوگ|سوچیں|تصور کریں|میں نے|ایک بار|"
    "ایک دفعہ|یاد رکھیں|سچ یہ ہے|حقیقت یہ ہے|راز|غلطی|خبردار|میرے ساتھ|آپ نے کبھی", start=True)
_UR_INFO = _phrases("کیونکہ|وجہ|مطلب یہ|یعنی|طریقہ|قدم|پہلا|دوسرا|تیسرا|مثال|مثلاً|اصول|حکمت عملی|فیصد|تحقیق|نتیجہ|"
                    "نتائج|تاکہ|بجائے|فائدہ|نقصان|ٹپ|طریقے")
_UR_CONCLUSION = _phrases("اسی لیے|اسی لئے|اس لیے|اس لئے|یہی وجہ|خلاصہ|آخر میں|یاد رکھیں|سب سے اہم بات|نتیجہ یہ|بات یہ ہے|"
                          "تو یہ تھا|یہی ہے")
_UR_CTA = _phrases("سبسکرائب|سبسکرائیب|سبسکراب|لائک|شیئر|شئیر|کمنٹ|کمینٹ|بیل آئیکن|بیل آئکن|گھنٹی|چینل کو|ڈسکرپشن|"
                   "ڈسکریپشن|فالو|لنک")
_UR_TRANSITION = _phrases("اب بات کرتے ہیں|آگے چلتے ہیں|اب آتے ہیں|دوسری بات|ایک اور بات|اب دیکھتے ہیں|اگلی بات|"
                          "اگلا پوائنٹ|اب چلتے ہیں")
_UR_CALLBACK = _phrases("جیسا کہ میں نے کہا|جیسا میں نے کہا|جیسے میں نے بتایا|جیسا کہ میں نے بتایا|پہلے بتایا|وہی بات|"
                        "جیسا کہ ہم نے دیکھا")
_UR_STORY = _phrases("جب میں|مجھے یاد ہے|مجھے یاد ہے کہ|کئی سال پہلے|سال پہلے|ایک دن|ایک دفعہ کا ذکر|ایک واقعہ|واقعہ سناتا|"
                     "قصہ|کہانی|میں آپ کو بتاتا ہوں|میرے ایک دوست|میرے والد|میری والدہ|میرے ابو|میری امی|بچپن میں")
_UR_SCREEN = _phrases("آپ دیکھ رہے ہیں|آپ کے سامنے|اسکرین|سکرین|کلک|یہاں پر|اس آپشن|آپشن|سلیکٹ|ٹائپ کریں|شیٹ کے|"
                      "اس بٹن|بٹن پر|ڈراپ ڈاؤن")
_UR_HOUSEKEEPING = _phrases("السلام علیکم|اسلام علیکم|السلام و علیکم|میرا نام|میں ہوں|خوش آمدید|آج کی ویڈیو|اس ویڈیو میں|"
                            "ویڈیو کو آخر تک|آخر تک دیکھیں|شکریہ")
_UR_HUMOR = _phrases("مذاق|مزاح|مزاحیہ|لطیفہ|لطیفے|ہنسی|ہنس|ہنسے|ہنسنا|قہقہہ|ہاہاہا|ہاہا|مزے کی بات|عجیب|شرمندہ")
_UR_NARRATIVE = _phrases("تھا|تھی|تھے|گیا|گئی|گئے|کہا|بولا|بولی|پوچھا|دیکھا|سوچا|آیا|آئی|ملا|ملی|پھر|اچانک|"
                         "اس دن|اس رات|اگلے دن|کچھ دن بعد|سال بعد|اس وقت")
_UR_ADVICE = _phrases("چاہیے|چاہئے|کریں|کیجیے|کیجئے|کرو|مت|کبھی نہ|ہمیشہ|یاد رکھیں|یاد رکھو|کوشش کریں|"
                      "میرا مشورہ|مشورہ|طریقہ یہ|سب سے بہتر|پہلا قدم|اگر آپ چاہتے|بچیں|بچو")
_UR_OPINION = _phrases("میرے خیال میں|میرے خیال سے|میری رائے|میں سمجھتا|میں سمجھتی|میں نہیں سمجھتا|میرا ماننا|"
                       "سچ یہ|حقیقت یہ|مسئلہ یہ|غلط|بکواس|مجھے لگتا")
_UR_FACT = _phrases("فیصد|تحقیق|ریسرچ|سروے|اعداد|ڈیٹا|لاکھ|کروڑ|ارب|اوسط|دوگنا|گنا|سائنسدان|مطالعہ|کے مطابق")
_UR_NUMBERS = re.compile(_B + r"(?:[۰-۹0-9]+|ایک|دو|تین|چار|پانچ|چھ|سات|آٹھ|نو|دس|سو|ہزار|لاکھ|کروڑ|ارب|فیصد)" + _E)

# ---------------------------------------------------------------------------------------- Hindi
_HI_STOP = _set("""
है हैं था थी थे थीं हो हूँ हूं हुआ हुई हुए होगा होगी का की के को से में ने पर और या भी तो यह ये वह वो इस उस
इन उन इसे उसे उन्हें उन्होंने एक कर करना करते करती करता करें किया किए गया गई गए रहा रही रहे जो जिस जिन जब
तक ही न नहीं कि कुछ सब अपने अपनी अपना आप हम मैं मुझे हमें हमारे हमारी हमारा तुम मेरे मेरी मेरा अगर लेकिन
मगर बहुत वाला वाली वाले साथ लिए बाद पहले अब यहाँ यहां वहाँ वहां क्यों कैसे क्या कौन कब हर बस जी हाँ हां
जाता जाती जाते सकता सकती सकते दिया दी दें दे देना चाहिए होता होती होते लग लगा लगी लगे जैसे ऐसे वैसे बारे
किसी कोई अभी फिर तब यूं अंदर बाहर ऊपर नीचे तरह वगैरह रख रखा ले लिया ली लें पास जा जाए जाएं
""")
_HI_FILLERS = _set("मतलब यानी यानि अच्छा बस हाँ हां ना वैसे देखिए देखो समझे जी अं हम्म")
_HI_START_FILLERS = _set("मतलब यानी यानि अच्छा हाँ हां बस वैसे अं हम्म")
_HI_DISCOURSE = _set("तो और लेकिन मगर अब अच्छा देखिए सुनिए चलिए हाँ हां बस जी वैसे फिर")
_HI_DANGLING = _set("यह ये वह वो इस उस इन उन इसी उसी फिर क्योंकि जो जिस जिन भी इसलिए उन्होंने उन्हें इसे उसे")
_HI_HOOK_WORDS = _set("राज़ राज गलती ग़लती सबसे कभी हमेशा सच सच्चाई क्यों कैसे आसान तुरंत मुफ्त मुफ़्त खतरनाक हैरान पहला पहली "
                      "आखिरी आख़िरी सिर्फ़ सिर्फ असली बड़ी बड़ा ज़रूरी जरूरी कामयाबी नाकामी सावधान")
_HI_EMOTION = {
    "ज़बरदस्त": 0.8, "जबरदस्त": 0.8, "कमाल": 0.8, "शानदार": 0.7, "हैरान": 0.8, "हैरानी": 0.8, "डरावना": 0.8,
    "डर": 0.6, "गुस्सा": 0.7, "खुश": 0.5, "खुशी": 0.6, "दुख": 0.6, "अफ़सोस": 0.6, "अफसोस": 0.6, "रोना": 0.7,
    "प्यार": 0.6, "मोहब्बत": 0.6, "नफ़रत": 0.8, "नफरत": 0.8, "मज़ा": 0.6, "मजा": 0.6, "बेहतरीन": 0.6,
    "बदतरीन": 0.8, "दर्दनाक": 0.8, "दर्द": 0.6, "तकलीफ": 0.6, "परेशान": 0.6, "शर्म": 0.6, "गर्व": 0.6,
    "नाकाम": 0.6, "नामुमकिन": 0.7, "असंभव": 0.7, "वाह": 0.8, "खतरनाक": 0.7, "खूबसूरत": 0.6, "अजीब": 0.6,
    "मौत": 0.7,
}
_HI_HOOK_OPENERS = _phrases(
    "क्या आप|क्या आप जानते|क्या आपको पता|आज मैं|आज हम|आज आप|सबसे बड़ी|सबसे बड़ा|सबसे ज़रूरी|सबसे जरूरी|सबसे ज़्यादा|"
    "इसकी वजह|यही वजह|क्यों|कैसे|अगर आप|कभी भी|कोई नहीं|ज़्यादातर लोग|ज्यादातर लोग|अक्सर लोग|सोचिए|कल्पना कीजिए|"
    "मैंने|एक बार|याद रखिए|सच यह है|सच ये है|राज़|गलती|सावधान|मेरे साथ|आपने कभी", start=True)
_HI_INFO = _phrases("क्योंकि|वजह|मतलब यह|यानी|तरीका|तरीके|कदम|पहला|दूसरा|तीसरा|उदाहरण|मिसाल|नियम|रणनीति|प्रतिशत|फ़ीसदी|"
                    "फीसदी|रिसर्च|शोध|नतीजा|नतीजे|ताकि|बजाय|फ़ायदा|फायदा|नुकसान|टिप")
_HI_CONCLUSION = _phrases("इसीलिए|इसलिए|यही वजह|सारांश|आखिर में|आख़िर में|याद रखिए|सबसे ज़रूरी बात|सबसे जरूरी बात|"
                          "नतीजा यह|बात यह है|तो यह था|यही है")
_HI_CTA = _phrases("सब्सक्राइब|लाइक|शेयर|कमेंट|बेल आइकन|घंटी|चैनल को|डिस्क्रिप्शन|फॉलो|लिंक")
_HI_TRANSITION = _phrases("अब बात करते हैं|आगे चलते हैं|अब आते हैं|दूसरी बात|एक और बात|अब देखते हैं|अगली बात|"
                          "अगला पॉइंट|अब चलते हैं")
_HI_CALLBACK = _phrases("जैसा कि मैंने कहा|जैसा मैंने कहा|जैसे मैंने बताया|जैसा कि मैंने बताया|पहले बताया|वही बात|"
                        "जैसा कि हमने देखा")
_HI_STORY = _phrases("जब मैं|मुझे याद है|कई साल पहले|साल पहले|एक दिन|एक बार की बात|एक किस्सा|किस्सा|कहानी|"
                     "मैं आपको बताता हूँ|मेरे एक दोस्त|मेरे पिता|मेरी माँ|मेरे पापा|मेरी मम्मी|बचपन में")
_HI_SCREEN = _phrases("आप देख रहे हैं|आपके सामने|स्क्रीन|क्लिक|यहाँ पर|यहां पर|ऑप्शन|सेलेक्ट|टाइप करें|इस बटन|बटन पर|ड्रॉप डाउन")
_HI_HOUSEKEEPING = _phrases("नमस्ते|नमस्कार|मेरा नाम|स्वागत|आज की वीडियो|इस वीडियो में|वीडियो को अंत तक|धन्यवाद")
_HI_HUMOR = _phrases("मज़ाक|मजाक|हँसी|हंसी|हँस|हंस|चुटकुला|चुटकुले|ठहाका|हाहाहा|हाहा|मज़े की बात|मजे की बात|अजीब|शर्मिंदा")
_HI_NARRATIVE = _phrases("था|थी|थे|गया|गई|गए|कहा|बोला|बोली|पूछा|देखा|सोचा|आया|आई|मिला|मिली|फिर|अचानक|"
                         "उस दिन|उस रात|अगले दिन|कुछ दिन बाद|साल बाद|उस वक्त|उस समय")
_HI_ADVICE = _phrases("चाहिए|करें|कीजिए|कीजिये|करो|मत|कभी न|हमेशा|याद रखें|याद रखिए|याद रखो|कोशिश करें|"
                      "मेरी सलाह|सलाह|तरीका यह|सबसे अच्छा|पहला कदम|अगर आप चाहते|बचें|बचो")
_HI_OPINION = _phrases("मेरे ख्याल से|मेरे ख़याल से|मेरी राय|मैं समझता|मैं समझती|मैं नहीं मानता|मेरा मानना|"
                       "सच यह|सच्चाई यह|हकीकत यह|समस्या यह|गलत|ग़लत|बकवास|मुझे लगता")
_HI_FACT = _phrases("प्रतिशत|फ़ीसदी|फीसदी|शोध|रिसर्च|सर्वे|आंकड़े|आँकड़े|डेटा|लाख|करोड़|अरब|औसत|दोगुना|गुना|वैज्ञानिक|अध्ययन|के मुताबिक|के अनुसार")
_HI_NUMBERS = re.compile(_B + r"(?:[०-९0-9]+|एक|दो|तीन|चार|पांच|पाँच|छह|सात|आठ|नौ|दस|सौ|हज़ार|हजार|लाख|करोड़|अरब|"
                         r"प्रतिशत)" + _E)

# ------------------------------------------------------------------- Roman Urdu / Roman Hindi
_RO_STOP = _set("""
hai hain hy hn tha thi thay thy ho hoon hun hua hui huay huye hoga hogi ka ki ke ko se mein mai main ne par pe
aur ya bhi to toh yeh ye woh wo is us in un isay usay unhein unhon ek kar karna karte karti karta karein kiya
kiye gaya gayi gaye raha rahi rahe jo jis jin jab tak hi na nahi nahin nai ke kuch kuchh sab apne apni apna
aap ap hum mujhe humein hamare hamari hamara tum mere meri mera agar lekin magar bahut bohat bohot wala wali
wale sath saath liye liyay baad pehle ab yahan wahan kyun kyon kaise kese kya kaun kon kab har bas ji haan
han jata jati jate sakta sakti sakte diya di dein de dena chahiye hota hoti hote lag laga lagi lage jaise
aise waise baray bare kisi koi abhi phir tab andar bahar upar neeche tarah wagaira rakh rakha le liya li lein
paas ja jaye jayen
""")
_RO_FILLERS = _set("matlab yaani yani acha achha accha bas haan han na waise dekhein dekho dekhiye samjhe yaar yar ji")
_RO_START_FILLERS = _set("matlab yaani yani acha achha accha haan han bas waise yaar yar")
_RO_DISCOURSE = _set("to toh aur lekin magar ab acha achha accha dekhein dekho dekhiye suno suniye chalein chalo "
                     "haan han bas ji waise phir")
_RO_DANGLING = _set("yeh ye woh wo is us in un isi usi phir kyunke kyunki kyonki jo jis jin bhi isliye islie "
                    "unhon unhein isay usay")
_RO_HOOK_WORDS = _set("raaz raz ghalti galti sabse kabhi hamesha sach haqeeqat kyun kyon kaise asaan aasan foran "
                      "muft khatarnak hairan pehla pehli aakhri akhri sirf asal asli bari bara zaroori zaruri "
                      "kamyabi nakami khabardar")
_RO_EMOTION = {
    "zabardast": 0.8, "kamaal": 0.8, "kamal": 0.8, "shandaar": 0.7, "shandar": 0.7, "hairan": 0.8, "hairat": 0.8,
    "khaufnak": 0.8, "dar": 0.5, "khauf": 0.7, "gussa": 0.7, "ghussa": 0.7, "khush": 0.5, "khushi": 0.6, "dukh": 0.6,
    "afsos": 0.6, "rona": 0.7, "pyar": 0.6, "pyaar": 0.6, "mohabbat": 0.6, "nafrat": 0.8, "maza": 0.6, "mazay": 0.6,
    "behtareen": 0.6, "badtareen": 0.8, "dardnak": 0.8, "dard": 0.6, "takleef": 0.6, "pareshan": 0.6, "sharam": 0.6,
    "fakhr": 0.6, "nakam": 0.6, "namumkin": 0.7, "wah": 0.8, "waah": 0.8, "khatarnak": 0.7, "khoobsurat": 0.6,
    "ajeeb": 0.6, "maut": 0.7,
}
_RO_HOOK_OPENERS = _phrases(
    "kya aap|kya ap|kya aapko pata|kya apko pata|kya aap jante|aaj main|aaj mai|aaj hum|aaj aap|sab se bari|"
    "sab se bara|sabse bari|sabse bara|sab se zaroori|sab se zyada|is ki wajah|iski wajah|yehi wajah|yahi wajah|"
    "kyun|kyon|kaise|agar aap|agar ap|kabhi bhi|koi nahi|zyada tar log|zyadatar log|aksar log|sochiye|socho|"
    "maine|main ne|ek baar|ek dafa|yaad rakhein|yaad rakhiye|sach yeh hai|sach ye hai|haqeeqat yeh hai|raaz|"
    "ghalti|galti|khabardar|mere sath|mere saath|aap ne kabhi|apne kabhi", start=True)
_RO_INFO = _phrases("kyunke|kyunki|kyonki|wajah|matlab yeh|yaani|tareeqa|tarika|tareeqe|qadam|kadam|pehla|doosra|"
                    "dusra|teesra|tisra|misal|misaal|maslan|usool|hikmat e amli|feesad|fisad|research|tehqeeq|"
                    "nateeja|natija|nataij|taake|taki|bajaye|faida|fayda|nuqsan|nuksan|tip")
_RO_CONCLUSION = _phrases("isi liye|isliye|islie|is liye|yehi wajah|yahi wajah|khulasa|aakhir mein|akhir mein|"
                          "yaad rakhein|yaad rakhiye|sab se zaroori baat|nateeja yeh|baat yeh hai|to yeh tha|yehi hai")
_RO_CTA = _phrases("subscribe|like|share|comment|bell icon|ghanti|channel ko|description|follow|link")
_RO_TRANSITION = _phrases("ab baat karte hain|aage chalte hain|ab aate hain|doosri baat|dusri baat|ek aur baat|"
                          "ab dekhte hain|agli baat|agla point|ab chalte hain")
_RO_CALLBACK = _phrases("jaisa ke maine kaha|jaisa ki maine kaha|jaise maine kaha|jaise maine bataya|"
                        "jaisa ke maine bataya|pehle bataya|wohi baat|wahi baat|jaisa ke humne dekha")
_RO_STORY = _phrases("jab main|jab mai|mujhe yaad hai|kai saal pehle|saal pehle|ek din|ek dafa ka zikr|ek waqia|"
                     "waqia|qissa|kissa|kahani|main aap ko batata hoon|mere ek dost|mere walid|meri walida|mere abbu|"
                     "meri ammi|bachpan mein")
_RO_SCREEN = _phrases("aap dekh rahe hain|ap dekh rahe hain|aap ke samne|screen|click|yahan par|yahan pe|option|"
                      "select karein|type karein|is button|button par|drop down")
_RO_HOUSEKEEPING = _phrases("assalam o alaikum|assalamualaikum|asalam o alaikum|salam alaikum|mera naam|khush aamdeed|"
                            "aaj ki video|is video mein|video ko aakhir tak|shukriya")
_RO_HUMOR = _phrases("mazaq|mazak|mazaaq|mazah|mazahiya|lateefa|latifa|hansi|hasi|hans|hanso|qehqaha|hahaha|haha|"
                     "maze ki baat|mazay ki baat|ajeeb|sharminda")
_RO_NARRATIVE = _phrases("tha|thi|thay|gaya|gayi|gaye|kaha|bola|boli|poocha|pucha|dekha|socha|aaya|aya|aayi|mila|"
                         "mili|phir|achanak|us din|us raat|agle din|kuch din baad|saal baad|us waqt")
_RO_ADVICE = _phrases("chahiye|chahye|karein|karen|kijiye|karo|mat|kabhi na|hamesha|yaad rakhein|yaad rakho|"
                      "koshish karein|mera mashwara|mashwara|tareeqa yeh|sab se behtar|pehla qadam|agar aap chahte|bachein|bacho")
_RO_OPINION = _phrases("mere khayal mein|mere khayal se|meri raye|meri rai|main samajhta|main samajhti|mera manna|"
                       "sach yeh|haqeeqat yeh|masla yeh|ghalat|galat|bakwas|mujhe lagta")
_RO_FACT = _phrases("feesad|fisad|percent|tehqeeq|research|survey|data|lakh|crore|karor|arab|ausat|dugna|guna|"
                    "scientist|ke mutabiq")
_RO_NUMBERS = re.compile(r"\b(?:\d+|ek|do|teen|char|chaar|paanch|panch|chhe|che|saat|aath|nau|das|sau|hazaar|hazar|"
                         r"lakh|crore|karor|arab|feesad|percent)\b", re.IGNORECASE)


def _union(native: Markers, english: Markers = ENGLISH, *, code: str) -> Markers:
    """A language's lists plus the English ones: Urdu and Hindi speakers mix English words in freely."""
    return Markers(
        code=code,
        stopwords=native.stopwords | english.stopwords, fillers=native.fillers | english.fillers,
        start_fillers=native.start_fillers | english.start_fillers, discourse=native.discourse | english.discourse,
        dangling_start=native.dangling_start | english.dangling_start, hook_words=native.hook_words | english.hook_words,
        emotion={**english.emotion, **native.emotion},
        hook_openers=_either(native.hook_openers, english.hook_openers),
        info_markers=_either(native.info_markers, english.info_markers),
        conclusion_markers=_either(native.conclusion_markers, english.conclusion_markers),
        cta=_either(native.cta, english.cta), transition=_either(native.transition, english.transition),
        callback=_either(native.callback, english.callback), numbers=_either(native.numbers, english.numbers),
        story=_either(native.story, english.story), screen=_either(native.screen, english.screen),
        housekeeping=_either(native.housekeeping, english.housekeeping),
        humor=_either(native.humor, english.humor), narrative=_either(native.narrative, english.narrative),
        advice=_either(native.advice, english.advice), opinion=_either(native.opinion, english.opinion),
        fact=_either(native.fact, english.fact),
    )


class _Either:
    """Two patterns as one: ``search`` finds either, ``findall`` returns both's matches."""

    def __init__(self, a: re.Pattern, b: re.Pattern):
        self.a, self.b = a, b
        self.pattern = f"{a.pattern}|{b.pattern}"

    def search(self, text: str):
        return self.a.search(text) or self.b.search(text)

    def findall(self, text: str) -> list:
        return [*self.a.findall(text), *self.b.findall(text)]


def _either(a: re.Pattern, b: re.Pattern):
    return _Either(a, b)


URDU = _union(Markers(
    code="ur", stopwords=_UR_STOP, fillers=_UR_FILLERS, start_fillers=_UR_START_FILLERS, discourse=_UR_DISCOURSE,
    dangling_start=_UR_DANGLING, hook_words=_UR_HOOK_WORDS, emotion=_UR_EMOTION, hook_openers=_UR_HOOK_OPENERS,
    info_markers=_UR_INFO, conclusion_markers=_UR_CONCLUSION, cta=_UR_CTA, transition=_UR_TRANSITION,
    callback=_UR_CALLBACK, numbers=_UR_NUMBERS, story=_UR_STORY, screen=_UR_SCREEN,
    housekeeping=_UR_HOUSEKEEPING, humor=_UR_HUMOR, narrative=_UR_NARRATIVE, advice=_UR_ADVICE,
    opinion=_UR_OPINION, fact=_UR_FACT), code="ur")
HINDI = _union(Markers(
    code="hi", stopwords=_HI_STOP, fillers=_HI_FILLERS, start_fillers=_HI_START_FILLERS, discourse=_HI_DISCOURSE,
    dangling_start=_HI_DANGLING, hook_words=_HI_HOOK_WORDS, emotion=_HI_EMOTION, hook_openers=_HI_HOOK_OPENERS,
    info_markers=_HI_INFO, conclusion_markers=_HI_CONCLUSION, cta=_HI_CTA, transition=_HI_TRANSITION,
    callback=_HI_CALLBACK, numbers=_HI_NUMBERS, story=_HI_STORY, screen=_HI_SCREEN,
    housekeeping=_HI_HOUSEKEEPING, humor=_HI_HUMOR, narrative=_HI_NARRATIVE, advice=_HI_ADVICE,
    opinion=_HI_OPINION, fact=_HI_FACT), code="hi")
ROMAN = _union(Markers(
    code="ur-Latn", stopwords=_RO_STOP, fillers=_RO_FILLERS, start_fillers=_RO_START_FILLERS, discourse=_RO_DISCOURSE,
    dangling_start=_RO_DANGLING, hook_words=_RO_HOOK_WORDS, emotion=_RO_EMOTION, hook_openers=_RO_HOOK_OPENERS,
    info_markers=_RO_INFO, conclusion_markers=_RO_CONCLUSION, cta=_RO_CTA, transition=_RO_TRANSITION,
    callback=_RO_CALLBACK, numbers=_RO_NUMBERS, story=_RO_STORY, screen=_RO_SCREEN,
    housekeeping=_RO_HOUSEKEEPING, humor=_RO_HUMOR, narrative=_RO_NARRATIVE, advice=_RO_ADVICE,
    opinion=_RO_OPINION, fact=_RO_FACT), code="ur-Latn")

_ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")
#: Spoken languages whose Latin-script writing is Roman Urdu/Hindi rather than English.
HINDUSTANI = ("ur", "hi", "pa")


def script_of(text: str) -> str:
    """"arabic", "devanagari", "latin" or "" (no letters): the script most of the letters are in."""
    counts = {"arabic": len(_ARABIC.findall(text)), "devanagari": len(_DEVANAGARI.findall(text)),
              "latin": len(_LATIN.findall(text))}
    best = max(counts, key=counts.get)
    return best if counts[best] else ""


def for_sentence(language: str | None, text: str) -> Markers:
    """The lists to judge one sentence by: from its script, and for Latin letters from the transcript's
    language (Roman Urdu in an Urdu talk, English otherwise)."""
    script = script_of(text)
    if script == "arabic":
        return URDU
    if script == "devanagari":
        return HINDI
    lang = (language or "").split("-")[0].lower()
    if script == "latin" and lang in HINDUSTANI:
        return ROMAN
    return ENGLISH


#: Letters Urdu writes and Arabic doesn't (ٹ ڈ ڑ ں ے ۓ ھ ہ): Arabic-script text with them is Urdu.
_URDU_LETTERS = re.compile(r"[ٹڈڑںےۓھہۂۃ]")
ARABIC_SCRIPT = ("ur", "ar", "fa", "ps", "sd", "pa", "ug", "ckb", "ku")
DEVANAGARI_SCRIPT = ("hi", "mr", "ne", "sa")


def text_language(text: str, spoken: str | None = None) -> str | None:
    """The language a title or description is written in (for YouTube's ``defaultLanguage``): from its
    script, and for Latin letters whether it reads as Roman Urdu/Hindi or English. ``spoken``, the
    video's spoken language, settles what script alone can't (Urdu or Persian, Roman Urdu or Hindi).
    None when it can't be told (no letters, or Latin letters that are neither English nor the spoken
    language's Roman form)."""
    spoken = (spoken or "").split("-")[0].lower()
    script = script_of(text)
    if script == "arabic":
        if spoken in ARABIC_SCRIPT:
            return spoken
        return "ur" if _URDU_LETTERS.search(text) else "ar"
    if script == "devanagari":
        return spoken if spoken in DEVANAGARI_SCRIPT else "hi"
    if script != "latin":
        return None
    words = [w for w in tu.tokens(text) if not w.isdigit()]
    if not words:
        return None
    roman = sum(w in _RO_STOP for w in words) / len(words)
    english = sum(w in tu.STOPWORDS for w in words) / len(words)
    if spoken in HINDUSTANI and roman >= 0.12 and roman > english:
        return spoken  # Roman Urdu/Hindi: the language is Urdu/Hindi, written in Latin letters
    if english >= 0.12 or spoken == "en":
        return "en"
    return spoken if spoken and spoken != "auto" and spoken not in HINDUSTANI else None


@lru_cache(maxsize=8)
def for_language(language: str | None) -> Markers:
    """The lists for a whole transcript's language (its usual script)."""
    lang = (language or "").split("-")[0].lower()
    return {"ur": URDU, "hi": HINDI}.get(lang, ENGLISH)


def content_words(text: str, markers: Markers) -> list[str]:
    """Words that carry meaning: not the language's function words. English: exactly 0.7's rule (3+
    letters); Urdu and Hindi content words are often two letters (دل, जान)."""
    if markers is ENGLISH:
        return tu.content_words(text)
    shortest = 2 if markers.code != "en" else 3
    return [t for t in tu.tokens(text) if t not in markers.stopwords and len(t) >= shortest and not t.isdigit()]


def strip_discourse(text: str, markers: Markers) -> str:
    """Drop leading discourse markers ("So, here is my tip" -> "here is my tip"; "تو اب" -> …). English:
    exactly 0.7's rule."""
    if markers is ENGLISH:
        return tu.strip_discourse(text)
    words = text.strip().split()
    while words and (tu.tokens(words[0]) or [""])[0] in markers.discourse:
        words = words[1:]
    return " ".join(words)
