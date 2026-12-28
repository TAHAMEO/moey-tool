"""Hindi captions the way people type them: "नहीं, यह मुश्किल है" → "nahi, yeh mushkil hai" (0.8.4).

Rules for the letters and the vowel nobody says, and a list of the words everybody spells one way. Only the
captions change; the transcript stays as it was heard. English words the recogniser wrote in Devanagari
(वीडियो, चैनल) come back in English."""

from __future__ import annotations

import re
import unicodedata

from . import loanwords

_CONSONANTS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ",
                       ["k", "kh", "g", "gh", "n", "ch", "chh", "j", "jh", "n", "t", "th", "d", "dh", "n", "t", "th", "d", "dh", "n", "p", "ph", "b", "bh", "m", "y", "r", "l", "v", "sh", "sh", "s", "h", "l"], strict=True))
_DOTTED = {"क": "q", "ख": "kh", "ग": "gh", "ज": "z", "फ": "f", "ड": "d", "ढ": "dh"}
_VOWELS = dict(zip("अआइईउऊएऐओऔऋऑऍ", ["a", "aa", "i", "ee", "u", "oo", "e", "ai", "o", "au", "ri", "o", "e"], strict=True))
_SIGNS = dict(zip("ािीुूेैोौृॉॅ", ["a", "i", "i", "u", "oo", "e", "ai", "o", "au", "ri", "o", "e"], strict=True))
_DOT = "\u093c"
_HALT = "\u094d"

#: The words whose usual spelling the rules don't give.
_WORDS: dict[str, str] = {}
for _line in """
मिनट minute|घंटा ghanta|घंटे ghante|नहीं nahi|है hai|हैं hain|में mein|मैं main|मैंने maine|और aur|यह yeh|ये ye|वह woh|वो wo|क्या kya|क्यों kyun|क्योंकि kyunki|की ki|कि ki|के ke|का ka
को ko|भी bhi|ही hi|से se|ने ne|तो to|जो jo|बहुत bahut|हिंदी Hindi|हिन्दी Hindi|उर्दू Urdu|देश desh|रहा raha|रही rahi|रहे rahe|आप aap|आपको aapko|आपका aapka|आपके aapke|आपकी aapki
लोग log|लोगों logon|वहां wahan|वहाँ wahan|यहां yahan|यहाँ yahan|कहां kahan|कहाँ kahan|जहां jahan|जहाँ jahan|पर par|एक ek|कर kar|करना karna|करते karte|करता karta|करती karti|करो karo|करें karein
हम hum|हमें humein|हमारा hamara|हमारे hamare|हमारी hamari|तुम tum|तू tu|मुझे mujhe|मुझको mujhko|मेरा mera|मेरी meri|मेरे mere|काम kaam|कम kam|नाम naam|बात baat|साथ saath|हाथ haath|बाद baad
साल saal|दिन din|रात raat|आज aaj|कल kal|अब ab|कब kab|जब jab|तब tab|सब sab|कुछ kuch|कोई koi|किसी kisi|कैसे kaise|कैसा kaisa|ऐसे aise|ऐसा aisa|जैसे jaise|वैसे waise
सीखना seekhna|सीखने seekhne|सीखेंगे seekhenge|सीख seekh|अच्छा accha|अच्छी acchi|अच्छे acche|सच sach|पैसा paisa|पैसे paise|दोस्त dost|दोस्तों doston|भाई bhai|हूँ hoon|हूं hoon|हो ho|था tha|थी thi|थे the
हुआ hua|हुई hui|हुए hue|गया gaya|गई gayi|गए gaye|लिए liye|लिये liye|दिया diya|लिया liya|किया kiya|चाहिए chahiye|सकते sakte|सकता sakta|सकती sakti|जाता jata|जाती jati|जाते jate
आता aata|आती aati|आते aate|आना aana|जाना jana|हां haan|हाँ haan|ना na|न na|फिर phir|सिर्फ sirf|ज़्यादा zyada|ज्यादा zyada|ज़रूर zaroor|जरूर zaroor|ज़िंदगी zindagi|जिंदगी zindagi|ज़िन्दगी zindagi
पहले pehle|पहला pehla|पहली pehli|कहना kehna|रहना rehna|शहर shehar|यार yaar|बनाना banana|बनाते banate|देखो dekho|देखिए dekhiye|नमस्ते namaste|शुक्रिया shukriya|धन्यवाद dhanyavaad|मतलब matlab|वक़्त waqt|वक्त waqt|समय samay
वीडियो video|विडियो video|चैनल channel|सब्सक्राइब subscribe|लाइक like|शेयर share|कमेंट comment|यूट्यूब YouTube|इंस्टाग्राम Instagram|फेसबुक Facebook|मोबाइल mobile|फोन phone|फ़ोन phone|इंटरनेट internet|कंप्यूटर computer|बिजनेस business|बिज़नेस business
ऑनलाइन online|वेबसाइट website|ऐप app|टीम team|कंपनी company|मार्केट market|मार्केटिंग marketing|क्लाइंट client|प्रॉब्लम problem|टाइम time|लाइफ life|स्टार्ट start|गेम game|टॉपिक topic|कॉल call|डॉक्टर doctor|स्कूल school|कॉलेज college
काफी kaafi|काफ़ी kaafi|जादू jaadu|दरवाजा darwaza|दरवाज़ा darwaza|इज्जत izzat|इज़्ज़त izzat|महंगा mehnga|महंगी mehngi|महंगे mehnge|साड़ी saree|ताकत taakat|ताक़त taakat|राज raaz|राज़ raaz|मज़ा maza|मजा maza|मज़े maze|मजे maze|नज़र nazar|नजर nazar|ज़मीन zameen|जमीन zameen|मज़ेदार mazedaar|मजेदार mazedaar
मेहनत mehnat|हार haar|पानी paani|तरीका tareeka|तरीके tareeke|वाला wala|वाले wale|वाली wali|वालों walon|भूलना bhulna|भूल bhool|सवाल sawaal|जवाब jawab|दुनिया duniya|खुद khud|ख़ुद khud|मुफ़्त muft|मुफ्त muft|इस्तेमाल istemal|प्रोजेक्ट project|शो show|सुनो suno|सोचो socho|चलो chalo|याद yaad|प्यार pyaar|खाना khana|घर ghar|दिमाग dimaag|दिमाग़ dimaag|आसान aasaan|मुश्किल mushkil|फायदा fayda|फ़ायदा fayda|गलत galat|ग़लत galat|गलती galti|ग़लती galti|शुरू shuru|खत्म khatam|ख़त्म khatam|सफल safal|सफलता safalta|लेकिन lekin|अगर agar|मगर magar|बिल्कुल bilkul|हमेशा hamesha|कभी kabhi|अभी abhi|सही sahi|बड़ा bada|बड़ी badi|बड़े bade|छोटा chhota|छोटी chhoti|छोटे chhote|नया naya|नई nayi|नए naye
सब्सक्राइबर subscriber|ऑल all|मिलियन million|लाख lakh|हज़ार hazaar|बिल bill|बेस्ट best|द the|एग्ज़ाम exam|इंटरव्यू interview|मैच match|ट्रिप trip|फ़्लाइट flight|अपॉइंटमेंट appointment|मीटिंग meeting|पार्टी party|शादी shaadi|रिज़ल्ट result|लक्ष्य goal|सिंगर singer|पासवर्ड password|कार्ड card|कोड code|नंबर number|डिश dish|फ़िल्म film|गेम game|लाइन line|सोशल social|बहन behen
जोक joke|जोक्स jokes|वाई wi|फ़ाई fi|कनेक्शन connection|केक cake|बॉस boss|हुक hook|कट cut|कीजिए kijiye|कीजिये kijiye|लीजिए lijiye|दीजिए dijiye|पीजिए peejiye|बोलिए boliye|बताइए bataiye|सुनाइए sunaiye|रहिए rahiye|रुकिए rukiye|होइए hoiye|सोचिए sochiye|छोड़िए chhodiye|चलिए chaliye|सोइए soiye|डालिए daliye|चुनिए chuniye|झपकाइए jhapkaiye
अरे arre|वाह wah|बोर bore|जन्मदिन janamdin|क्लिपफ़ोर्ज CLIPFORGE|रेंडर render|परफ़ेक्ट perfect|ज़ीरो zero|स्क्रीन screen|रिकॉर्ड record|बजकर bajkar|प्रतिशत percent|इंसान insaan|साफ़ saaf|ठीक theek|पास paas|तार taar|बारे baare|नाराज़ naaraz|मज़ाक mazaak|कमाल kamaal|आँखें aankhein|ख़राब kharab|ग़लत galat|मौसम mausam|ख़बरें khabrein|प्रोग्राम program|कंप्यूटर computer|मूड mood|कोड code|वर्ज़न version
टीचर teacher|होमवर्क homework|मोबाइल mobile|चार्जिंग charging|डॉक्टर doctor|ऑटो auto|ऑक्टोपस octopus|स्ट्रॉबेरी strawberry|बेरी berry|दिसंबर December|नवंबर November|अक्टूबर October|सितंबर September|अगस्त August|जुलाई July|जून June|मई May|अप्रैल April|मार्च March|फ़रवरी February|जनवरी January|टाइम time|ड्यूटी duty|ऐप app|फ़ोन phone|कॉल call|बिल्कुल bilkul|साँस saans|आराम aaram|ख़ुश khush|शुक्रवार Shukrawar|सोमवार Somwar
अहमद Ahmad|एहमद Ahmad|मोहम्मद Mohammad|मुहम्मद Muhammad|अब्दुल Abdul|अहद Ahad|हसन Hasan|हुसैन Hussain|फ़ातिमा Fatima|राहुल Rahul|राजू Raju|सेकंड second|बाय bye|बार baar|तरीक़े tareeqe|माफ़ maaf|ऊपर upar|लीजिएगा lijiyega|रखिएगा rakhiyega|सुनाऊँ sunaun|बताऊँ bataun|पूछूँ poochhoon
शॉर्ट्स Shorts|इंग्लिश English|डब dub|खोलिए kholiye|आवाज़ awaaz|अनुवाद anuvaad|अकाउंट account|शॉर्ट Short|व्हाट्सऐप WhatsApp|टेलीग्राम Telegram|यूट्यूब YouTube|इंस्टाग्राम Instagram|एआई AI|मॉडल model|क्वालिटी quality|डाउनलोड download|पोस्ट post|चेक check|शेड्यूल schedule|कंपोज़ compose|फ़्रेम frame|इंटरनेट internet
कैप्शन captions|मीम meme|गर्म garam|मेरे mere|स्टिकर sticker|स्टाइल style|साउंड sound|इफ़ेक्ट effects|सेटिंग्स settings|सेटिंग setting|एनिमेशन animation|एनिमेटेड animated|सीन scene|आइकन icons|ट्रांज़िशन transitions|कैमरे camera|हरकत harkat|बैकग्राउंड background|ब्लर blur|फ़ोकस focus|रिऐक्शन reaction|कार्ड cards|बी-रोल B-roll|प्रोग्रेस progress|बार baar|स्प्लिट split|स्क्रीन screen|लुक look|सिनेमैटिक cinematic|मूडी moody|ब्लैक black|वाइट white|एंड and|टेम्पलेट template|टेम्पलेट्स templates|शेड्यूल schedule|कनेक्शन connections|कंप्यूटर computer|इंस्टॉल install|डाउनलोड download|मॉडल model|पेज page|टेस्ट test|कैंसिल cancel|सजावट sajawat|बदलाव badlaav|वापस wapas|पिछला pichhla|रंग rang|वीडियो video|ज़ूम zoom|म्यूज़िक music|म्यूजिक music|असिस्टेंट assistant|बातचीत baatcheet|गपशप gupshup|बातें baatein|फ़्री free|चालू chaalu|खुलकर khulkar|चुनकर chunkar|क्लिप clip|पोस्टिंग posting|वक़्त waqt|बाक़ी baaki|मंज़ूरी manzoori|हाल haal|चाल chaal|चाय chai|मरीज़ mareez|मीठी meethi|जाएगा jayega|जाएगी jayegi|जाएँ jayein|हम्म hmm|एकदम ekdum|सारा saara|शुरू shuru|लिस्ट list|एडिट edit|एडिटिंग editing|नमस्ते namaste|सुप्रभात suprabhat
फ़ाइल file|फ़ाइलें files|फ़ाइलों files|पीसी PC|टाइटल title|बटन button|टिकटॉक TikTok|प्लेटफ़ॉर्म platform|प्लेटफ़ॉर्म्स platforms|अपलोड upload|फ़ोटो photo|फोटो photo|प्राइवेट private|पब्लिक public|फ़ेसबुक Facebook|माइक mic|मैक Mac|लिनक्स Linux|विंडोज़ Windows|स्ट्रीम stream
क्लिक click|मेन्यू menu|मीम्स memes|व्यूज़ views|व्यूअर viewer|जीबी GB|एमबी MB|फ़ोल्डर folder|फ़ोल्डर्स folders|रिकॉर्डिंग recording|लोगो logo|गूगल Google|साइन sign|ब्राउज़र browser|ग्राफ़िक्स graphics|ग्राफ़ graph|मैसेज message|डबिंग dubbing|क्लिप्स clips|साइट site|साइटें sites|लाइव live
लैपटॉप laptop|सेव save|वर्ज़न version|डिस्क disk|वॉइस voice|ओवर over|साइज़ size|टैग tag|हैशटैग hashtag|कॉपी copy|टेक्स्ट text|स्टोरी story|डॉलर dollar|टैब tab|ऐप्स apps|सर्विस service|ट्विच Twitch|वीमियो Vimeo|टिक tick|रोल roll|गेमप्ले gameplay|कवर cover|पोस्टर poster
वायरल viral|इनबॉक्स inbox|रील reel|रील्स reels|पब्लिश publish|पब्लिशिंग publishing|स्पैम spam|स्कैन scan|फ़ुल full|ऑटोमेशन automation|कैंसल cancel|बैकअप backup|अपडेट update|सर्वर server|लेक्चर lecture|गेमिंग gaming|इमरजेंसी emergency|डिज़ाइन design|कैमरा camera|डिफ़ॉल्ट default
पिंटरेस्ट Pinterest|सबटाइटल subtitle|एरर error|रिपोर्ट report|एडिटर editor|स्टूडियो studio|चैप्टर chapter|माउस mouse|पैकेज package|एक्स X|मेंबर member|मेंबर्स members|पेपरक्लिप paperclip|पॉपिन्स Poppins|इमोजी emoji|कॉपीराइट copyright|लेवल level|टेबल table|डिस्क्रिप्शन description
मैगज़ीन magazine|क्वोट quote|थंबनेल thumbnail|डिलीट delete|रिसर्च research|फ़ोर्स force|प्रोफ़ेशनल professional|फ़ेल fail|रैम RAM|एक्सपोर्ट export|इंस्टॉलर installer|स्किल्स Skills|कॉमेडी comedy|लाइट light|डार्क dark|मीडिया media|लाइब्रेरी library|एक्स्ट्रा extra|ब्रेन Brain|चैट Chat
सेटअप setup|फ़ाउंडर founder|पॉडकास्ट podcast|व्लॉग vlog|टाइमलाइन timeline|पॉज़ pause|ब्रेक break|नेटवर्क network|क्लॉड Claude|डैशबोर्ड Dashboard|कोटा quota|पैसिफ़िक Pacific|डुएट duet|रेडिट Reddit|डेलीमोशन Dailymotion|ड्राइव drive|स्लाइड slide|फ़्रैक्शन fraction|गाइड guide|सेशन session
सिस्टम system|ईमेल email|क्रॉस cross|अनलिस्टेड unlisted|पेपर paper|एचडी HD|कार car|मेमोरी memory|एडमिन admin|पैटर्न pattern|स्ट्रैटेजी strategy|प्रोसेसर processor|हूश whoosh|सेटिंग्ज़ settings|विंडो window|कीबोर्ड keyboard|पासवर्ड password|लॉगिन login|जानकारी jaankari|गड़बड़ gadbad
""".strip().splitlines():
    for _pair in _line.split("|"):
        _hindi, _latin = _pair.rsplit(" ", 1)
        _WORDS[unicodedata.normalize("NFC", _hindi)] = _latin
#: the same words typed without the dot ("फाइल" for "फ़ाइल")
_UNDOTTED = {unicodedata.normalize("NFC", unicodedata.normalize("NFD", w).replace(_DOT, "")): latin for w, latin in _WORDS.items() if _DOT in unicodedata.normalize("NFD", w)}


#: "फ" without its dot is an f in most words people say today (काफी, सफर, माफ), but not in these.
_PH = re.compile("फल|फ[ूुँंो]+[लटकंड]|फिर|फै?ेल|फैल|फट|फाट|फाड़|फेंक|फेक|फँस|फंस|फांस|फांद|फावड़|फेर|फिसल|फन|फीका|फड़|गुफा|फागु")


def known(text: str) -> str:
    """The usual spelling of a word on the list ("अपलोड": upload), or nothing."""
    whole = unicodedata.normalize("NFC", text)
    return _WORDS.get(whole) or _UNDOTTED.get(whole) or ""


def word(text: str) -> str:
    whole = unicodedata.normalize("NFC", text)
    if usual := known(whole):
        return usual
    if meant := loanwords.english(whole):  # 0.10.0: सैटेलाइट: satellite, not saitelait
        return meant
    if len(whole) > 3 and whole.endswith("कर") and whole[-3] != _HALT:  # देखकर: dekhkar, not dekhakar
        return word(whole[:-2]) + "kar"
    letters: list[str] = []
    if not _PH.search(whole):
        text = unicodedata.normalize("NFC", text).replace("फ", "फ़").replace("फ़़", "फ़")
    for ch in unicodedata.normalize("NFD", text).replace("ज्ञ", "ग्य"):  # वैज्ञानिक: vaigyanik
        if ch == _DOT and letters:
            letters[-1] += ch
        elif ch not in "\u200c\u200d":
            letters.append(ch)
    sounds: list[tuple[str, bool]] = []  # (letters, followed by the vowel that isn't written)
    for n, ch in enumerate(letters):
        after = letters[n + 1] if n + 1 < len(letters) else ""
        if ch[0] in _CONSONANTS:
            latin = _DOTTED.get(ch[0], _CONSONANTS[ch[0]]) if ch.endswith(_DOT) else _CONSONANTS[ch]
            if ch == "व" and n > 0 and letters[n - 1] == _HALT:
                latin = "w"
            sounds.append((latin, after not in _SIGNS and after != _HALT))
        elif ch in _VOWELS:
            sounds.append((_VOWELS[ch] if n == 0 else {"आ": "a", "ई": "i"}.get(ch, _VOWELS[ch]), False))      # पढ़ाई: padhai
        elif ch in _SIGNS:
            sounds.append((_SIGNS[ch], False))
        elif ch in "ंँ":
            sounds.append(("m" if after and after[0] in "पफबभम" else "n", False))
        elif ch == "ः":
            sounds.append(("h", False))
        elif ch != _HALT:
            sounds.append((ch, False))
    out: list[str] = []
    for n, (latin, vowel) in enumerate(sounds):
        last = n == len(sounds) - 1
        spoken_after = n + 2 < len(sounds) and sounds[n + 2][0][0] in "aeiou" and not sounds[n + 1][1] and sounds[n + 1][0][0] not in "aeiou"
        silent = last and n > 0 or (n > 0 and spoken_after and out[-1][-1:] in "aeiou")
        out.append(latin + ("a" if vowel and not silent else ""))
    return re.sub(r"([iu])e(n?)$", r"\1ye\2", re.sub(r"(?<=a)e(?=n?g|$)", "ye", "".join(out)))  # लिखिए: likhiye, जाएँगे: jayenge


def text(line: str) -> str:
    """A line with every Devanagari word in Latin letters; everything else stays."""
    line = re.sub(r"[\u0900-\u0963\u0970-\u097f\u200c\u200d]+", lambda m: word(m[0]), line)
    return line.replace("।", ".").replace("॥", ".").translate(str.maketrans("०१२३४५६७८९", "0123456789"))


def words(spoken: list[dict]) -> list[dict]:
    """The transcript's words for the captions: Hindi in Latin letters, each sentence with a capital."""
    if not any("\u0900" <= ch <= "\u097f" for w in spoken for ch in w.get("text", "")):
        return spoken
    out, begins = [], True
    for w in spoken:
        shown = text(w["text"])
        if begins and shown[:1].islower():
            shown = shown[0].upper() + shown[1:]
        begins = shown.rstrip("\"')")[-1:] in ".?!"
        out.append({**w, "text": shown})
    return out
