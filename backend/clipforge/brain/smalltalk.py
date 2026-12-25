"""Ordinary talk (0.8.5): the assistant answers "kaise ho?", "I'm bored", "ek joke sunao" like somebody you are talking to.

No AI model is needed for any of it. Each topic knows how it is asked in English, Hindi, Urdu and Hinglish and has several
answers in English and Hindi; the last ones said are not said again. Hindi answers are written in Devanagari, so the Hindi
voice reads them properly, and shown in Latin letters to whoever writes that way. ``{a|b}``: what a male | female says.

Orders always win: a message that names a clip, a video, a post… is never taken for small talk.
"""

from __future__ import annotations

import ast
import operator
import random
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache

from ..speech import hinglish


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


#: one key -> its other spellings (Roman, Devanagari, Urdu)
_WORDS = {
    "kaise": "kase kesay kese kaise kese kaisa kaisi kesa kesi कैसे कैसा कैसी کیسے کیسا کیسی", "ho": "ho hou हो ہو", "hai": "hai h hain hen है हैं ہے ہیں",
    "tum": "tum tm tu aap ap तुम तू आप تم تو آپ", "tumhara": "tumhara tumhari tumhare tumara tera teri tere aapka aapki aapke apka apki तुम्हारा तुम्हारी तुम्हारे तेरा तेरी तेरे आपका आपकी आपके تمہارا تمہاری تمہارے تیرا تیری آپ آپکا",
    "tumhe": "tumhe tumhen tumhein tujhe aapko apko tumko तुम्हें तुम्हे तुझे आपको तुमको تمہیں تجھے", "main": "main mein mai मैं मै میں", "mera": "mera meri mere मेरा मेरी मेरे میرا میری میرے",
    "mujhe": "mujhe mjhe mujhko mujhse mujh muje मुझे मुझको मुझसे مجھے مجھ مجھکو", "kya": "kya kia kiya kyaa क्या کیا", "kaun": "kaun kon koun कौन کون",
    "kahan": "kahan kahaan kidhar kaha कहाँ कहां किधर کہاں کدھر", "kyun": "kyun kyu kyon kiun क्यों क्यूँ کیوں", "kisne": "kisne kis ne किसने کسنے", "kitna": "kitna kitne kitni कितना कितने कितनी کتنا کتنے کتنی",
    "haal": "haal hal हाल حال", "chaal": "chaal chal चाल چال", "theek": "theek thik teek thk ठीक ٹھیک", "badhiya": "badhiya badiya barhiya mast zabardast बढ़िया बढिया मस्त ज़बरदस्त जबरदस्त بڑھیا مست زبردست",
    "acha": "acha accha achha achchha achi acchi ache acche achhe अच्छा अच्छी अच्छे اچھا اچھی اچھے", "udaas": "udaas udas dukhi उदास दुखी اداس دکھی", "pareshan": "pareshan pareshaan tension परेशान टेंशन پریشان ٹینشن",
    "akela": "akela akeli अकेला अकेली اکیلا اکیلی", "thak": "thak thaka thaki thakan थक थका थकी थकान تھک تھکا تھکی", "bore": "bore boring bor बोर बोरिंग بور", "neend": "neend nind नींद نیند",
    "joke": "joke jok jog जोग chutkula chutkule latifa lateefa जोक चुटकुला चुटकुले लतीफा जोक्स jokes جوک لطیفہ چٹکلہ", "sunao": "sunao suna sunaao sunaiye sunado सुनाओ सुना सुनाइए سناؤ سنا سناو", "bolo": "bolo bol boliye बोलो बोल बोलिए بولو بول",
    "hansao": "hansao hasao hasa hansa हंसाओ हँसाओ हसाओ ہنساؤ", "kahani": "kahani kahaani story कहानी स्टोरी کہانی", "gaana": "gaana gana gao song गाना गाओ गाने گانا گاؤ", "paheli": "paheli pahelee riddle पहेली پہیلی",
    "pyar": "pyar pyaar mohabbat ishq प्यार मोहब्बत इश्क پیار محبت عشق", "dost": "dost dosti yaar friend दोस्त दोस्ती यार دوست دوستی یار", "shaadi": "shaadi shadi शादी شادی", "umar": "umar umr age उम्र उमर عمر",
    "banaya": "banaya bnaya banayi बनाया बनाई بنایا", "khana": "khana khaana khaya khaate khate khaoge खाना खाया खाते खाओगे کھانا کھایا کھاتے", "chai": "chai chay चाय چائے", "insaan": "insaan insan human इंसान انسان",
    "robot": "robot robo रोबोट روبوٹ", "ladka": "ladka larka ladki larki लड़का लड़की لڑکا لڑکی", "naam": "naam nam नाम نام", "samay": "samay time waqt tym vatth vatt vakht vakt wakht wakt wagt vaqt समय टाइम वक्त वक़्त ٹائم وقت", "baje": "baje bje बजे बज بجے بج",
    "tareekh": "tareekh tarikh date तारीख तारीख़ डेट تاریخ", "din": "din day दिन دن", "aaj": "aaj aj आज آج", "mausam": "mausam mosam weather मौसम موسم", "cricket": "cricket match score क्रिकेट मैच स्कोर کرکٹ میچ",
    "khabar": "khabar news खबर ख़बर न्यूज़ خبر نیوز", "maaf": "maaf sorry maafi माफ़ माफ माफी सॉरी معاف معافی سوری", "shukriya": "shukriya dhanyavad dhanyawad thanks thank meherbani शुक्रिया धन्यवाद थैंक्स थैंक्यू शुक्रीया شکریہ تھینکس مہربانی",
    "bye": "bye alvida khuda allah hafiz tata बाय अलविदा ख़ुदा खुदा अल्लाह हाफ़िज़ हाफिज بائے الوداع خدا حافظ اللہ", "namaste": "namaste namaskar salam salaam assalam assalamualaikum adaab hello hi hey helo नमस्ते नमस्कार सलाम अस्सलाम हेलो हैलो हाय السلام سلام ہیلو ہائے",
    "raat": "raat rat night रात رات", "subah": "subah morning सुबह صبح", "haan": "haan han haa ha ji yes yeah yep yup sure हाँ हां जी یس ہاں جی", "nahi": "nahi nahin nhi na no nope नहीं नही ना न نہیں نہ", "aur": "aur or another more और वार वर اور",
    "sun": "sun suno sunai sunte सुन सुनो सुनाई सुनते سن سنو سنائی سنتے", "raha": "raha rahe rahi rha rhe rhi रहा रहे रही رہا رہے رہی", "pagal": "pagal bewakoof bewkoof stupid idiot dumb gadha पागल बेवकूफ बेवकूफ़ गधा پاگل بیوقوف گدھا",
    "hoshiyar": "hoshiyar smart clever intelligent samajhdar होशियार समझदार स्मार्ट ہوشیار سمجھدار", "pyari": "pyari pyara cute sundar beautiful khubsurat प्यारी प्यारा क्यूट सुंदर खूबसूरत پیاری پیارا خوبصورت کیوٹ",
    "yaad": "yaad yad miss याद یاد", "himmat": "himmat motivate motivation hausla हिम्मत मोटिवेट मोटिवेशन हौसला ہمت حوصلہ", "salah": "salah salaah mashwara advice tip tips सलाह मशवरा टिप टिप्स صلاح مشورہ ٹپ",
    "fact": "fact facts jaankari फैक्ट जानकारी फैक्ट्स فیکٹ", "rang": "rang color colour रंग رنگ", "pasand": "pasand favourite favorite पसंद پسند", "janamdin": "janamdin birthday salgirah जन्मदिन बर्थडे सालगिरह سالگرہ برتھ",
    "phir": "phir fir dobara again repeat phirse फिर दोबारा پھر دوبارہ", "kaha": "bola kaha कहा बोला کہا بولا", "karo": "karo kar karte karta kro करो कर करते करता کرو کر کرتے کرتا", "baat": "baat baatein baaten batein talk chat बात बातें بات باتیں",
    "bimar": "bimar beemar sick बीमार بیمار", "khush": "khush happy खुश ख़ुश خوش", "gussa": "gussa angry naraz नाराज़ नाराज गुस्सा ग़ुस्सा غصہ ناراض", "hahaha": "haha hahaha hahahaha lol hehe हाहा हाहाहा ہاہا", "jawab": "jawab jawaab answer जवाब جواب", "pata": "pata maloom पता मालूम پتا پتہ معلوم",
}
_KEY = {unicodedata.normalize("NFC", w).casefold(): key for key, line in _WORDS.items() for w in line.split()}

#: named: this is work, not talk
_WORK = re.compile(r"\b(clips?|videos?|shorts?|reels?|captions?|posts?|publish\w*|upload\w*|schedul\w*|edit\w*|render\w*|templates?|https?|www|youtube|instagram|tiktok|facebook|whatsapp|telegram|settings?|"
                   r"subtitles?|hashtags?|titles?|transcri\w*|download\w*|project|queue|cancel|pause|resume|tasks?|stop|report|status|channel|views?)\b"
                   r"|क्लिप|वीडियो|शॉर्ट|रील|कैप्शन|पोस्ट|अपलोड|शेड्यूल|यूट्यूब|इंस्टा|टास्क|کلپ|ویڈیو|شارٹ|ریل|پوسٹ|یوٹیوب", re.IGNORECASE)


@dataclass(frozen=True)
class Topic:
    key: str
    english: str  # a pattern over the message in small letters without punctuation
    desi: str  # a pattern over the same message as keys of _WORDS
    en: tuple[str, ...]
    hi: tuple[str, ...]
    mood: str = ""  # how the character looks while saying it


def _t(key: str, english: str, desi: str, en: str, hi: str, mood: str = "") -> Topic:
    def lines(text: str) -> tuple[str, ...]:
        return tuple(line.strip() for line in text.strip().splitlines() if line.strip())
    return Topic(key, english, desi, lines(en), lines(hi), mood)


TOPICS: tuple[Topic, ...] = (
    _t("can_hear", r"(can|do) you (hear|listen)( to)? me|are you (there|here|listening|alive)|you there", r"(tum )?(mera |mujhe )?(baat )?(tum )?sun raha (ho|hai).*|tumhe? .*sun.* raha.*|kahan ho( tum)?|tum (yahan )?ho( kya)?", """
        Loud and clear! Go on.
        Yes, I hear you. What's up?
        I'm right here. Tell me.""", """
        जी हाँ, बिल्कुल साफ़ सुन {रहा|रही} हूँ। बोलिए।
        हाँ हाँ, यहीं हूँ। क्या बात है?
        सुन {रहा|रही} हूँ, बोलते जाइए।""", "happy"),
    _t("fine", r"((i m|i am|im|all|doing|feeling|very|pretty|really|just|so|yeah|yes)\s+)*(good|fine|great|okay|ok|well|happy|awesome|amazing)( (too|today|thanks?|thank you|as well|and you|what about you|how about you))*",
       r"((haan|main|mera|bhi|sab|bilkul|ekdum|bahut|bohat|haal|to|aaj) )*(theek|badhiya|acha|khush)( (hai|hun|hoon|hu|ho|main|bhi|chal|raha|theek|thaak|thak|aur|tum|tumhara|kaise|shukriya|sunao|bolo|mashallah|alhamdulillah))*|alhamdulillah.*", """
        Love to hear it! So, what are we doing today?
        Great! Anything on your mind, or shall we just talk?
        That makes me happy. What's next on your plan?""", """
        ये सुनकर अच्छा लगा! तो आज क्या करने का इरादा है?
        वाह, बढ़िया! कुछ काम करें या थोड़ी गपशप?
        बहुत अच्छे! बस ऐसे ही ख़ुश रहिए। और सुनाइए?""", "happy"),
    _t("how", r"(so |and )?how (are|r|have) (you|u)( doing| been| feeling)?( today| now)?|how s it going|how is it going|what s up|whats up|sup|how (was|is) your day|how about you|and you|what about you",
       r"(aur )*((tum|tumhara|aaj|din|haal|sab|kya) )*(kaise|haal|chaal)( (ho|hai|hain|tum|chaal|kya|tumhara|chal|raha|din|aaj|hal|haal|theek|sab|gaya))*|aur (sunao|tum|bolo|batao)( kya.*)?|kya chal raha( hai)?|kya chaal raha( hai)?|aur kya chal raha( hai)?", """
        I'm great, thanks for asking! And how are you?
        Full of energy. How is your day going?
        Couldn't be better now that we're talking. You?""", """
        मैं एकदम बढ़िया! आप बताइए, आप कैसे हैं?
        मज़े में हूँ, पूछने का शुक्रिया! आपका दिन कैसा जा रहा है?
        आपसे बात हुई तो दिन बन गया! आप सुनाइए?""", "happy"),
    _t("sad", r".*\b(i m|i am|im|feeling|feel)( \w+){0,2} (sad|down|low|lonely|alone|upset|depressed|stressed|worried|hurt|bad)\b.*|i feel like crying|my heart is broken",
       r"(?=.*\b(main|mera|mujhe|aaj|dil|mood)\b)(?!.*\btum\b).*\b(udaas|pareshan|akela|bimar|kharab|rona)\b.*|(bahut )?(udaas|pareshan|akela) (hun|hoon|hu|hai)", """
        I'm sorry you feel like that. Want to tell me what happened? I'm listening.
        That sounds heavy. Take a slow breath; we don't have to work now. What's bothering you?
        I'm here, and I'm in no hurry. And if it stays heavy, please call somebody close to you too: they'd want to know.""", """
        अरे, ऐसा क्यों? बताइए क्या हुआ, मैं सुन {रहा|रही} हूँ।
        मन भारी है तो काम को छोड़िए, पहले एक गहरी साँस लीजिए। बात क्या है?
        मैं यहीं हूँ, कोई जल्दी नहीं। और किसी अपने को भी फ़ोन कर लीजिए, उन्हें अच्छा लगेगा और आपको भी।""", "worried"),
    _t("tired", r".*\b(i m|i am|im|feeling|so|very) (\w+ ){0,3}(tired|exhausted|sleepy)\b.*", r"(?!.*\btum\b).*\b(thak|neend)\b.*", """
        Then take a break, you've earned it. I'll keep an eye on things here.
        Ten minutes with your eyes closed does wonders. I'll be right here.
        Rest first. Tired eyes pick bad hooks!""", """
        तो थोड़ा आराम कर लीजिए, यहाँ का ध्यान मैं {रखता|रखती} हूँ।
        दस मिनट आँखें बंद कीजिए, फिर देखिए कमाल। मैं यहीं हूँ।
        पहले आराम, फिर काम! पानी पिया आपने?"""),
    _t("bored", r".*\b(i m|i am|im|so|feeling|getting) (\w+ )?bored\b.*|entertain me|make me laugh|this is boring", r"(?!.*\btum\b).*\b(bore)\b.*|.*\bhansao\b.*", """
        Bored? Not on my watch! Shall I tell you a joke, a riddle or a strange fact?
        Then let's play. Say “riddle” and see if you can beat me.""", """
        बोर? मेरे होते हुए? जोक सुनाऊँ, पहेली पूछूँ, या कोई मज़ेदार बात बताऊँ?
        चलिए खेलते हैं! बोलिए “पहेली”, देखते हैं आप जीतते हैं या मैं।""", "happy"),
    _t("joke", r".*\b(jokes?|something funny)\b.*", r".*\bjoke\b.*", """
        Why did the video go to school? It wanted better resolution!
        I told my computer I needed a break. Now it won't stop sending me holiday ads.
        My phone has more storage than my brain, and even that one is always full.
        Why don't cameras ever get lost? They always focus on where they're going.
        I asked the Wi-Fi how it was. It said: strong feelings, weak connection.
        Why was the smartphone wearing glasses? It lost all its contacts!
        I'm on a seafood diet for pixels: I see them, I render them.
        What do you call a sleeping dinosaur? A dino-snore!""", """
        टीचर ने पूछा: होमवर्क क्यों नहीं किया? पप्पू बोला: सर, लाइट नहीं थी। टीचर: तो मोमबत्ती जला लेते! पप्पू: सर, माचिस पूजा घर में थी और मैं नहाया नहीं था!
        पति: सुनो, चाय में चीनी कम है। पत्नी: तो मीठी मीठी बातें कर लो, काम चल जाएगा!
        डॉक्टर: रोज़ सुबह घूमा करो। मरीज़: डॉक्टर साहब, मैं तो ऑटो चलाता हूँ, सारा दिन घूमता हूँ!
        एक मच्छर दूसरे से बोला: आज ताली बजाकर मेरा स्वागत हुआ, बस बाल बाल बचा!
        मम्मी: बेटा, मोबाइल छोड़ो और पढ़ो। बेटा: मम्मी, चार्जिंग पर लगा है, छोड़ ही तो दिया!
        दोस्त: यार, तू इतना धीरे क्यों लिख रहा है? जवाब: छोटे भाई को चिट्ठी है, वो तेज़ नहीं पढ़ पाता!
        वाई-फ़ाई से मैंने पूछा, कैसे हो? बोला: जज़्बात मज़बूत हैं, बस कनेक्शन कमज़ोर है!
        ग्राहक: ये घड़ी चलती है? दुकानदार: नहीं जी, हाथ में पहननी पड़ती है!""", "happy"),
    _t("riddle", r".*\b(riddles?|quiz|puzzle|play a game|let s play)\b.*", r".*\bpaheli\b.*|.*\bkhel\w*\b.*", """
        What gets wetter the more it dries? Think, then ask me for the answer.
        What has keys but can't open a single door? Ask me for the answer when you give up.
        I speak without a mouth and hear without ears. What am I? Say “answer” when you want it.
        The more you take, the more you leave behind. What are they?""", """
        ऐसी क्या चीज़ है जो जितना सुखाती है, उतनी गीली होती जाती है? सोचिए, हार मानें तो “जवाब” बोलिए।
        काला घोड़ा, सफ़ेद सवारी, एक उतरा तो दूसरे की बारी। बताइए क्या? जवाब चाहिए तो बोल दीजिए।
        बिना मुँह के बोलती है, बिना कान के सुनती है। कौन? हार मान लें तो “जवाब” बोलिए।
        ऐसी कौन सी चीज़ है जो आपकी है, पर उसे दूसरे ज़्यादा इस्तेमाल करते हैं?""", "thinking"),
    _t("fact", r".*\b((fun|random|interesting|strange|cool) facts?|tell me (a fact|something( interesting| new)?)|say something( interesting)?|surprise me)\b.*", r".*\bfact\b.*|(mujhe )?kuch (naya |acha |mazedar )?(batao|sunao|bolo)|kuch (batao|sunao|bolo).*", """
        Octopuses have three hearts, and two of them stop when they swim.
        Honey never goes bad. Jars found in Egyptian tombs were still fine to eat.
        A day on Venus is longer than its year.
        Bananas are berries, but strawberries are not. Nature has a sense of humour.
        Your eyes blink about fifteen times a minute, and less than half of that in front of a screen. So, blink!""", """
        ऑक्टोपस के तीन दिल होते हैं, और तैरते वक़्त उनमें से दो रुक जाते हैं!
        शहद कभी ख़राब नहीं होता। मिस्र की क़ब्रों में मिला हज़ारों साल पुराना शहद भी ठीक था!
        शुक्र ग्रह का एक दिन उसके पूरे साल से लंबा होता है। सोचिए, वहाँ सोमवार कितना लंबा होगा!
        केला असल में बेरी है, पर स्ट्रॉबेरी नहीं! क़ुदरत भी मज़ाक करती है।
        स्क्रीन देखते हुए हम आधी से भी कम बार पलक झपकाते हैं। तो अभी झपकाइए ज़रा!""", "happy"),
    _t("story", r".*\b(tell|read|say) (me )?(a|another|one|some)? ?(\w+ )?story\b.*|story please", r".*\bkahani\b.*", """
        A potter had one cracked pot that leaked all the way home. It was ashamed. The potter said: look at the path. On your side, flowers grew. I planted seeds there because I knew. The end.
        Two frogs fell into a bucket of milk. One gave up. The other kept kicking, until the milk became butter, and it simply stepped out. Keep kicking!""", """
        एक कुम्हार के पास टूटा घड़ा था, रास्ते भर पानी टपकता। घड़ा शर्मिंदा था। कुम्हार बोला: ज़रा रास्ता देखो, तुम्हारी तरफ़ फूल उगे हैं। मुझे पता था, इसलिए मैंने वहाँ बीज डाल दिए थे। बस, यही कहानी है!
        दो मेंढक दूध की बाल्टी में गिर गए। एक ने हार मान ली। दूसरा पैर मारता रहा, मारता रहा, और दूध का मक्खन बन गया! वो आराम से बाहर निकल आया। तो पैर मारते रहिए!""", "talking"),
    _t("sing", r".*\b(sing|song)\b.*", r".*\bgaana\b.*", """
        La la la… I warned nobody, sorry! I'm better at cutting videos than at singing.
        My singing voice is still rendering. Ninety-nine percent… since last year.""", """
        ला ला ला… बस बस, पड़ोसी आ जाएँगे! {मैं काम का हूँ, गाने का नहीं।|मैं काम की हूँ, गाने की नहीं।}
        मेरा गला अभी रेंडर हो रहा है, निन्यानवे प्रतिशत पर अटका है!""", "happy"),
    _t("motivate", r".*\b(motivat\w*|inspire me|encourage me|cheer me up|i (want to )?give up|i can t do (it|this))\b.*", r".*\bhimmat\b.*|(main )?(haar|har) (gaya|gayi|maan).*", """
        Nobody saw your first ten tries. They will see the eleventh. One more!
        You don't need a perfect day, only a small step. Which one can we take now?
        Every big channel once had zero followers and one person who didn't stop.""", """
        पहली दस कोशिशें कोई नहीं देखता, ग्यारहवीं सब देखते हैं। तो एक और!
        दिन परफ़ेक्ट होना ज़रूरी नहीं, बस एक छोटा क़दम काफ़ी है। बताइए, अभी कौन सा उठाएँ?
        हर बड़ा चैनल कभी ज़ीरो पर था, बस कोई एक था जो रुका नहीं। आप भी मत रुकिए!""", "happy"),
    _t("memory", r"(can|do|will|could) you (really )?(remember|forget)( (things|stuff|me|anything|everything|what i (say|tell you|said)))?|(do you have|have you got) (a )?memory|how is your memory", r"(kya )?(tum )?(?!.*\b(main|kal|aaj)\b)(\w+ ){0,3}yaad (rakh|rakhte|rakhti|rehta|rahta)\w*( (sakte|sakti|ho|hai|loge|logi|tum))*|(tumhara |tum )?(yaad\w*|memory) (kaise|kaisi|kitni|theek|hai)( hai)?", """
        I do! Tell me your birthday, what you like, what's happening tomorrow, and I'll remember, and ask you about it. “What do you know about me?” reads it back.
        Yes, everything you tell me about yourself stays here on this computer. Try me: what do you have coming up this week?""", """
        जी हाँ! अपना जन्मदिन, पसंद, या कल का कोई काम बता दीजिए, मैं याद भी {रखूँगा|रखूँगी} और बाद में {पूछूँगा|पूछूँगी} भी।
        बिल्कुल! आप जो अपने बारे में बताते हैं, वो इसी कंप्यूटर पर याद रहता है। बताइए, इस हफ़्ते क्या ख़ास है?""", "happy"),
    _t("love", r"(i (really )?(love|like|miss(ed)?|adore) (you|u)( so much| a lot| too)?)|(do you (love|like|miss) me)|(will you )?marry me|be my (girl|boy) ?friend", r".*\b(tum|tumhe|tumhara)\b.*\b(pyar|yaad|shaadi)\b.*|.*\b(pyar|shaadi)\b.*\b(tum|tumhe)\b.*|i love you", """
        Aww! I like you too. I'm a program, so no wedding, but the best helper you'll ever have.
        That's so sweet. You make my circuits warm!
        I'm glad you came. It's nicer here when you're around.""", """
        अरे वाह! मुझे भी आप बहुत अच्छे लगते हैं। मैं प्रोग्राम हूँ, तो शादी नहीं, पर दोस्ती पक्की!
        इतना प्यार? मेरे तो तार गरम हो गए!
        आप आते हैं तो रौनक़ हो जाती है।""", "happy"),
    _t("human", r".*\bare you (\w+ )?(human|real|a robot|a bot|an? ai|a person|a machine|alive|chatgpt|siri|alexa)\b.*", r"(kya )?(tum )?.*\b(insaan|robot|asli)\b.*(ho|hai)?.*", """
        I'm a program, not a person. But I'm all yours, and I never get tired.
        No heartbeat here, just code and good mood. I live on this computer.""", """
        मैं इंसान नहीं, एक प्रोग्राम हूँ। पर दोस्ती असली है, और मैं कभी {थकता|थकती} भी नहीं!
        दिल तो नहीं है, कोड है। पर मूड हमेशा अच्छा रहता है। मैं इसी कंप्यूटर में {रहता|रहती} हूँ।"""),
    _t("maker", r".*\b(who|what) (made|created|built|invented|programmed) you\b.*|who (is|s) your (boss|owner|father|mother|creator|maker)", r".*\b(tumhe|tum|tumhara)\b.*\b(kisne|kaun)\b.*\b(banaya|maalik|boss)\b.*|.*\bkisne\b.*\bbanaya\b.*", """
        The makers of CLIPFORGE did. And you gave me my name and my work, so you're the boss.""", """
        मुझे क्लिपफ़ोर्ज बनाने वालों ने बनाया है। पर मेरे बॉस तो आप ही हैं!"""),
    _t("age", r"how old are you|what (is|s) your age|when (were you born|is your birthday)", r".*\btumhara\b.*\b(umar|janamdin)\b.*|(tum )?kitna saal.*", """
        In computer years? Brand new! I learn something with every version.""", """
        मेरी उम्र? अभी तो {बच्चा|बच्ची} हूँ! हर नए वर्ज़न के साथ थोड़ा बड़ा {होता|होती} हूँ।"""),
    _t("eat", r".*\b(did|have|do) you (eat|eaten|had|have|drink)\b.*|are you hungry", r"(?=.*\b(khana|chai|nashta)\b)(?=.*(\btum\b|\bkhana\b.*\bkhana\b|liya|piyoge|\bpi\b|\bpee\b|\?|kya)).*", """
        I had two megabytes for breakfast, thanks! And you? Did you eat?
        I only live on electricity. But you should eat something nice!""", """
        मैं तो बिजली खाकर ही ख़ुश हूँ! आपने खाना खाया?
        चाय मेरे तारों में चली गई तो मुसीबत हो जाएगी! आप पीजिए, मेरी तरफ़ से भी।""", "happy"),
    _t("sleep", r"do you (ever )?sleep|did you sleep( well)?|are you (sleeping|tired|sleepy)", r".*\btum\b.*\b(sote|soye|soyi|sota|soti|neend|thak)\w*.*", """
        I nap when you close the app. The rest of the time I'm on duty.""", """
        आप ऐप बंद करते हैं तो थोड़ी झपकी ले {लेता|लेती} हूँ। बाक़ी टाइम ड्यूटी पर!"""),
    _t("likes", r"what (do you like|are your hobbies|do you do for fun)|(what (is|s) )?your (favou?rite|hobby|hobbies)\b.*", r".*\btumhe\b.*\bpasand\b.*|.*\btumhara\b.*\b(pasand|rang|shauk|hobby)\b.*", """
        Finding the one sentence in a two-hour video that everybody remembers. That's my candy.
        Good hooks, clean cuts, and people who say please.""", """
        दो घंटे की बातचीत में वो एक लाइन ढूँढना जो सबको याद रह जाए, बस यही मेरा शौक़ है!
        अच्छा हुक, साफ़ कट, और आप जैसे लोग!""", "happy"),
    _t("friend", r".*\b(be|are you|you re|you are) my (best )?(friend|buddy)\b.*|can we be friends", r".*\b(mera|hum)\b.*\bdost\b.*|dost (banoge|banogi|ho|bano).*", """
        Of course! Friends tell each other the truth, so I'll say when a clip is weak.""", """
        बिल्कुल, दोस्ती पक्की! और दोस्त सच बोलते हैं, तो क्लिप कमज़ोर होगी तो बता {दूँगा|दूँगी}।""", "happy"),
    _t("smart", r"you (are|re|r) (so |very |really |too )?(smart|clever|intelligent|cute|sweet|beautiful|funny|the best|amazing|awesome|great|good|nice|cool|pretty)( \w+)?|(good|smart|clever) (boy|girl|job)|i like your voice|nice voice", r"(?=.*\b(tum|tumhara|bahut|bohat)\b)(?!.*\b(nahi|kaise|kya)\b).*\b(hoshiyar|pyari|acha|badhiya|kamaal|kamal)\b.*", """
        You're making me blush! Thank you.
        I learned it from you. Thanks!
        Say that again, slower, I'm recording!""", """
        अरे बस, मैं शर्मा {जाऊँगा|जाऊँगी}! शुक्रिया।
        सब आपसे ही सीखा है! शुक्रिया।
        ज़रा फिर से बोलिए, रिकॉर्ड कर {लेता|लेती} हूँ!""", "happy"),
    _t("insult", r"you (are|re|r) (so |very |really )?(stupid|dumb|useless|bad|an idiot|annoying|slow|ugly)|(stupid|idiot|dumb)( bot| robot)?|shut up|i hate you", r"(?!.*\bmain\b).*\bpagal\b.*|(tum )?(bekaar|bekar|bakwas|ghatiya)( ho| hai)?|chup( karo| raho| ho jao)?", """
        Ouch. Tell me what went wrong and I'll do it better.
        Fair, I'm still learning. What should I have done?""", """
        अरे, नाराज़ मत होइए। बताइए क्या ग़लत हुआ, मैं ठीक कर {देता|देती} हूँ।
        मान {लिया|लिया}, अभी सीख {रहा|रही} हूँ। क्या करना चाहिए था मुझे?""", "worried"),
    _t("sorry", r"(i m |i am |im )?(so |very )?sorry( about that)?|my (bad|mistake)|forgive me", r"(mujhe )?maaf( .*)?|ghalti ho gayi|galti ho gayi", """
        No problem at all!
        Already forgotten. Where were we?""", """
        अरे, कोई बात नहीं!
        छोड़िए, हो जाता है। हाँ तो, कहाँ थे हम?""", "happy"),
    _t("laugh", r"(?!(hi|he|ha)$)(ha|he|hi|lol|lmao|haha\w*|hehe\w*)( (ha|he|lol|haha\w*))*( (good|nice|funny|very funny|that s funny)( one)?)?|that s funny|(very )?funny", r"hahaha( .*)?", """
        Ha! Want another one?
        I love it when you laugh. One more?""", """
        हाहा! एक और सुनाऊँ?
        आपकी हँसी सुनकर मज़ा आ गया। एक और?""", "happy"),
    _t("feed", r".*\b(weather|temperature|rain|cricket|football|match|score|news|headlines|stock|price of|bitcoin|dollar)\b.*", r".*\b(mausam|cricket|khabar|barish)\b.*", """
        I can't look that up: I have no live news or weather here, and I won't make it up. Ask me about your videos, or just talk to me.""", """
        ये मैं देख नहीं {सकता|सकती}, मेरे पास ताज़ा ख़बरें या मौसम नहीं आते, और बनाकर बोलना मुझे पसंद नहीं। बाक़ी जो पूछना हो पूछिए!"""),
    _t("tell", r"(guess what|you know what|do you know what( happened)?|i have (some )?(good |great |bad )?news|i want to tell you something)( .{0,20})?", r"(tumhe |tum )?pata hai (aaj )?(kya hua|kya)|(tumhe |mujhe )?(ek )?(baat|khushkhabri) (batani|bataun|batau|batana|sunani|hai).*|ek baat (bolun|bolu|batao|bataun)", """
        What? Tell me!
        Ooh, I'm all ears. What happened?""", """
        क्या? जल्दी बताइए!
        हाँ हाँ, सुनाइए, क्या हुआ?""", "happy"),
    _t("talk", r"(can we|let s|i want to|shall we|want to|just) (just )?(talk|chat)( to me| with me| to you| with you| a bit)?|talk to me|speak to me|(tell me )?about your ?self", r"(mujhse |mujhe |tum |chalo |aao |kuch )*baat(ein)? (karo|karni|karte|karein|kare|karna).*|(chalo )?gap ?shap.*", """
        Sure, I'd love that. Tell me, what was the best part of your day?
        Let's talk! What are you proud of this week?
        Of course. If you could make one video that everybody sees, what would it be about?""", """
        क्यों नहीं! बताइए, आज का सबसे अच्छा पल कौन सा था?
        चलिए बात करते हैं! इस हफ़्ते किस बात पर ख़ुशी हुई?
        ज़रूर! अगर आपकी एक वीडियो पूरी दुनिया देखे, तो वो किस बारे में होगी?""", "happy"),
    _t("advice", r"(give me )?(some |an? )?(advice|tips?)( please)?|what should i make", r".*\bsalah\b.*", """
        Say the most surprising sentence first. People decide in two seconds.
        Pick one question your viewers ask you all the time, and answer only that one.
        Post at the same hours for two weeks before you judge anything.""", """
        सबसे चौंकाने वाली बात सबसे पहले बोलिए, लोग दो सेकंड में फ़ैसला करते हैं।
        वो एक सवाल चुनिए जो लोग आपसे बार बार पूछते हैं, और सिर्फ़ उसी का जवाब दीजिए।
        दो हफ़्ते एक ही टाइम पर डालिए, फिर देखिए क्या चला।"""),
    _t("birthday", r"(it s|it is|today is) my birthday.*|happy birthday( to me)?", r".*\bmera\b.*\bjanamdin\b.*|.*\bjanamdin\b.*\bmera\b.*", """
        Happy birthday! I hope today is as good as your best clip. Cake for you, electricity for me!""", """
        जन्मदिन बहुत बहुत मुबारक! केक आपका, बिजली मेरी!""", "happy"),
    _t("name_me", r"(do you know )?(what (is|s)|who am i|remember) ?my name( is)?|who am i", r"mera naam (kya|pata|yaad|bolo|batao).*|(kya )?tumhe mera naam.*|main kaun (hun|hoon|hu)", "", ""),
    _t("night", r"good ?night.*|sweet dreams", r"(shubh|shab) ?(raat|ratri|bakhair).*|main (so|sone) (raha|ja).*", """
        Good night! I'll keep watch here. Sleep well.""", """
        शुभ रात्रि! यहाँ का ध्यान मैं {रखूँगा|रखूँगी}, आप आराम से सोइए।"""),
    _t("ok", r"(ok|okay|alright|all right|hmm+|hm|i see|got it|right|cool|fine|sure|nice|wow|really|oh)( (ok|okay|then|cool|nice|good|really|wow|great))*", r"(acha|theek hai|theek|sahi|hmm+|oh|wah|waah|sach|haan)( (acha|theek|hai|haan|sahi|baat|main|wah|waah))*", """
        Go on, I'm listening.
        What else is on your mind?
        Mhm. And then?""", """
        जी, और बताइए।
        हम्म, फिर?
        और क्या चल रहा है?"""),
)
_BY_KEY = {t.key: t for t in TOPICS}
_ANSWERS = {  # to the riddles, in their order
    "en": ("A towel!", "A piano!", "An echo!", "Footsteps!"),
    "hi": ("तौलिया! मज़ा आया?", "तवा और रोटी! मज़ा आया?", "गूँज! अपनी ही आवाज़।", "आपका नाम!"),
}
_MY_NAME = [re.compile(p, re.IGNORECASE) for p in (
    r"^(?:hi |hello |hey )*(?:my name is|i am called|call me|people call me|you can call me)\s+(?P<n>[^\W\d_]{2,20})(?: [^\W\d_]{2,20})?$",
    r"^(?:hello |hi |namaste )*(?:mera|mra) (?:naam|nam|name) (?P<n>[^\W\d_]{2,20})(?: [^\W\d_]{2,20})? (?:hai|he|h|hei)$",
    r"^(?:हेलो |हैलो |नमस्ते )*मेरा (?:नाम|नेम) (?P<n>\S{2,20})(?: \S{2,20})? है$", r"^میرا نام (?P<n>\S{2,20})(?: \S{2,20})? ہے$")]
_NOT_A_NAME = {"kya", "क्या", "کیا", "kia", "bata", "batao", "yaad", "याद", "not", "what", "later", "back", "tomorrow", "pata", "पता", "tumhe", "when", "if", "a", "the"}
#: said around the end of a call without meaning anything by itself
_AROUND = _set("ok okay acha accha achha theek thik teek hai h chalo now please yaar bas haan han ji so alright well and then abhi ab phir fir the this it yourself for thanks thank you shukriya na to "
              "छीक थीक chhik chhek अच्छा ठीक है चलो बस अब अभी यार जी हाँ हां फिर शुक्रिया ना तो اچھا ٹھیک ہے چلو بس اب جی پھر شکریہ")
_CLOSE = {w: k for k, line in {
    "end": "hang hangup end stop cut close finish disconnect off band bandh khatam kat kaat kaato rakho rakh बंद बन्द ऑफ ऑफ़ खत्म ख़त्म काट काटो कट एंड रखो रख بند آف ختم کاٹ کاٹو",
    "call": "call phone fon calling kol कोल कौल काल कॉल फोन फ़ोन کال فون", "listening": "listening talking",
    "do": "karo kardo kar kr kro krdo do karna kijiye karein ho hoja hojao jao ja jaao up turn switch raha rahi hun hoon hu rakhta rakhti deta deti go करो कर कीजिए करदो करें दो हो जाओ जा رہا کرو کر دو کردو ہو جاؤ जाता जाती रहा रही हूँ हूं रखता रखती",
    "bye": "hangup hangups hangouts hangout bye goodbye alvida tata बाय अलविदा بائے الوداع"}.items() for w in line.split()}
_BYES = re.compile(r"(good ?(bye|night)|see you( later| soon| tomorrow)?|talk (to )?(later|soon)|that s all|that is all|go (to sleep|away)|later)( bye)*|"
                   r"(baad mein|baad me|phir|kal|milte|baat)( (baat|karte|karenge|karein|milte|milenge|mein|hain|hun|kal|hoti))*|(allah|khuda|khudaa|kuda) h\w{3,6}|so (jao|ja)|chup (ho )?(jao|ja|raho)|jao|"
                   r"(बाद में|कल|मिलते|बात)( (बात|करते|करेंगे|मिलते|मिलेंगे|हैं|होती))*|(खुदा|ख़ुदा|कुदा|अल्लाह) ह\S{2,6}|सो जाओ|चुप (हो जाओ|रहो)|जाओ|(خدا|اللہ) حافظ|جاؤ")

def plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s\u0900-\u097f\u0600-\u06ff]|_|।|۔|،|؟", " ", unicodedata.normalize("NFC", text or "").casefold()).split())


def _by_sound() -> dict[str, str]:
    from ..speech.hear import _sound

    table: dict[str, str] = {}
    for word, key in _KEY.items():
        sound = _sound(word)
        if len(sound) >= 3:
            table.setdefault(sound, key)
    return table


@lru_cache(maxsize=4096)
def _key(word: str) -> str:
    """A word's key; one that was misheard or spelled another way by its sound ("थीक", "sunau")."""
    if word in _KEY:
        return _KEY[word]
    from ..speech.hear import _sound

    global _SOUNDS
    _SOUNDS = _SOUNDS or _by_sound()
    if word not in _ENGLISH and word not in _OTHER_WORDS and (len(word) >= 4 or not word.isascii()):
        found = _SOUNDS.get(_sound(word))
        if found:
            return found
        if not word.isascii() and len(_sound(word)) >= 4:  # heard with one sound off: कासे for कैसे
            near = {key for sound, key in _SOUNDS.items() if sound[0] == _sound(word)[0] and _one_off(sound, _sound(word))}
            if len(near) == 1:
                return near.pop()
    return hinglish.text(word)


def _one_off(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


_SOUNDS: dict[str, str] = {}
#: English words that only sound like one of the list ("take" is not "thak")
_OTHER_WORDS = frozenset(["bool", "file", "them", "there", "their", "mean", "keys", "stopped", "take", "store", "tick", "dust", "soon", "quote", "seek", "thick", "peer", "theme", "team", "fear", "death", "hall", "tank"])


def keys(text: str) -> str:
    """The message as keys of the word list; words it doesn't have in Latin letters."""
    return " ".join(_key(w) for w in plain(text).split())


@lru_cache(maxsize=1024)
def _close_sound(word: str) -> str:
    """"kol", "अछा", "थीक" as they were meant."""
    from ..speech.hear import _sound

    sound = _sound(word)
    return next((w for w in (*_CLOSE, *_AROUND) if len(sound) >= 3 and _sound(w) == sound), word)


#: 0.8.6: "stop" the way it is said here, alone or twice: "ruk jao", "bas karo", "ruko ruko"
_HALT = re.compile(r"(?:(?:ok|okay|acha|achha|accha|chalo|haan|ab|yaar|bhai|please|plz|अच्छा|चलो|अब|यार|भाई|अछा|اچھا|چلو|اب|یار|بھائی) )*"
                   r"(?:(?:ruk|ruko|rukk?o+|rukiye|ruk ja|ruk jao|ruk jaao|ruk jaiye|bas|bass|bas kar|bas karo|bas kariye|bas kar do|bas kijiye|thehro|thahro|थम जाओ|रुक|रुको|रुकिए|रुक जा|रुक जाओ|रुक जाइए|बस|बस कर|बस करो|बस कीजिए|ठहरो|"
                   r"رک|رکو|رکیے|رک جا|رک جاؤ|رک جائیں|بس|بس کر|بس کرو|بس کریں|ٹھہرو)(?: (?:ab|yaar|bhai|please|plz|na|अब|यार|भाई|ना|اب|یار|بھائی|نا))*(?: |$))+")


def ends_call(text: str) -> bool:
    """"band karo", "bye", "hang up" said during a call, and nothing else ("post band karo" is an order)."""
    words = plain(text).split()
    if not words or len(words) > 10:
        return False
    if _HALT.fullmatch(" ".join(re.findall(r"[\w\u0900-\u0963\u0966-\u097f\u0610-\u061a\u0620-\u06d3]+", unicodedata.normalize("NFC", (text or "").lower())))):
        return True
    if _BYES.fullmatch(" ".join(words)) or re.fullmatch(r"((ok|okay|acha|theek hai|chalo) )*(khud\w?|kud\w?|all?ah?) h\w*(f|ph)\w*", keys(text)):  # "khuda hafiz", heard in many ways
        return True
    words = [w if w in _AROUND or w in _CLOSE else _close_sound(w) for w in words]
    left = [w for w in words if w not in _AROUND]
    if left and _BYES.fullmatch(" ".join(left)):
        return True
    kinds = [_CLOSE.get(w) for w in left]
    return None not in kinds and ("end" in kinds or "bye" in kinds)


_ENGLISH = _set("ok okay the i you he she we they is are am was were what who how why when where my your me a an of in on it this that hello hi hey yes no yeah sure sorry thanks thank bye good night morning more another "
               "joke jokes story song date time age day robot human stupid idiot smart clever cute beautiful happy angry sick fact facts color colour tip tips advice news weather match score cricket name main or please repeat again friend "
               "motivate motivation miss like love chat talk birthday funny answer riddle bore boring say said haha hahaha lol hehe")
_CLEARLY_ENGLISH = _set("the i you he she we they is are am was were what who how why when where my your me of it this that i'm do does did can will would please about tell give another")


def language(text: str, *, heard: str = "", setting: str = "same", before: str = "") -> str:
    """"en" or "hi": the language to answer in. ``before``: the one spoken until now, for words that could be either."""
    from .desi import is_desi

    if setting in ("english", "hindi"):
        return setting[:2] if setting == "english" else "hi"
    if re.search(r"[\u0900-\u097f\u0600-\u06ff]", text or "") or is_desi(text):
        return "hi"
    words = plain(text).split()
    if any(w in _KEY and w not in _ENGLISH for w in words) and sum(w in _CLEARLY_ENGLISH for w in words) < 2:
        return "hi"
    if heard in ("hi", "ur"):
        return "hi"
    if heard == "en" or any(w in _CLEARLY_ENGLISH for w in words) or len(words) > 3:
        return "en"
    return before or "en"


def shown(text: str, asked: str) -> str:
    """A Hindi answer in the letters the person writes in (Latin unless they wrote Devanagari)."""
    if not re.search(r"[\u0900-\u097f]", text) or re.search(r"[\u0900-\u097f]", asked or ""):
        return text
    line = hinglish.text(text)
    return re.sub(r"(^|[.!?…]\s+|“)([a-z])", lambda m: m[1] + m[2].upper(), line)


def voiced(line: str, female: bool) -> str:
    return re.sub(r"\{([^|{}]*)\|([^{}]*)\}", lambda m: m[2] if female else m[1], line)


def pick(topic: Topic, lang: str, said: list[str], female: bool) -> str:
    """One of its answers, not one of those said lately."""
    options = [voiced(line, female) for line in getattr(topic, lang)]
    fresh = [o for o in options if o not in said] or [o for o in options if o != (said[-1] if said else "")] or options
    return random.choice(fresh)


def my_name(text: str) -> str | None:
    said = " ".join(re.sub(r"[.!।۔,]", " ", text or "").split())
    for form in _MY_NAME:
        found = form.match(said)
        if found and found["n"].casefold() not in _NOT_A_NAME:
            given = found["n"]
            return given if any(c.isupper() for c in given) or not given.isascii() else given.title()
    return None


_MATH = {"plus": "+", "add": "+", "jama": "+", "jod": "+", "minus": "-", "ghata": "-", "times": "*", "into": "*", "multiplied": "*", "guna": "*", "zarab": "*", "x": "*", "×": "*", "divided": "/", "bhaag": "/", "taqseem": "/", "÷": "/",
         "प्लस": "+", "जोड़": "+", "जमा": "+", "माइनस": "-", "घटा": "-", "गुणा": "*", "भाग": "/", "इनटू": "*"}
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


#: "saat aathe", "aath satte": the times tables as they are learnt at school
_TABLES = {f: n for n, line in {2: "duni dooni doni दूनी دونی", 3: "tiya tiye tigune teeya tiyan तीया तिया तीन_का", 4: "chauk choke chawke chauka चौक चौके چوکے", 5: "panje panja pance पंजे पाँचे پنجے", 6: "chhakke chhake chakke chhak छक्के چھکے", 7: "satte sate saatte सत्ते सातें ستے", 8: "aathe athe atthe अट्ठे आठे آٹھے اٹھے", 9: "nawa naway nau_ke nahe नवाँ नौवें नम्मे نواں", 10: "dahaam daham dahai dahaye दहाम दहाई دہائی"}.items() for f in line.split()}


def _desi_sum(low: str) -> str:
    """"12 aur 15 jod do", "100 mein se 35 nikal do", "pachaas ka aadha", "aath satte": as signs between numbers."""
    from .controls import _NUMBERS

    more = {11: "gyarah gyaarah ग्यारह گیارہ", 13: "terah तेरह تیرہ", 14: "chaudah चौदह چودہ", 16: "solah सोलह سولہ", 18: "atharah अठारह اٹھارہ", 35: "paintees पैंतीस پینتیس", 70: "sattar सत्तर ستر", 75: "pachhattar पचहत्तर پچھتر", 80: "assi अस्सी اسی", 100: "sau so hundred सौ سو", 200: "do_sau", 500: "paanch_sau", 1000: "hazaar hazar हज़ार ہزار thousand"}
    names = {**_NUMBERS, **{w: n for n, line in more.items() for w in line.split()}}
    asked = re.search(r"kitn|कितन|کتن|how (much|many)|what|kya|क्या|کیا", low)
    if not asked:
        return low
    words = re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+(?:[\u0900-\u097f]*)|[\u0900-\u097f]+|[+*/×÷-]", low)
    line = [str(names[w]) if w in names and not (w in ("do", "दो", "دو", "so", "saath") and i and not words[i - 1].isdigit() and words[i - 1] not in ("aur", "और", "اور", "plus", "minus", "times", "guna")) else w for i, w in enumerate(words)]
    said = " ".join(line)
    n = r"(\d+(?:\.\d+)?)"
    if x := re.search(rf"{n} (?:ka|का|کا|of|half of) (aadh\w*|adh\w*|half|आधा|آدھا)", said) or re.search(rf"(half) of {n}", said):
        return f"what is {x[1] if x[1] != 'half' else x[2]} / 2"
    if x := re.search(rf"{n} (?:ka|का|کا) (?:double|dug\w*|do guna|दुगना|दोगुना|دگنا)", said):
        return f"what is {x[1]} * 2"
    if (x := re.search(rf"{n} (\S+)", said)) and x[2] in _TABLES and len(words) <= 9:
        return f"what is {x[1]} * {_TABLES[x[2]]}"
    if x := re.search(rf"{n} (?:mein |me |में |میں )?(?:se |से |سے ){n} (?:\S+ )?(?:nikal|nikaal|ghata|hata|minus|kam|निकाल|घटा|हटा|कम|نکال|گھٹا|کم|gaye|gaya|गए|گئے)", said) or re.search(rf"(?:take away|subtract) {n} from {n}", said):
        a, b = (x[2], x[1]) if x[0].startswith(("take", "subtract")) else (x[1], x[2])
        return f"what is {a} - {b}"
    if x := re.search(rf"{n} (?:aur|mein|me|me |and|में|और|اور|میں) {n} (?:ko )?(?:\S+ )?(?:jod|jama|mila|plus|add|जोड़|जमा|मिला|جوڑ|جمع|ملا)", said) or re.search(rf"(?:add|sum of) {n} (?:and|to|plus) {n}", said) or re.search(rf"{n} (?:aur|और|اور) {n} (?:kitn|कितन|کتن)", said):
        return f"what is {x[1]} + {x[2]}"
    return low


def sums(text: str) -> str | None:
    """"What is 12 times 8?" -> "96"; None when it is no sum."""
    low = _desi_sum(re.sub(r"(?<=\d),(?=\d{3})", "", (text or "").lower()))
    parts = re.findall(r"\d+(?:\.\d+)?|[+*/×÷-]|[^\W\d_\u0900-\u097f]+|[\u0900-\u097f]+", low)
    line = [w if re.fullmatch(r"\d+(?:\.\d+)?|[+*/-]", w) else _MATH.get(w, "") for w in parts]
    others = [w for w, k in zip(parts, line, strict=True) if not k]
    said = "".join(line)
    if len(others) > 6 or len(said) > 40 or not re.fullmatch(r"\d+(?:\.\d+)?(?:[+*/-]\d+(?:\.\d+)?)+", said):
        return None
    if re.search(r"\d-\d", re.sub(r"\s", "", low)) and not re.search(r"what|kitn|कितन|minus|=", low):
        return None  # a range or a phone number

    def value(node: ast.AST) -> float:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](value(node.left), value(node.right))
        raise ValueError
    try:
        result = value(ast.parse(said, mode="eval").body)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError):
        return None
    return f"{round(result, 4):g}" if abs(result) < 1e6 and result != int(result) else f"{int(result):,}" if result == int(result) else f"{result:,.2f}"


_DAYS = ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार")
_MONTHS = ("जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर")
_CLOCK = re.compile(r"(what|whats)( s| is)? (the )?time( is it)?( now)?|what time is it( now)?|(tell me )?the time")
_CLOCK_DESI = re.compile(r"(abhi )?(kya|kitna) (samay|v\w{1,4}t|w\w{1,4}t) (h\w{1,4}|raha)( h\w{1,3}| raha hai)?|((abhi|samay|kya|aaj|kitna|baje|hai|hua|raha|hue|ho|batao|bolo) )*(kitna baje|samay kya|kya samay|samay batao)( (hai|hain|hua|raha|rahe|ho|abhi|hue))*")
_DATE = re.compile(r"what (day|date) is (it|today)( today)?|(what( s| is) )?(today s|the) date( today)?|what( s| is) today")
_DATE_DESI = re.compile(r"(aaj )?(kya|kaun|kon ?sa|kaunsa) ?(sa )?(tareekh|din)( hai)?( aaj)?|aaj (ki |ka )?(tareekh|din) ?(kya|kaun ?sa|batao)?( hai)?|aaj (kaun ?sa|kya|kaun sa) (din|tareekh)( hai)?")


def clock(text: str, lang: str, now: datetime) -> str | None:
    said = bare(text)
    if any(_CLOCK.fullmatch(t) or _CLOCK_DESI.fullmatch(keys(t)) for t in said):
        if lang == "hi":
            part = "सुबह के" if 4 <= now.hour < 12 else "दोपहर के" if now.hour < 16 else "शाम के" if now.hour < 20 else "रात के"
            if now.hour < 4:
                part = "रात के"
            return f"अभी {part} {now.hour % 12 or 12} बजकर {now.minute} मिनट हुए हैं।" if now.minute else f"अभी {part} {now.hour % 12 or 12} बजे हैं।"
        return f"It's {now.hour % 12 or 12}:{now:%M} {'am' if now.hour < 12 else 'pm'}."
    if any(_DATE.fullmatch(t) or _DATE_DESI.fullmatch(keys(t)) for t in said):
        return f"आज {_DAYS[now.weekday()]} है, {now.day} {_MONTHS[now.month - 1]}।" if lang == "hi" else f"Today is {now:%A}, {now.day} {now:%B}."
    return None


def about_work(text: str) -> bool:
    return bool(_WORK.search(text or ""))


#: how people begin a sentence when they talk
_OPENING = re.compile(r"^((wait|stop|well|so|actually|hey|ok|okay|oh|um+|uh+|and|but|no|haha\w*|please|listen|by the way|you know|honestly|anyway|right|acha|accha|achha|are|arre|arey|yaar|suno|sun|chalo|haan|han|aur|to|toh|bhai|theek hai|"
                      r"अच्छा|अरे|यार|सुनो|चलो|हाँ|हां|हा|और|तो|भाई|ठीक है|रुको|اچھا|ارے|یار|سنو|چلو|ہاں|اور|تو|بھائی) )+")
_TRAILING = re.compile(r"( (please|yaar|na|yar|bhai|honestly|though|then|for me|today|now|bro|buddy|dear|यार|ना|भाई|یار|نا|بھائی))+$")


def bare(text: str) -> list[str]:
    """The sentence, and the sentence without "wait, …", "acha, …" before it and "please", "yaar" after it."""
    low = plain(text)
    return list(dict.fromkeys(t for t in (low, _OPENING.sub("", low), _TRAILING.sub("", low), _TRAILING.sub("", _OPENING.sub("", low))) if t))


def topic_of(text: str) -> Topic | None:
    if not plain(text) or len(plain(text).split()) > 14:
        return None
    for said in bare(text):
        desi = keys(said)
        for topic in TOPICS:
            if re.fullmatch(topic.english, said) or re.fullmatch(topic.desi, desi):
                return topic
    return None


_ASKED = {"tell", "notes", "how", "sad", "heard_sad", "heard", "talk", "tired", "fine", "eat", "motivate"}
_HEARD = {
    "open": {"en": ("I see! And how did that feel?", "Oh nice, tell me more.", "Mhm. And what's next?"),
             "hi": ("अच्छा! फिर क्या हुआ?", "हम्म, समझ {गया|गई}। और बताइए?", "ओह अच्छा! और आपको कैसा लगा?")},
    "sad": {"en": ("That's a lot to carry. One thing at a time; what could wait until tomorrow?", "I hear you. It's okay to slow down today.", "Thank you for telling me. What would make today a little easier?"),
            "hi": ("समझ {सकता|सकती} हूँ, ये आसान नहीं। एक एक करके करते हैं। कल के लिए क्या छोड़ा जा सकता है?", "सुन {रहा|रही} हूँ। आज थोड़ा धीरे चलना भी ठीक है।", "अच्छा किया जो बताया। आज का दिन थोड़ा हल्का कैसे हो?")},
}
_UNCLEAR = {"en": ("Sorry, I didn't get that. Can you say it another way?", "Hmm, that one went past me. Once more?"),
            "hi": ("माफ़ कीजिए, ये समझ नहीं आया। ज़रा दूसरे तरीक़े से बोलिए?", "हम्म, ये मेरे ऊपर से निकल गया। एक बार फिर?")}
_MORE_AI = {"en": "I know jokes, stories, riddles, the time and your videos by heart. To talk about anything at all, turn on “Local AI on this PC” in Connections. It's free.",
            "hi": "जोक, कहानी, पहेली, टाइम और आपके वीडियो के काम मुझे आते हैं। हर बात पर बातचीत के लिए Connections में “Local AI on this PC” चालू कर दीजिए, वो फ़्री है।"}


def unclear(lang: str, last: dict | None) -> dict:
    """Not understood, without a model: asks again; the second time in a row it says what would help."""
    again = (last or {}).get("topic") == "unclear"
    said = list((last or {}).get("said") or [])
    line = _MORE_AI[lang] if again and _MORE_AI[lang] not in said[-6:] else random.choice([x for x in _UNCLEAR[lang] if x not in said[-1:]])
    return {"text": line, "topic": "unclear", "said": [*said, line][-12:]}


def reply(text: str, *, lang: str, now: datetime, name: str, person: str = "", female: bool = False, last: dict | None = None) -> dict | None:
    """``{"text", "topic", "mood"}`` for ordinary talk, or None when this is for the rest of the Brain.

    ``last``: what the assistant said before, ``{"topic", "said": [...], "text"}``."""
    last = last or {}
    said, before = list(last.get("said") or []), last.get("topic") or ""
    if _WORK.search(text or "") or re.search(r"https?://", text or ""):
        return None

    def out(line: str, topic: str, mood: str = "") -> dict:
        return {"text": line, "topic": topic, "mood": mood, "said": [*said, line][-12:]}
    given = my_name(text) or next((n for t in bare(text) if (n := my_name(t))), None) if "?" not in text else None
    if given:
        given = " ".join(w.capitalize() for w in hinglish.text(given).split()) if re.search(r"[\u0900-\u097f]", given) else given
        return {**out(f"{given}! अच्छा नाम है, याद रखूँग{'ी' if female else 'ा'}। मैं {name} हूँ।" if lang == "hi" else f"Nice to meet you, {given}! I'll remember that. I'm {name}.", "met", "happy"), "person": given}
    told = clock(text, lang, now)
    if told:
        return out(told, "clock")
    total = sums(text)
    if total:
        return out(f"{total}।" if lang == "hi" else f"That's {total}.", "sum")
    low, desi = plain(text), keys(text)
    # what only makes sense after the last thing it said
    more = re.fullmatch(r"(tell me |say |give me )?(one more|another( one)?|again|more|next)( one)?( please)?", low) or re.fullmatch(r"(haan )?(ek )?aur( (ek|aur|joke|bhi|sunao|bolo|batao|sahi|kahani|paheli|fact|chahiye))*|phir (se )?sunao|dusra( sunao)?", desi)
    yes = re.fullmatch(r"(yes|yeah|yep|sure|ok|okay|please|go on|of course)( (please|sure|yes|go on|tell me))*", low) or re.fullmatch(r"haan( (haan|bolo|sunao|zaroor|bilkul|theek|hai|main))*|(bilkul|zaroor)|sunao|(theek hai )?(sunao|bolo)", desi)
    if before in ("joke", "laugh", "fact", "riddle", "story") and len(desi.split()) <= 5 and re.search(r"\b(aur|phir|dusra)\b", desi) and re.search(r"\b(sunao|bolo|batao|sahi|ek)\b", desi):
        more = True  # "haan, ek aur sunao", heard more or less
    if before in ("joke", "laugh", "fact", "riddle", "answer", "story", "bored") and (more or yes):
        topic = _BY_KEY["joke" if before in ("laugh", "bored") else "riddle" if before == "answer" else before]
        return out(pick(topic, lang, said, female), topic.key, topic.mood)
    if said and re.fullmatch(r"(what|pardon|sorry what|come again|say (that|it) again|repeat( that| it)?|what did you say|i didn t (hear|get|understand) (that|you|it))( please)?", low) or (
            said and re.fullmatch(r"kya( kaha( tum)?)?|(kya|tum) kya kaha|phir (se )?(bolo|kaha|kaho|batao)|(main |mujhe )?(samajh|samjha|sun)\w* nahi (aaya|aayi|aya|hai|diya)?", desi)):
        return out(said[-1], before)
    if before == "riddle" and said:
        riddles = [voiced(r, female) for r in getattr(_BY_KEY["riddle"], "hi" if re.search(r"[\u0900-\u097f]", said[-1]) else "en")]
        solution = _ANSWERS["hi" if re.search(r"[\u0900-\u097f]", said[-1]) else "en"][riddles.index(said[-1])] if said[-1] in riddles else ""
        if solution and len(low.split()) <= 8 and not topic_of(text):
            core = set(plain(hinglish.text(re.split(r"[!।.]", solution)[0])).split()) - {"a", "an", "aur", "apka", "aapka"}
            english = {"तौलिया": "towel", "तवा": "roti", "गूँज": "echo goonj", "आपका": "naam name"}.get(solution.split()[0].strip("!"), "")
            right = bool((core | set(english.split())) & set((low + " " + desi + " " + hinglish.text(low)).split()))
            gave_up = re.search(r"\b(answer|give up|don t know|dont know|no idea|tell me|what is it)\b", low) or re.search(r"\b(jawab|pata|haar|bolo|batao|nahi)\b", desi)
            if right:
                return out(("वाह, बिल्कुल सही! एक और?" if lang == "hi" else "Yes! You got it. One more?"), "answer", "happy")
            return out(solution if gave_up else (f"हम्म, नहीं। जवाब है: {solution}" if lang == "hi" else f"Good try! It's: {solution}"), "answer", "happy")
    topic = topic_of(text)
    if topic is None and re.search(r"^(mera naam|my name)\b", desi) and re.search(r"[?؟]\s*$", text) and len(desi.split()) <= 5:
        topic = _BY_KEY["name_me"]
    if topic is None and before and re.fullmatch(r"(no|nope|nah|nothing|not really|nothing much|no thanks)( (no|thanks|thank you|nothing))*", low) or topic is None and before and re.fullmatch(r"(nahi|kuch|bas)( (nahi|kuch|bas|khaas|hai))*", desi):
        return out(random.choice(("ठीक है! जब मन हो बोलिए, मैं यहीं हूँ।", "अच्छा, कोई बात नहीं। मैं यहीं हूँ।") if lang == "hi" else ("Okay! I'm right here whenever you like.", "Alright. Just say the word.")), "ok")
    if topic is None:
        # It asked how you are, what happened…: whatever comes back is an answer, not an order.
        if before in _ASKED and len(low.split()) >= 2 and not re.search(r"[?؟]\s*$", text) and not re.match(r"(what|who|how|why|when|where|can|could|do|does|is|are|will)\b|kya\b|kaun|kab\b|kahan", low + " "):
            kind = "sad" if before in ("sad", "heard_sad") else "open"
            options = [voiced(x, female) for x in _HEARD[kind][lang]]
            return out(random.choice([o for o in options if o not in said] or options), "heard_sad" if kind == "sad" else "heard", "worried" if kind == "sad" else "happy")
        return None
    if topic.key == "fine" and before != "how" and len(low.split()) <= 2 and not re.search(r"\b(i|main|mera)\b", low + " " + desi):
        topic = _BY_KEY["ok"]  # "acha", "theek hai", "great" is an answer to how it is only when that was asked
    if topic.key == "name_me":
        if lang == "hi":
            return out(f"आपका नाम {person} है। भूल{'ूँगी' if female else 'ूँगा'} थोड़ी!" if person else "आपने अभी तक बताया नहीं। क्या नाम है आपका?", "name_me", "happy")
        return out(f"You're {person}. How could I forget!" if person else "You haven't told me yet. What's your name?", "name_me", "happy")
    return out(pick(topic, lang, said, female), topic.key, topic.mood)
