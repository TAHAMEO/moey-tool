"""0.8.6: every switch and slider by voice, and the assistant's own switch: "so jao", "apna naam sunna shuru karo", "caption ka font
Poppins kar do", "music thoda kam karo", "autopilot chalu karo".

:func:`power` says whether the assistant itself is switched on, off or told to be quiet. :func:`read` turns one clear wish in English,
Hindi, Urdu or Hinglish into settings. Words are matched by how they sound, so any script and any everyday spelling will do ("awaz",
"aavaaz", "आवाज़", "آواز" are one word). A question, a wish about one clip or one video, or anything unclear is None and goes on to the rest
of the Brain. Nothing here posts, deletes or spends.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from ..speech.hear import _sound

# ------------------------------------------------------------------ words
_LEX = {
    # doing
    "OFF": "off band bandh bund disable disabled deactivate stop kill mute khatam khatm rok roko rokdo rukwa ऑफ بند روک روکو ختم آف बंद बन्द बंध रोको रोक रोकदो खत्म ऑफ़ रुक quit stopped",
    "GONE": "hatao hata hatado hatana hataya hatwa nikal nikalo nikaal nikaalo remove removed delete without bina mita mitao clean cleanup clear saaf safai drop lose ہٹاؤ ہٹا ہٹانا ہٹایا نکالو نکال بغیر صاف مٹا हटाओ हटा हटाना हटाया हटादो निकालो निकाल बिना साफ़ साफ मिटा हटे nikaldo nikaalna rid skip exclude ditch",
    "ON": "on chalu chaalu shuru start enable enabled activate activated lagao laga lagado lagaya lagana lagwa add daalo dalo daal dal daldo use chalao chala jagao jaga ऑन चालू شروع چالو لگاؤ لگا لگایا ڈالو ڈال آن چلاؤ چلا लगाओ लगा लगाया लगाना डालो डाल चलाओ चला ऑन चालू शुरू daala daali back-on turnon",
    "NOT": "mat nahi nahin nhi na no not dont don't doesnt doesn't never nahin mut مت نہیں نہ नहीं मत ना",
    "UP": "zyada ziyada jyada zyaada jada badhao badha badhado barha barhao louder loud more increase raise higher high extra tez tezz tej unchi oonchi uncha oonchaa upar زیادہ بڑھاؤ بڑھا بڑھادو تیز اونچی اونچا ज़्यादा ज्यादा बढ़ाओ बढ़ा तेज़ ऊँचा ऊँची ऊंची अधिक up crank boost barhaao barhana badhana way",
    "DOWN": "kam kum ghatao ghata ghatado lower less fewer reduce decrease quieter dheema dheemi dheeme dhima dhimi dhire dheere dhire-dhire halka halki halke softer soft aahista ahista कम کم گھٹاؤ گھٹا ہلکا ہلکی ہلکے دھیما دھیمی آہستہ دھیرے घटाओ घटा हल्का हल्की हल्के हलका धीमा धीमी धीरे down gentle lighter",
    "BIT": "thoda thodi thora thori little bit slightly zara jara ذرا تھوڑا تھوڑی थोड़ा थोड़ी ज़रा",
    "VERY": "bahut bohot bohat boht bilkul poora puri pura completely totally fully full entirely بالکل بہت پورا پوری बिल्कुल बिलकुल बहुत पूरा पूरी फ़ुल फुल فل",
    "SET": "karo kardo kar karna karen karein karde krdo kro kr kijiye kijiyega rakho rakh rakhna rakhna rakhein rakhiye do dedo dena de set make change badlo badal badaldo switch turn put keep give banao bana banado banaya karwa karwao hona chahiye chahie chaiye want need use likho likh likhna likha  करो कर करदो करना करें कीजिए रखो रख रखना दो दे देना दीजिए बदलो बदल बनाओ बना बनाया चाहिए लिखो लिख होना hue huye ہوئے हुए likhe likhi لکھے लिखे karke chaahiye"
           " diya dia diye liya liye lo lena dete deta dein de-diya kijie rakha rakhe rakhi nikala nikali banaye banayi aane aana aani wants would i'd love prefer दिया दिये लिया लो लेना करूँ दें रखा रखे आने चाहिये चाहिएं بنایا دیا لیا لو لینا کیا چاہئے چاہئیں چاہیئے چاہیں آنے کرو کر کردو کرنا کریں رکھو رکھ رکھنا دو دے دینا بدلو بدل بناؤ بنا چاہیے لکھو لکھ ہونا",
    "EVERY": "har hamesha every each always default har-ek roz usually aage aagay agey now-on ab-se future sab saare saari sabhi all everything sab-kuch poore ہر ہمیشہ سب سارے ساری سارا سبھی ہمیشہ saara sara हर हमेशा सब सभी सारे सारी सारा",
    "THIS": "is iss isme ismein this isi iski iska iske isko yeh ye yahi اس یہ اسی اسکی اسکا इस इसकी इसका इसके इसमें इसको ये यह",
    "KEEP": "chhodo chodo chhod chod chhor chor rehne rahne leave छोड़ छोड़ो چھوڑ چھوڑو رہنے",
    "CUT": "kaato kato kaat kat katna kaatna kaata kata kaatke cut cuts cutting trim काट काटो काटना کاٹو کاٹ کاٹنا",
    # the assistant itself
    "MIC": "mic mike maik microphone mikrofon माइक माइक्रोफ़ोन مائیک مائک مائکروفون kaan ears کان",
    "LISTEN": "sun suno sunna sunno sunte sunta sunti sunoge sunna sunni sunne listen listening hear hearing सुनना सुनो सुन सुनते सुनता सुनती सुनने سننا سنو سن سنتے سنتا سننے sunna sunne sun-liya",
    "NAME": "naam nam name نام नाम",
    "SLEEP": "so sojao soja sojaao soye sona sone sleep sleeping सो सोजा सोना सोने سو سوجاؤ سونا سونے nap neend نیند aaraam aram آرام rest सो सोजा सोना आराम soye soja soti सोए",
    "GO": "ja jao jaao jaana jana jaaye jaiye jaye ho hoja hojao hojaao raho raha rahe rahna rehna go جاؤ جا جائے ہو ہوجاؤ رہو جانا हो जाओ जा रहो जाओ जा जाइए हो रहो होजाओ",
    "WAKE": "jaag jag jaago jago jagjao uth utho wake جاگ جاگو اٹھ اٹھو जाग जागो उठ उठो uthna uthana jagna उठना اٹھنا",
    "SPEAK": "bol bolo bolna bolkar bolke bolte bolta bolti boliye speak speaking spoken talk talking say बोल बोलो बोलना बोलकर बोलते بول بولو بولنا بولتے بولکر bola boli bolun bolu بولا बोला बोलूँ sunao sunaao सुनाओ سناؤ",
    "TALK": "baat baatein baatcheet baatcheat chat conversation بات باتیں बात बातें",
    "ANSWER": "jawab jawaab javab jawabs answer answers reply replies respond जवाब جواب",
    "QUIET": "chup chupchap chupp khamosh silent silently quiet mute shant चुप ख़ामोश चुपचाप शांत چپ خاموش",
    "WRITE": "likh likho likhkar likhke likhna write writing text written लिख लिखो लिखकर लिखना لکھ لکھو لکھکر لکھنا likha",
    "ONLY": "sirf only just bas keval सिर्फ़ केवल صرف बस",
    "SELF": "khud khudse yourself apne-aap apneaap apne aap itself automatically ख़ुद خود",
    "YOU": "tum tu tumhari tumhara aap apni apna apne you your تم آپ اپنی اپنا اپنے तुम आप अपनी अपना अपने",
    "ME": "mujhse mujse mujhe me humse hamse مجھ مجھے مجھسے ہم मुझसे मुझे",
    "TELL": "batao bata batana bataya batate batado inform notify tell alert notification notifications khabar خبر بتاؤ بتانا بتا बताओ बताना बता bataya बताया بتایا",
    "VOICE": "awaaz awaz avaaz aavaaz aawaaz aawaz voice voices vois آواز آوازیں आवाज़",
    "MALE": "male mard mardana mardon ladka ladke larka larke aadmi admi man mans man's boy boy's boys guy guys masculine मर्द मर्दाना लड़के लड़का आदमी لڑکے لڑکا مرد مردانہ آدمی",
    "FEMALE": "female aurat aurton zanana ladki ladkee larki ladkiyon woman womans woman's lady lady's girl girl's girls feminine औरत लड़की ज़नाना عورت لڑکی زنانہ",
    "HINDI": "hindi हिंदी हिन्दी ہندی urdu उर्दू اردو",
    "ENGLISH": "english angrezi angreji inglish इंग्लिश अंग्रेज़ी انگلش انگریزی",
    "SAME": "dono jisme jis jismein same both جس دونوں",
    "SPEED": "speed raftaar raftar speeds रफ़्तार स्पीड رفتار سپیڈ اسپیڈ",
    "FAST": "fast faster quick quickly jaldi jaldii tezi tez tezz tej speedy तेज़ जल्दी فاسٹ تیز جلدی tezi-se",
    "SLOW": "slow slower slowly dheere dhire dheerey aahista ahista aaram-se धीरे धीमे آہستہ دھیرے sust thehar theher ruk-ruk ठहर ٹھہر aaraam-se",
    "NORMAL": "normal normally aam usual regular नॉर्मल नार्मल نارمل",
    "MIDDLE": "beech bich darmiyan interrupt interrupted interrupting interruption tok tokna toko tokne kaatna بیچ درمیان ٹوک बीच टोक टोकना",
    "MEMORY": "yaad yad remember remembering memory yaaddasht याद یاد یادداشت",
    "FINISH": "khatam pura poora complete completed done finish finished finishes ready taiyar tayyar ban ख़त्म पूरा तैयार ختم پورا تیار مکمل",
    # the video
    "CLIP": "clip clips klip klips क्लिप क्लिप्स کلپ کلپس",
    "SHORT": "short shorts shot shots reel reels शॉर्ट शॉर्ट्स रील रील्स شارٹ شارٹس ریل ریلز",
    "VIDEO": "video videos vidio vedio वीडियो विडियो वीडियोज़ ویڈیو ویڈیوز",
    "NUMBER": "count ginti number tadad tadaad kitne गिनती تعداد",
    "SECOND": "second seconds sec secs sekand sekund सेकंड सेकेंड सेकंड्स سیکنڈ سیکنڈز",
    "MINUTE": "minute minutes min mint मिनट منٹ",
    "LENGTH": "length duration lambai lambayi lamba lambe lambi long लंबाई लंबे लंबा लंबी لمبائی لمبے لمبا لمبی kitna-lamba लम्बा लम्बे",
    "CAPTION": "caption captions kaption kaptions captoin subtitle subtitles subs कैप्शन कैप्शंस कैप्शन्स सबटाइटल کیپشن کیپشنز سبٹائٹل سب_ٹائٹل",
    "LETTERS": "letter letters harf huroof haroof akshar alfaaz alfaz words word lafz lafzon shabd shabdon अक्षर शब्द अक्षरों حروف الفاظ لفظ",
    "FONT": "font fonts phont likhai likhawat फ़ॉन्ट फॉन्ट فونٹ فونٹس typeface فانٹ",
    "BIG": "बडे bada bade badi bara bare bari large big bigger mota mote moti बड़ा बड़े बड़ी मोटे बڑا بڑے بڑی موٹے bigger larger huge",
    "SMALL": "chhota chhote chhoti chota chote choti small smaller tiny छोटा छोटे छोटी چھوٹا چھوٹے چھوٹی",
    "MEDIUM": "medium darmiyana darmiyane मीडियम میڈیم درمیانہ درمیانے",
    "SIZE": "size saiz साइज़ साइज سائز",
    "CAPITAL": "capital capitals caps uppercase upper कैपिटल کیپیٹل allcaps",
    "SENTENCE": "sentence lowercase lower-case लोअरकेस",
    "ROMAN": "roman latin angrezi-letters रोमन لاطینی رومن",
    "MEME": "meme memes mim mims meem memz sticker stickers मीम मीम्स स्टिकर स्टिकर्स میم میمز اسٹیکر سٹیکر",
    "ANIMATION": "animation animations animated motion एनिमेशन एनिमेशंस اینیمیشن اینیمیشنز انیمیشن",
    "SOUND": "sound sounds साउंड साउंड्स ساؤنڈ ساونڈ",
    "SFX": "sfx woosh whoosh wush ting ding boom pop swoosh वूश टिंग ڈنگ ٹنگ",
    "EFFECT": "effect effects ifekt इफ़ेक्ट इफेक्ट इफ़ेक्ट्स इफेक्ट्स ایفیکٹ ایفیکٹس افیکٹ افیکٹس",
    "MUSIC": "मुज़िक मुजिक म्युज़िक म्यूजिक music myuzik musik sangeet gaana gaane songs म्यूज़िक म्यूजिक संगीत میوزک موسیقی گانا bgm",
    "TRANSITION": "transition transitions ट्रांज़िशन ट्रांजिशन ट्रांज़िशंस ٹرانزیشن ٹرانزیشنز fancy-transitions",
    "ZOOM": "zoom zooms zooming zum ज़ूम जूम زوم zoomed",
    "WORDS": "words word",
    "BLUR": "blur blurry blurred dhundhla dhundla dhundhlaa dhundhli dhundhle धुंधला ब्लर دھندلا بلر",
    "BACKGROUND": "background backgrounds bekgraund peeche pichhe piche peechhe बैकग्राउंड पीछे بیکگراؤنڈ بیک_گراؤنڈ پیچھے پس_منظر",
    "PROGRESS": "progress प्रोग्रेस پروگریس",
    "BAR": "bar line patti बार پٹی بار",
    "COLOUR": "colour colours color colors rang rangon look filter grade grading रंग कलर رنگ کلر",
    "SILENCE": "silence silences silent-parts khamoshi khamoshiyan khamoshian khaamoshi pauses gap gaps chuppi sannata deadair ख़ामोशी खामोशी चुप्पी सन्नाटा خاموشی خاموشیاں سناٹا waqfa waqfe وقفہ وقفے",
    "FILLER": "filler fillers umm um uh uhh umms hmm matlab-matlab hesitation उम्म آہ امم अम्म ums uhs aah-aah faltu fazool faaltu फ़ालतू फालतू فالتو उम्म उम آہ aaah aah",
    "NOISE": "noise noises noisy shor shorr shoor hiss hum शोर نوائز شور नॉइज़ cleanup fan traffic pankha pankhe pankhay hawa ट्रैफ़िक पंखे पंखा پنکھے ٹریفک horn",
    "RENDER": "render rendering renders export exporting रेंडर ایکسپورٹ رینڈر",
    "QUALITY": "quality kwality क्वालिटी کوالٹی معیار",
    "BEST": "best behtareen acchi achhi achi highest top sabse-achhi बेहतरीन अच्छी بہترین اچھی",
    "BALANCED": "balanced balance",
    "BROLL": "broll b-roll बीरोल stock-footage",
    "SPLIT": "split splitscreen स्प्लिट سپلٹ اسپلٹ spilt",
    "SCREEN": "screen स्क्रीन سکرین اسکرین",
    "AUTOPILOT": "autopilot auto-pilot otopailet ऑटोपायलट ऑटो-पायलट آٹوپائلٹ آٹو_پائلٹ",
    "AUTO": "auto automatic automatically automate otomatic ऑटो ऑटोमैटिक ऑटोमेटिक آٹو آٹومیٹک",
    "MANUAL": "manual manually",
    "WORK": "kaam kam-kaaj work working jobs job काम کام processing",
    "PAUSED": "pause paused halt hold freeze break viraam पॉज़ وقفہ",
    "RESUME": "resume continue restart unpause phir-se dobara wapas दोबारा फिर वापस دوبارہ واپس پھر",
    "ICON": "icon icons emoji emojis आइकन इमोजी ایموجی آئیکن",
    # looks
    "GLOW": "glow glowing chamak chamakta chamakte chamkile chamakdar roshni ग्लो चमक चमकते चमकीला گلو چمک چمکتے चमकदार چمکدار", "NEON": "neon नियॉन नीऑन نیون نیؤن", "GOLD": "gold golden sona sone-jaisa sunehra sunehre sunehri सुनहरा सुनहरे गोल्ड गोल्डन سنہرا سنہری سنہرے گولڈ گولڈن",
    "CHROME": "chrome silver chandi क्रोम کروم", "ICE": "ice icy barf baraf बर्फ़ برف آئس", "SHADOW": "shadow shadows saya saaya parchhai शैडो साया छाया شیڈو سایہ", "GLASS": "glass sheesha शीशा ग्लास شیشہ", "LIGHTNING": "lightning bijli बिजली بجلی", "SUNSET": "sunset",
    "CINEMATIC": "cinematic cinema filmi movie-jaisa सिनेमैटिक फ़िल्मी سنیمیٹک سینیمیٹک فلمی", "WARM": "warm warmer garam गर्म गरम گرم وارم वॉर्म وارم dhoop", "COOL": "cool cooler thanda thande thandi ठंडा ठंडे ठंडी کول ٹھنڈا ٹھنڈے ٹھنڈی", "MOODY": "moody dark मूडी موڈی",
    "VIVID": "vivid colourful colorful chatak rangeen shokh विविड रंगीन چٹک رنگین ووڈ شوخ", "FILMLOOK": "film", "VINTAGE": "vintage retro purana purane purani old विंटेज पुराना पुराने पुरानी ونٹیج پرانا پرانے پرانی",
    "BLACK": "black kala kaala काला ब्लैक کالا بلیک bw", "WHITE": "white safed safaid सफ़ेद व्हाइट سفید وائٹ",
    # pages
    "OPEN": "open kholo khol kholdo kholna khulo dikhao dikha dikhana dikhado show visit view खोलो खोल खोलना दिखाओ दिखा کھولو کھول کھولنا دکھاؤ دکھا khola pull bring",
    "TAKE": "chalo chal chalte chalein take le-chalo lechalo go jao navigate jump चलो ले चल چلو لے چل",
    "DOCTOR": "doctor docter dr daktar डॉक्टर डाक्टर डॉ ڈاکٹر",
    "PICTURE": "picture pictures photo photos foto tasveer tasveerein tasveeron tasveero tasvir pics image images फ़ोटो फोटो तस्वीर तस्वीरें तस्वीरों फ़ोटोज़ पिक्चर تصویر تصویریں تصویروں تصاویر فوٹو",
    "PAGE": "page pej tab section screen स्क्रीन سکرین اسکرین पेज पन्ना پیج صفحہ",
    "SETTINGS": "setting settings सेटिंग सेटिंग्स سیٹنگ سیٹنگز ترتیبات", "SCHEDULE": "schedule shedule calendar shedyul शेड्यूल कैलेंडर شیڈول کیلنڈر", "TEMPLATES": "template templates टेम्पलेट टेम्पलेट्स टेम्प्लेट ٹیمپلیٹ ٹیمپلیٹس",
    "EDITING": "editing edit एडिटिंग ایڈیٹنگ", "CONNECTIONS": "connection connections connected accounts account कनेक्शन कनेक्शंस کنکشن کنکشنز اکاؤنٹ اکاؤنٹس کنیکشن کنیکشنز", "SKILLS": "skill skills स्किल स्किल्स سکل سکلز اسکلز", "LEARNING": "learning learnings लर्निंग لرننگ",
    "TODAY": "today todays today's aaj आज آج टुडे today-page", "ABOUT": "about अबाउट اباؤٹ",
}
_SMALL = {"hai", "hain", "h", "ho", "tha", "the", "a", "an", "of", "in", "on", "to", "ko", "ka", "ki", "ke", "se", "mein", "me", "main", "par", "pe", "aur", "and", "for", "from", "with", "ab", "now", "please", "plz", "yaar", "bhai", "haan", "ok", "okay", "ji", "jee", "acha", "accha", "bhi", "it", "that",
          "है", "हैं", "को", "का", "की", "के", "से", "में", "पर", "और", "अब", "भी", "तो", "जी", "ہے", "ہیں", "کو", "کا", "کی", "کے", "سے", "میں", "پر", "اور", "اب", "بھی", "تو", "جی"}
_NUMBERS = {w: n for n, line in {
    1: "ek one एक ایک", 2: "do two दो دو", 3: "teen three tin तीन تین", 4: "chaar char four चार چار", 5: "paanch panch five पाँच पांच پانچ", 6: "chhe che chhah six छह छः छे چھ چھے", 7: "saat sat seven सात سات", 8: "aath aat eight आठ آٹھ", 9: "nau no nine नौ نو",
    10: "das dus ten दस دس", 12: "barah baarah twelve बारह بارہ", 15: "pandrah pandra fifteen पंद्रह पन्द्रह پندرہ", 20: "bees bis twenty बीस بیس", 25: "pachees pachchis पच्चीस پچیس", 30: "tees tis thirty तीस تیس", 40: "chalis chaalis forty चालीस چالیس", 45: "paintalis pentalis paintaalis forty-five पैंतालीस पैंतालिस پینتالیس",
    50: "pachas pachaas fifty पचास پچاس", 60: "saath sath sixty साठ ساٹھ", 90: "nabbe ninety नब्बे نوے"}.items() for w in line.split()}


def _snd(word: str) -> str:
    """The sound of a word with the differences between scripts taken out: खामोशी, ख़ामोशी and khamoshi are one."""
    return re.sub(r"(.)\1+", r"\1", _sound(word).replace("h", "").replace("f", "p").replace("v", "u"))


def _bones(word: str) -> str:
    return re.sub("[aiu]", "", _snd(word))


def _urdu(word: str) -> bool:
    return any("\u0600" <= c <= "\u06ff" for c in word)


@lru_cache(maxsize=1)
def _tables() -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    exact: dict[str, dict[str, None]] = {}
    sounds: dict[str, dict[str, None]] = {}
    bones: dict[str, dict[str, None]] = {}
    for concept, line in _LEX.items():
        for word in line.split():
            exact.setdefault(unicodedata.normalize("NFC", word.casefold()), {})[concept] = None
            if len(_snd(word)) >= 4:
                sounds.setdefault(_snd(word), {})[concept] = None
            if len(_bones(word)) >= 3:
                bones.setdefault(_bones(word), {})[concept] = None
    return ({k: tuple(v) for k, v in exact.items()}, {k: tuple(v) for k, v in sounds.items()}, {k: tuple(v) for k, v in bones.items()})


@lru_cache(maxsize=4096)
def concepts(word: str) -> tuple[str, ...]:
    """What a word can mean here; () when it means nothing."""
    exact, sounds, bones = _tables()
    if word in exact:
        return exact[word]
    if word in _SMALL or word.isdigit():
        return ()
    if found := sounds.get(_snd(word)):
        return found
    if word.isascii() and len(word) >= 7:  # "transitons", "captins": one letter off in a long word
        from .smalltalk import _one_off

        near = {c for sound, c in sounds.items() if len(sound) >= 6 and sound[0] == _snd(word)[:1] and _one_off(sound, _snd(word))}
        if len(near) == 1:
            return near.pop()
    return bones.get(_bones(word), ()) if _urdu(word) and len(_bones(word)) >= 3 else ()


_JOINED = (("b roll", "broll"), ("b-roll", "broll"), ("बी रोल", "broll"), ("बी-रोल", "broll"), ("بی رول", "broll"), ("auto pilot", "autopilot"), ("ऑटो पायलट", "autopilot"), ("آٹو پائلٹ", "autopilot"), ("بیک گراؤنڈ", "background"), ("बैक ग्राउंड", "background"), ("سب ٹائٹل", "subtitles"), ("dead air", "silence"),
           ("apne aap", "khud"), ("अपने आप", "ख़ुद"), ("اپنے آپ", "خود"), ("split-screen", "split screen"), ("black & white", "black white"), ("ladki", "ladki"), ("turn it", "turn"),
           ("होजा", "हो जा"), ("हो जाूँ", "हो जाओ"), ("हो जाऊँ", "हो जाओ"), ("ہوجا", "ہو جا"), ("bol kar", "bolkar"), ("bol ke ", "bolke "), ("likh kar ", "likhkar "), ("likh ke ", "likhke "), ("बोल कर ", "बोलकर "), ("लिख कर ", "लिखकर "), ("بول کر ", "بولکر "), ("لکھ کر ", "لکھکر "))


#: everyday ways to say it -> the plain words for it (put behind the sentence, so the rules below see them)
_SAYINGS = tuple((re.compile(p, re.IGNORECASE), plain) for p, plain in (
    (r"\b(jaha\w*|jab|jidhar)\b.{0,25}\b(chup|khamosh|ruk (?:jat|gay)\w*)\b|(?:जहाँ|जहां|जब).{0,25}(?:चुप|रुक जा)|(?:جہاں|جب).{0,25}(?:چپ|خاموش)|\bwhere(?:ver)? i(?:'m| am)? (?:pause|stop|(?:not )?(?:talking|speaking|silent|quiet))", "silence"),
    (r"\bdo (?:hisson|hisso|tukdon|tukron|part|parts)\b|दो (?:हिस्स|टुकड़)|دو (?:حص|ٹکڑ)|\bcut the screen in (?:half|two)|\b(?:two|2) halves\b|\baadha aadha\b|\b(?:ek|one) (?:upar|on top).{0,15}(?:neeche|below|bottom)", "split screen"),
    (r"\b(?:line|patti|bar)\b.{0,40}\b(?:kitn[ai] (?:bach|baa?k|reh)|how (?:much|long)|chalti|bharti|bhagti|time left)|(?:लाइन|पट्टी).{0,40}(?:कितनी बच|चलती|भरती)|(?:لائن|پٹی).{0,40}(?:کتنی|چلتی)", "progress"),
    (r"\b(?:khud|automatically|yourself|on your own)\b.{0,30}\b(?:videos?|shorts?|content)\b.{0,30}\b(?:dhoo?nd\w*|find|search|bana\w*|make|making|post)\b|\bfind (?:the )?videos and make\b|\b(?:by|all by) yourself\b.{0,30}|(?:ख़ुद|खुद).{0,30}(?:वीडियो|शॉर्ट).{0,30}(?:ढूँढ|ढूंढ|बना)|خود.{0,30}(?:ویڈیو|شارٹ).{0,30}(?:ڈھونڈ|بنا)", "autopilot"),
    (r"\b(?:kitn[aei]) (?:lamb[aei]|second|long)\b.{0,40}\b(?:khud|tum|tu|aap|you)\b.{0,25}\b(?:dekh|decide|tay|socho?|choose)", "shorts length auto karo"),
    (r"\bhow long\b.{0,40}\b(?:decide|choose|up to you)|\b(?:decide|choose|pick) (?:the |how )?(?:length|long|duration)|(?:कितना|कितने) (?:लंब|लम्ब|सेकंड).{0,40}(?:ख़ुद|खुद|तुम|आप)|کتن\S (?:لمب|سیکنڈ).{0,40}(?:خود|تم|آپ)", "shorts length auto karo"),
    (r"\bfancy (?=transition)", ""),
    (r"\b(?:squint|can'?t (?:even )?read|cannot read|hard to read|parh?h? nahi|padh?h? nahi|pad?h?a nahi|nazar nahi|dikh(?:te|ta|ti)? nahi)\b|पढ़ नहीं|पढ़े नहीं|दिखते नहीं|پڑھ نہیں|پڑھے نہیں", "chhote hain bahut"),
))
_LOUD = re.compile(r"\b(?:dab(?:a)? ?(?:jat|rah|det|gay)\w*|drown\w*|cover(?:s|ing) (?:up )?my voice|over my voice|can'?t hear (?:me|myself|my voice)|louder than (?:me|my))\b|दब (?:जा|रह|गई)|دب (?:جا|رہ|گئی)", re.IGNORECASE)
_FAINT = re.compile(r"\bsuna\w* (?:hi |bhi )?nahi|can(?:'?t|not) (?:even )?hear (?:the |it|any)|सुनाई (?:ही )?नहीं|سنائی (?:ہی )?نہیں|\bbarely hear", re.IGNORECASE)
_DISLIKE = re.compile(r"\b(?:sick of|tired of|hate|don'?t like|do not like|no more|enough of|annoying|ugly|cringe|bakwaa?s|bekaa?r|pasand nahi\w*|ajeeb|faltu lag\w*|leave (?:\w+ ){1,3}out)\b|पसंद नहीं|अजीब|बकवास|پسند نہیں|عجیب|بکواس", re.IGNORECASE)


def words(text: str) -> list[str]:
    low = unicodedata.normalize("NFC", (text or "").replace("’", "'").casefold())
    for a, b in _JOINED:
        low = low.replace(a, b)
    return re.findall(r"[\w\u0900-\u097f\u0600-\u06ff']+", low)


@dataclass
class _Said:
    words: list[str]
    means: list[tuple[str, ...]]

    @property
    def all(self) -> set[str]:
        return {c for m in self.means for c in m}

    def has(self, *concept: str) -> bool:
        return all(any(c in m for m in self.means) for c in concept)

    def any(self, *concept: str) -> bool:
        return any(c in m for m in self.means for c in concept)

    def number(self, near: str = "") -> int | None:
        found = [(i, int(w) if w.isdigit() else _NUMBERS[w]) for i, w in enumerate(self.words) if (w.isdigit() and len(w) < 4) or w in _NUMBERS]
        # "kar do": "do" is a word of its own there, not two
        found = [(i, n) for i, n in found if not (self.words[i] in ("do", "दो", "دو", "no", "sat", "sath", "saath") and (i == len(self.words) - 1 or i and "SET" in self.means[i - 1] or i and any(c in self.means[i - 1] for c in ("OFF", "ON", "GONE", "UP", "DOWN"))))]
        if near and found:
            at = [i for i, m in enumerate(self.means) if near in m]
            before = [n for i, n in found if any(0 < a - i <= 2 for a in at)]
            return before[0] if before else None
        return found[0][1] if found else None

    def left(self, *known: str) -> list[str]:
        """Words that mean none of ``known`` and are not small words: what the rule did not understand."""
        return [w for w, m in zip(self.words, self.means, strict=True) if not (w in _SMALL or w.isdigit() or w in _NUMBERS or any(c in known for c in m))]


_VERB = ("SET", "GO", "ON", "OFF", "GONE", "CUT", "SPEAK", "LISTEN", "OPEN")


def _said(text: str) -> _Said:
    t = [re.sub(r"(.)\1{2,}", r"\1", w) for w in words(text)]
    means = [concepts(w) for w in t]
    for i, w in enumerate(t):  # "daala karo na": a tag, not a no; "na karo" is one
        if w in ("na", "ना", "نا", "no") and not (i + 1 < len(t) and any(c in means[i + 1] for c in _VERB)) and (i == len(t) - 1 or i and w != "no"):
            means[i] = ()
        if w == "on" and not (i == len(t) - 1 or i and t[i - 1] in ("turn", "switch", "put", "back", "keep", "wapas", "phir", "phirse", "stay") or any(c in means[i + 1] for c in ("SET", "GO"))):
            means[i] = ()  # "on my phone"
    return _Said(t, means)


# ------------------------------------------------------------------ one wish at a time
_STOPS = re.compile(r"[,;.!?।۔،؟…]+(?=\s|$)|\s[-–—]+\s|\s(?=(?:so (?:it|that|i|the|my|we|people)|because|since|kyunki|kyonki|kyuki|taake|taaki|lekin|magar|but|warna|क्योंकि|ताकि|लेकिन|मगर|کیونکہ|تاکہ|لیکن|مگر)(?:\s|'))")
_AND = re.compile(r"\s(?:aur|and|और|اور|phir|then|फिर)\s", re.IGNORECASE)
_TOPICS = ("CAPTION", "FONT", "MUSIC", "SFX", "EFFECT", "MEME", "ANIMATION", "ZOOM", "TRANSITION", "SILENCE", "FILLER", "NOISE", "BROLL", "SPLIT", "SHORT", "CLIP", "PROGRESS", "BLUR", "AUTOPILOT", "VOICE", "MIC", "LETTERS", "LENGTH", "COLOUR", "RENDER", "ICON", "SPEAK", "SOUND",
           "SETTINGS", "SCHEDULE", "TEMPLATES", "CONNECTIONS", "SKILLS", "LEARNING", "BACKGROUND", "AUTO")
_IT = re.compile(r"\b(it|them|those|that|these|usko|isko|unko|inko|use|ise|uski|uska|iski|iska|unki|wo|woh|vo)\b|उसको|इसको|उसे|इसे|उनको|उसकी|इसकी|वो|اس کو|اسکو|اسے|ان کو|انہیں|وہ")


def clauses(text: str) -> list[str]:
    return [c.strip() for c in _STOPS.split(text or "") if c and c.strip(" ,.!?'\"")]


_STATES = re.compile(r"(?:\b(?:hai|hain|ho|hoon|hun|tha|the|thi|hi|jat[aei]|lagt[aei]|det[aei]|rah[aei])|है|हैं|हो|हूँ|था|थे|थी|ہے|ہیں|ہو|ہوں|تھا|تھے)$|\b(?:is|are|was|were|it's|that's|they're|look|looks|sound|sounds|feel|feels|keeps?|you (?:talk|speak)|i have to|i can't|can't|i'm|i am)\b", re.IGNORECASE)
_ORDERS = re.compile(r"(?:\b(?:kar\w*|kr\w*|do|dijiye|dena|rakho|rakhna|lagao|hatao|nikal\w*|chah?iy?e|chahiye|dikhao|banao|likho|sunao|bolo|daalo|dalo|kaato|kholo|badlo|badha\w*|barha\w*|ghatao|please)|कर\S*|दो|रखो|लगाओ|हटाओ|चाहिए|बोलो|डालो|काटो|کرو|دو|رکھو|لگاؤ|ہٹاؤ|چاہیے|چاہئیں|بولو|ڈالو|(?:na|nahi|mat|न|ना|نہ) (?:ho|hon|हो|हों|ہو|ہوں))$|^(?:please |just |and |then |can you |could you |will you )*(?:turn|make|set|use|put|add|remove|stop|start|show|keep|cut|give|switch|bring|get|leave|drop|crank|speed|slow|lower|raise|skip|do|don't|let|open|change|pick|want|speak|talk|write|disable|enable|mute|pause|resume)\b", re.IGNORECASE)
_MYSELF = re.compile(r"\b(?:i'll|i will|i can|i need|i have|let me|main (?:khud|hi|bhi)|mein khud|(?:kar|laga|bana|chun|dekh)\w*(?:oonga|oongi|unga|ungi)|(?:l|d)(?:oo|u)ng[ai])\b|मैं ख़ुद|मैं खुद|ूँगा|ूँगी|ूंगा|ूंगी|لوں گا|لوں گی|وں گا|وں گی", re.IGNORECASE)


def _statement(part: str) -> bool:
    """"captions bahut chhote hain", "the music is too loud": how it is, not what to do."""
    line = " ".join(words(part))
    return bool(_STATES.search(line)) and not _ORDERS.search(line)


def _carried(part: str, before: str, *also: str) -> str:
    """"The music is drowning me out, bring it down": what "it" is, put in front of the second half."""
    said = _said(before)
    return " ".join([*(w for w, m in zip(said.words, said.means, strict=True) if any(c in (*_TOPICS, *also) for c in m)), part])


def unnamed(text: str, names: list[str]) -> str:
    """The sentence without the assistant's name, wherever it stands: "so jao Chiku", "ok Chiku band ho jao"."""
    sounds = {_snd(n.replace(" ", "")) for n in names} - {""}
    kept = re.sub(r"[^\s,.!?;:।۔،؟]+", lambda m: "" if _snd(m[0]) in sounds else m[0], text or "")
    return re.sub(r"^[\s,.!?;:।۔،؟]+|\s+(?=[,.!?;:।۔،؟\s])", "", kept).strip()


# ------------------------------------------------------------------ on, off, quiet
#: a question or a wish to be told something is not a switch
_ASKS = re.compile(r"\b(kya|kyun|kyu|kaise|kab|kitn\w|kahan|kaun\w*|what|why|how|when|where|which|who|joke|story|kahani)\b|क्या|क्यों|कैसे|कब|कितन|कहाँ|कौन|کیا|کیوں|کیسے|کب|کہاں|کون")
_POLITE = re.compile(r"\b(can|could|will|would) (you|we|u)\b|\b(kar )?(sakte|sakti|sakta) (ho|hai|hain)\b|सकते (हो|हैं)|سکتے (ہو|ہیں)")
_FILL = ("BIT", "VERY", "SET", "GO", "YOU", "ME", "NOT", "THIS", "EVERY", "ONLY", "SELF", "RESUME", "TAKE")


def same_words(a: str, b: str) -> bool:
    """Is this the owner's own command, in whatever spelling the ears wrote it down?"""
    one, two = [_snd(w) for w in words(a)], [_snd(w) for w in words(b)]
    return bool(one) and "".join(one) == "".join(two)


#: 0.8.8: "if my computer is switched off, will it still post?" switched the assistant itself off. A condition is no order, and the computer isn't it.
_NOT_ME_OFF = re.compile(r"^\W*(?:(?:and|but|so|aur|lekin|और|लेकिन)\s+)?(?:if|when|once|agar|jab|अगर|जब|اگر|جب)(?!\w)|\b(?:computer|laptop|pc|system)\b|कं?म?्?प्यूटर|कम्प्यूटर|लैपटॉप|कंप्यूटर|پی سی|کمپیوٹر|لیپ ?ٹاپ", re.IGNORECASE)


def power(text: str, *, off_words: str = "") -> str:
    """:func:`_power` for each part of what was said ("uth ja bhai, kaam shuru karte hain"); the whole when it is one part."""
    if off_words and any(same_words(text, own) for own in off_words.split(",") if own.strip()):
        return "off"
    if len(words(text)) > 26 or _NOT_ME_OFF.search(text or ""):
        return ""
    parts = clauses(text)
    found = [_power(p, last=i == len(parts) - 1) for i, p in enumerate(parts)]
    if not any(found):
        found = [_power(_carried(b, a, "YOU")) for a, b in itertools.pairwise(parts) if not _said(b).any(*_TOPICS)]
    said = [f for f in found if f]
    if not said:
        return ""
    return "quiet" if "quiet" in said and "off" in said and _said(text).any("WRITE", "ANSWER") else said[-1]


#: "thodi der so jao", "go to sleep for a while": the same wish without it
_A_WHILE = re.compile(r"\b(?:tho[dr]h?i|thori|kuch|kuchh) (?:der|dair|time)(?: (?:ke? liye|tak))?\b(?! (?:baad|bad|mein|me|se)\b)|\bfor (?:a|some|a little) (?:while|bit|time)\b|\b(?:abhi|right now|for now)\b"
                      r"|(?:थोड़ी|थोड़ी|कुछ) देर(?: के लिए| तक)?(?! (?:बाद|में|से))|अभी(?= )|(?:تھوڑی|کچھ) دیر(?: کے لیے| کے لئے| تک)?(?! (?:بعد|میں|سے))|ابھی(?= )", re.IGNORECASE)


def _power(text: str, *, last: bool = True) -> str:
    """``"off"``: it switches itself off completely (no microphone, no voice) until it is called back by hand. ``"on"``: it listens
    for its name. ``"quiet"``: it only writes. ``"aloud"``: it speaks. ``""``: not about that."""
    t = words(text)
    if not t or len(t) > 14:
        return ""
    text = _A_WHILE.sub(" ", text)
    s = _said(text)
    low = " ".join(s.words)
    if _ASKS.search(low) and not _POLITE.search(low):
        return ""
    stop, neg = s.any("OFF", "GONE"), s.has("NOT")
    if s.any("NOISE", "FILLER", "SILENCE"):
        return ""
    if s.has("MIC") and not s.any("MUSIC", "VIDEO"):
        return "" if stop and neg and s.any("CUT") else "on" if s.any("ON", "OPEN", "WAKE") and not neg or stop and neg else "off" if stop or neg else ""
    if s.has("LISTEN") and re.search(r"\b(jab|when|whenever|every time|naam|name|pukar\w*|bulao\w*|bulaun|call)\b|जब|नाम|पुकार|بلا|جب|نام|پکار", low) and not s.any("MUSIC", "CLIP", "VIDEO", "SHORT"):
        return "off" if neg or stop else "on"
    if neg and s.has("WAKE") and not s.any("VIDEO", "CLIP", "SHORT"):
        return "off"
    if s.any("ANSWER") and (s.has("LISTEN") or s.has("VOICE")) and not stop and not s.has("OPEN") and not s.any("MALE", "FEMALE", "FAST", "SLOW"):
        return "quiet" if neg else "aloud"
    if s.has("VOICE") and s.any("YOU") and stop and not neg and s.any("ANSWER", "SCREEN"):
        return "quiet"
    if s.has("ANSWER") and s.has("WRITE") and not s.any("CAPTION", "HINDI", "ENGLISH", "ROMAN"):
        return "aloud" if neg else "quiet"
    if s.has("VOICE") and not s.any("MALE", "FEMALE", "FAST", "SLOW", "SPEED", "UP", "DOWN", "SFX", "EFFECT", "MUSIC", "CLIP", "SHORT", "VIDEO") and (s.any("YOU") and s.any("ON", "OPEN") and not neg):
        return "aloud"
    if s.has("VOICE") and s.any("YOU", "ANSWER") and stop and not neg and not s.any("MALE", "FEMALE", "FAST", "SLOW", "SFX", "EFFECT", "MUSIC", "CLIP", "SHORT", "VIDEO", "BACKGROUND"):
        return "quiet"
    if s.has("SPEAK", "TELL") and re.search(r"\bbol ?(?:kar|ke)\b|बोल ?कर|بول ?کر", low) and not neg and not stop:
        return "aloud"
    if s.has("VOICE") and neg and re.search(r"\bnik\w*|निकाल|نکال", low) and not s.any("CLIP", "SHORT", "VIDEO"):
        return "quiet"
    # about something else: a video, a post, captions …
    if s.any("CLIP", "SHORT", "VIDEO", "CAPTION", "MUSIC", "SFX", "EFFECT", "MEME", "AUTOPILOT", "WORK", "ANIMATION", "ZOOM", "BROLL", "SPLIT", "TRANSITION", "NOISE", "MEMORY", "PAGE", "SETTINGS", "OPEN", "BACKGROUND"):
        return ""
    if s.has("LISTEN") and (s.has("NAME") or stop or neg or s.any("ON") or len(t) <= 3 and t[0] in ("listen", "suno", "सुनो", "سنو")):
        if s.has("LISTEN", "SPEAK") and not s.has("MIC"):
            return ""
        if stop or neg:
            return "" if stop and neg and not s.has("MIC") and not s.has("LISTEN") else "on" if stop and neg else "off"
        if s.any("ON", "OPEN", "WAKE") or s.has("LISTEN") and (s.has("NAME") or "to" in t and "listen" in t) or low in ("listen", "listen again"):
            return "on"
        return ""
    if s.has("WAKE") and not neg and not [w for w in s.left("WAKE", *_FILL) if w not in ("up", "please", "buddy", "now", "again")] and "i" not in t:
        return "on"
    # asleep: "so jao", "go to sleep", "aaraam karo"
    if s.has("SLEEP") and not neg and not s.left("SLEEP", *_FILL, "OFF", "TALK", "ON") and (s.any("GO", "TAKE", "SET") or len(t) == 1 and t[0] in ("sleep", "sojao", "soja", "سوجاؤ", "सोजा")) and not re.search(r"\b(main|mein|i|i'm|im)\b|मैं|میں", low):
        return "off"
    # "mujhse baat mat karo", "don't talk to me"
    if (s.has("TALK") or s.has("SPEAK") and re.search(r"\b(talk|talking)\b", low)) and re.search(r"\bno talking\b", low):
        return "quiet"
    if (s.has("TALK") or s.has("SPEAK") and re.search(r"\b(talk|talking)\b", low)) and (neg or stop) and not s.left("TALK", "SPEAK", "OFF", "GONE", "KEEP", *_FILL):
        return "off"
    # only the voice: "chup raho", "sirf likho", "bolna band karo", "awaaz on karo", "bolkar jawab do"
    if not s.any("MALE", "FEMALE", "HINDI", "ENGLISH", "FAST", "SLOW", "SPEED", "BIG", "SMALL"):
        plain = ("QUIET", "WRITE", "SPEAK", "ANSWER", "VOICE", "SOUND", "LETTERS", "TELL", "OFF", "GONE", "ON", "UP", "SCREEN", *_FILL)
        aloud = bool(re.search(r"\b(aloud|out loud|loud|zor se)\b|ज़ोर से|زور سے", low))
        rest = [w for w in s.left(*plain) if w not in ("aloud", "out", "zor", "zorse", "ज़ोर", "زور", "instead", "back", "rather", "than", "back", "keep", "be", "stay", "without", "messages", "message", "msg")]
        if not rest:
            if s.has("QUIET") and not neg and not s.has("SPEAK") or s.has("QUIET") and s.any("GO", "SET") and not neg:
                return "quiet"
            if s.has("WRITE") and (s.any("ONLY") or s.any("SPEAK", "VOICE") and neg) and s.any("ANSWER", "SPEAK", "SET", "TELL", "VOICE", "YOU", "ME") and not aloud:
                return "quiet"
            if s.any("VOICE") or s.has("SOUND") and s.any("YOU"):
                if stop or neg:
                    return "" if stop and neg else "quiet"
                if s.any("ON") or s.has("SPEAK") and not s.any("UP", "DOWN"):
                    return "aloud"
            if s.has("SPEAK"):
                if stop or neg:
                    return "" if stop and neg else "quiet"
                if s.has("ANSWER") or aloud or re.search(r"\bbolkar|bolke|bol (kar|ke)|बोल ?(कर|के)|بول ?(کر|کے)", low) or s.has("ON"):
                    return "aloud"
            if s.has("ANSWER") and aloud:
                return "aloud"
    # nothing but the switch itself: "band ho jao", "switch off", "turn yourself off", "off"
    if stop and not neg and not s.left("OFF", *_FILL):
        itself = bool(re.search(r"\bho ?(ja|jao|jaao|jaaye|jaiye|jaye)?\b|हो ?(जा|जाओ|जाइए)?|ہو ?(جا|جاؤ|جائیں)?|yourself|khud ko|ख़ुद को|خود کو|apne aap ko|shut down|(switch|turn|power) (it )?off", low))
        if itself or "SELF" in s.all and s.has("OFF"):
            return "off"
    if re.search(r"\b(shut ?down|power ?(down|off)|switch(ed)? off|chutti (karo|le lo|lo)|chhutti (karo|le lo|lo))\b|छुट्टी (करो|लो|ले लो)|چھٹی (کرو|لو)", low) and len(t) <= 7:
        return "off"
    if s.has("ON") and re.search(r"\bho ?(ja|jao|jaao)\b|हो ?जाओ|ہو ?جاؤ|yourself|(switch|turn) on$", low) and not s.left("ON", *_FILL):
        return "on"
    return ""


#: where the captions should stand
_CAPTION_PLACES = (("middle", re.compile(r"\b(?:middle|cent(?:er|re)|beech|bich|darmiya+n)\b|बीच|बीचोंबीच|بیچ|درمیان")),
                   ("low", re.compile(r"\b(?:bottom|lower|down|below|neech[ea]y?|nich[ea]y?|nee?chay)\b|नीचे|نیچے")),
                   ("high", re.compile(r"\b(?:top|higher|up|above|upar|uper|oopar|ooper|upr)\b|ऊपर|उपर|اوپر")))


# ------------------------------------------------------------------ settings
@dataclass
class Wish:
    """``values``: {"section.key": value}, or ``("by", step, least, most)`` for a little more or less."""

    values: dict[str, Any]
    says: tuple[str, str]           # what changes, in English and in Devanagari


#: 0.8.8: "let me finish", "you keep cutting me off", "meri baat poori hone do"; and "answer faster", "jaldi jawab do"
_PATIENT = re.compile(r"\b(beech|bich|bech) (me|mein|mai|mei) (hi )?(kaat|kat|tok)\w*|बीच (में|मे) (ही )?(काट|टोक)|\bthoda (ruk|ruka|wait)\w* kar|\blet me (finish|complete)( (my|what|speaking|talking)\b.*)?\W*$|\b(don'?t|do not|stop|you|you're|keep|always) (keep |always )?(cut|cutting) me (off|short)\b|\bwait (longer|more|till|until) .*\b(i'?m|i am|i|me) (\w+ )?(done|finish\w*|stop\w*)\b|"
                      r"\b(meri|mujhe|mujhko|main) (\w+ )?(baat\w* )?(poor[aie]|pur[aie]) (hone|bolne|karne|sun)|\b(baat) (poori|puri) (hone|karne|sun)|(मेरी|मुझे) (बात )?(पूरी|पूरा) (होने|बोलने|करने|सुन)")
_FASTER = re.compile(r"\b(answer|reply|respond) (me )?(faster|quicker|sooner|more quickly)\b|\b(don'?t|do not) wait so long\b.*|\b(jaldi|fatafat|foran|tez) (se )?jawab (do|diya|dena|dijiye)|(जल्दी|फ़ौरन|फटाफट) (से )?जवाब (दो|दिया|देना|दीजिए)")
_PAGES = (("DOCTOR", "/doctor", "Clip Doctor", "क्लिप डॉक्टर"), ("PICTURE", "/pictures", "Pictures", "तस्वीरों का पेज"), ("AUTOPILOT", "/autopilot", "Autopilot", "ऑटोपायलट"), ("SCHEDULE", "/schedule", "Schedule", "शेड्यूल"), ("TEMPLATES", "/templates", "Templates", "टेम्पलेट्स"), ("CONNECTIONS", "/connections", "Connections", "कनेक्शन"), ("SKILLS", "/skills", "Skills", "स्किल्स"),
          ("LEARNING", "/learning", "Learning", "लर्निंग"), ("EDITING", "/editing", "Video editing", "वीडियो एडिटिंग"), ("ABOUT", "/about", "About", "अबाउट"), ("SETTINGS", "/settings", "Settings", "सेटिंग्स"), ("VIDEO", "/videos", "My Videos", "मेरे वीडियो"), ("SHORT", "/videos", "My Videos", "मेरे वीडियो"),
          ("CLIP", "/videos", "My Videos", "मेरे वीडियो"), ("TODAY", "/today", "Today", "आज"))
_EFFECTS = (("GLOW", "glow", "ग्लो"), ("NEON", "neon", "नियॉन"), ("GOLD", "gold", "सुनहरे"), ("CHROME", "chrome", "क्रोम"), ("ICE", "ice", "बर्फ़ जैसे"), ("GLASS", "glass", "शीशे जैसे"), ("LIGHTNING", "lightning", "बिजली वाले"), ("SUNSET", "sunset", "सनसेट"), ("SHADOW", "shadow", "शैडो वाले"))
_COLOURS = (("CINEMATIC", "cinematic", "सिनेमैटिक"), ("WARM", "warm", "गर्म"), ("COOL", "cool", "ठंडे"), ("MOODY", "moody", "मूडी"), ("VIVID", "vivid", "चटक"), ("VINTAGE", "vintage", "विंटेज"), ("FILMLOOK", "film", "फ़िल्म जैसे"))


def _onoff(s: _Said) -> str:
    """off, on, more, less or "" (leave it alone, or no wish at all)."""
    stop, neg = s.any("OFF", "GONE"), s.has("NOT")
    if _DISLIKE.search(" ".join(s.words)) and not s.any("ON"):
        return "off"
    if stop and neg:
        return ""
    if stop or neg:
        return "off"
    if s.any("UP") or re.search(r"\bful+\b|फ़ुल|फुल|فل", " ".join(s.words)) and s.any("SET", "ON"):
        return "more"
    if s.any("DOWN"):
        return "less"
    return "on" if s.any("ON", "SET", "EVERY") else ""


def _fonts(custom: list | None = None) -> dict[str, str]:
    from ..vendor.autoclip.captions import OWN, load_own_fonts

    names = {key: value[0].removesuffix(" Own") if key.startswith(OWN) else value[0] for key, value in load_own_fonts().items()}
    for item in custom or []:
        names[item["key"]] = item["label"]
    return names


def _font_named(s: _Said, fonts: dict[str, str]) -> tuple[str, str] | None:
    """The font whose name was said, in any script: its whole name, else its first word ("Poppins" is Poppins, "Poppins Black" the black one)."""
    heard, best = [_snd(w) for w in s.words], None
    runs = {"".join(heard[i:i + n]) for n in (1, 2, 3) for i in range(len(heard))}
    for key, label in fonts.items():
        for form in (key.replace("_", " "), label):
            parts = [_snd(p) for p in form.split()]
            name = "".join(parts)
            if len(name) < 3:
                continue
            rank = 3 if name in runs else 2 if (len(name) >= 6 or len(name) >= 5 and name[0] == "a") and any(_near(h, name) for h in heard) else 1 if len(parts) > 1 and len(parts[0]) >= 4 and (parts[0] in heard or len(parts[0]) >= 6 and any(_near(h, parts[0]) for h in heard)) else 0
            if rank and (best is None or (rank, len(name) if rank == 3 else -len(name)) > best[2]):
                best = (key, label, (rank, len(name) if rank == 3 else -len(name)))
    return best[:2] if best else None


def _near(a: str, b: str) -> bool:
    """One sound misheard, or only the vowels differ."""
    a, b = (re.sub("^[aeiou]+", "a", w) for w in (a, b))  # एंटन, اینٹن, Anton
    if a[:1] == b[:1] == "a" and re.sub("[aiu]", "", a) == re.sub("[aiu]", "", b) and len(a) >= 4:
        return True
    if a[:1] != b[:1]:
        return False
    if re.sub("[aiu]", "", a) == re.sub("[aiu]", "", b) and len(re.sub("[aiu]", "", a)) >= 3:
        return True
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


def page(text: str) -> tuple[str, str, str] | None:
    """"settings kholo", "take me to video editing", "templates kahan hain, khol do": the page to open."""
    parts = clauses(text)
    if len(parts) > 3:
        return None
    for i, part in enumerate(parts):
        if found := _page(part) or (i and _page(_carried(part, parts[i - 1])) if i else None):
            return found
    return None


def _page(text: str) -> tuple[str, str, str] | None:
    s = _said(text)
    low = " ".join(s.words)
    if len(s.words) > 10 or not (s.has("OPEN") or s.has("TAKE") and (re.search(r"\b(go|take|jump|navigate|le|chalo|chal|chalte|chalein)\b|चलो|ले चल|چلو|لے چل", low) or s.has("PAGE")) or s.has("PAGE") and re.search(r"\b(jana|jaana|dekhna|dekhni|see)\b|जाना|देखना|جانا|دیکھنا", low)):
        return None
    if re.search(r"\b(clip|क्लिप|کلپ) ?(number |no )?(\d+)\b", low) or s.any("OFF", "GONE", "NOT"):
        return None
    for concept, href, en, hi in _PAGES:
        if s.has(concept) and not (concept in ("VIDEO", "SHORT", "CLIP") and s.has("EDITING")):
            rest = s.left(concept, "OPEN", "TAKE", "PAGE", "VIDEO", "SETTINGS", "SHORT", "CLIP", "SET", "GO", "EVERY", "ME", "YOU", "THIS", "ON", "BIT", "TODAY", "NOT", "RESUME")
            if len([w for w in rest if w not in ("wala", "wale", "wali", "meri", "mera", "mere", "my", "over", "let's", "lets", "us", "वाला", "वाली", "वाले", "मेरी", "मेरे", "मेरा", "والا", "والی", "والے", "میری", "میرے", "میرا", "i", "want", "see", "can", "could", "hai", "wahan", "pull", "dekhni", "dekhna", "up", "bring")]) <= 1:
                return href, en, hi
    return None


_ONE_CLIP = re.compile(r"\b(clip|klip|short|क्लिप|کلپ|शॉर्ट|شارٹ) ?(number |no |nambar )?(\d{1,2}|ek|one|teen|three|pehl[aei]|first)\b(?! ?(sec|second|minute|सेकंड|سیکنڈ))|\b(first|pehl[aei]|last|aakhri|second|third|dusr[aei]|teesr[aei]) (clip|short|video)\b|\bundo\b|\b(is|iss|isi|this|ye|yeh)( wali| wale| wala)? (clip|short|video|reel)\b|(इस|ये)( वाली| वाले| वाला)? (क्लिप|वीडियो|शॉर्ट)|(اس|یہ)( والی| والے| والا)? (کلپ|ویڈیو|شارٹ)")


def _flipped(wish: Wish) -> Wish | None:
    """"The music is too loud" is a wish for less: what somebody complains about, turned round."""
    (key, value), *more = wish.values.items()
    if more:
        return None
    if isinstance(value, tuple):
        value = (value[0], -value[1], *value[2:])
    elif value in ("large", "small"):
        value = {"large": "small", "small": "large"}[value]
    elif value in ("soft", "full"):
        value = {"soft": "full", "full": "soft"}[value]
    elif key in ("clips.memes", "clips.animations") and value in ("on", "auto", "more"):
        value = "more" if value != "more" else "on" if key == "clips.memes" else "auto"
    else:
        return None
    says = {"clips.music_volume_db": (("quieter music", "म्यूज़िक धीमा"), ("louder music", "म्यूज़िक तेज़")), "clips.sfx_volume_db": (("quieter sound effects", "साउंड इफ़ेक्ट धीमे"), ("louder sound effects", "साउंड इफ़ेक्ट तेज़")),
            "companion.voice_speed": (("I speak a little slower", "अब मैं थोड़ा धीरे बोलूँगा"), ("I speak a little faster", "अब मैं थोड़ा तेज़ बोलूँगा"))}.get(key)
    if says:
        return Wish({key: value}, says[value[1] > 0])
    return Wish({key: value}, {"large": ("large captions", "बड़े कैप्शन"), "small": ("small captions", "छोटे कैप्शन"), "soft": ("soft sound effects", "हल्के साउंड इफ़ेक्ट"), "full": ("more sound effects", "ज़्यादा साउंड इफ़ेक्ट"),
                               "more": ("more of them", "ये अब ज़्यादा"), "on": ("fewer of them", "ये अब कम"), "auto": ("fewer of them", "ये अब कम")}[value])


def _more_than_feeling(text: str) -> bool:
    return bool(any(plain.startswith("chhote") and pattern.search(" ".join(words(text))) for pattern, plain in _SAYINGS) or re.search(r"\b(too|so+|very|way|itn[aei]|bahut|bohot|bohat|boht|kuch zyada|kam|zyada|not enough|slow\w*|fast)\b|इतन|बहुत|कम|ज़्यादा|اتن|بہت|کم|زیادہ", " ".join(words(text))) or _LOUD.search(text) or _FAINT.search(text))


_DOING = ("ON", "OFF", "GONE", "UP", "DOWN", "CUT", "KEEP")
_OTHER = re.compile(r"\b(?:publish|upload|post|make|bana\w*|download|delete|find|dhoo?nd\w*|open|khol\w*|cancel|template|style|title)\b|पोस्ट|अपलोड|बना|खोल|پوسٹ|اپلوڈ|بنا|کھول", re.IGNORECASE)


def _both(part: str, custom_fonts: list | None) -> list[Wish]:
    """"captions bade karo aur font Anton rakh do", "memes hatao aur sound effects bhi", "b-roll aur split screen dono on kar do"."""
    sides = [p for p in _AND.split(part) if p.strip()]
    if not 2 <= len(sides) <= 4:
        return []
    said = [_said(p) for p in sides]
    acts = [" ".join(w for w, m in zip(x.words, x.means, strict=True) if any(c in (*_DOING, "NOT", "BIG", "SMALL") for c in m)) for x in said]
    found: list[Wish] = []
    for i, (side, x) in enumerate(zip(sides, said, strict=True)):
        if not x.any(*_TOPICS):
            if not i or x.any("UP", "DOWN") and len(x.words) <= 3:
                return []  # "animations aur badha do": more, not a second thing
            side = _carried(side, sides[i - 1])
        elif not acts[i] and not x.any("CAPITAL", "FONT", "SECOND", "MINUTE", "LETTERS", *(c for c, _v, _h in (*_EFFECTS, *_COLOURS))):
            side = f"{side} {next((a for a in (*acts[i + 1:], *reversed(acts[:i])) if a), '')} karo"
        wish = _read(side, custom_fonts)
        if wish is None and i and _said(sides[i - 1]).has("CAPTION"):
            wish = _read(_carried(side, sides[i - 1]), custom_fonts)
        if wish is None or any(set(wish.values) & set(f.values) for f in found):
            return []
        found.append(wish)
    return found


def wishes(text: str, *, custom_fonts: list | None = None) -> tuple[list[Wish], bool]:
    """Every setting this sentence asks for, clause by clause, and whether nothing in it was left over."""
    if not text or len(text) > 200 or re.search(r"https?://", text) or len(words(text)) > 34:
        return [], False
    low = " ".join(words(text))
    if _ONE_CLIP.search(low):
        return [], False
    if (_PATIENT.search(low) or _FASTER.search(low)) and (pace := _read(text, custom_fonts)):  # 0.8.8: "you keep cutting me off" is one thing, not two
        return [pace], True
    for pattern, plain in _SAYINGS:
        if plain.startswith("shorts length") and pattern.search(low):
            wish = _read(plain, custom_fonts)
            return ([wish] if wish else []), True
    parts, done, feels, rest, topics, waiting = clauses(text), [], [], [], "", ""
    for i, part in enumerate(parts):
        said, line = _said(part), " ".join(words(part))
        about = said.any(*(c for c in _TOPICS if c != "LENGTH")) or any(plain and pattern.search(line) for pattern, plain in _SAYINGS)
        state, taken = _statement(part), False
        if about and not said.any(*_DOING, "SET", "NOT") and not state and i + 1 < len(parts) and len(said.words) <= 4:
            waiting = f"{waiting} aur {part}".removeprefix(" aur ")  # "captions, memes aur music band karo"
            continue
        if waiting:
            part, waiting = f"{waiting} aur {part}", ""
        if topics and _said(topics).has("AUTOPILOT") and not said.has("AUTOPILOT") and said.any("SHORT", "CLIP"):
            part = f"autopilot {part}"
        elif topics and _MYSELF.search(line) and not about:
            continue
        elif topics and said.any("ANSWER") and said.any("HINDI", "ENGLISH"):
            pass
        elif topics and (not about or said.any("VOICE", "SOUND") and _IT.search(line) and not said.any("CAPTION", "MUSIC", "SFX", "MEME", "FONT")
                         or _said(topics).has("CAPTION") and said.any("FONT", "LETTERS") or _said(topics).any("SHORT", "CLIP") and not said.any("SHORT", "CLIP") and said.has("VIDEO")):
            if not said.any(*_DOING, "BIG", "SMALL", "MEDIUM", "SENTENCE", "CAPITAL", "NORMAL", "FAST", "SLOW", "QUIET", "FONT", "LETTERS") and said.number() is None or done and not _ORDERS.search(line):
                continue  # only a reason
            part, taken = _carried(part, topics), True
        found = [] if state else _both(part, custom_fonts)
        if not found and (wish := _read(part, custom_fonts)):
            found = [wish]
        if taken:
            found = [w for w in found if not any(set(w.values) & set(d.values) for d in done)]
        if about:
            topics = parts[i] + "".join(f" {plain}" for pattern, plain in _SAYINGS if plain and pattern.search(line))
        if state and not _DISLIKE.search(line) and not said.any("ON"):
            feels += [(w, parts[i]) for w in found]
        elif found:
            done += found
        elif not state and not taken and (about and said.any(*_DOING, "SET") or _OTHER.search(line)):
            rest.append(part)
    if not done:
        done = [f for w, part in feels if _more_than_feeling(part) and (f := _flipped(w))][-1:]
    merged: dict[str, Wish] = {}
    for w in done:  # the last word on a thing counts
        merged = {k: v for k, v in merged.items() if not set(v.values) & set(w.values)}
        merged[",".join(w.values)] = w
    return list(merged.values()), not rest


def read(text: str, *, custom_fonts: list | None = None) -> Wish | None:
    """The one setting this sentence asks for; None when it doesn't, when there are more, or when it is about one clip or one video."""
    found, _complete = wishes(text, custom_fonts=custom_fonts)
    return found[0] if len(found) == 1 else None


def _read(text: str, custom_fonts: list | None = None) -> Wish | None:
    if not text or len(text) > 170:
        return None
    line = " ".join(words(text))
    meant = [plain for pattern, plain in _SAYINGS if plain and pattern.search(line)]
    if "autopilot" in meant and "autopilot" not in line:  # "khud videos dhoond ke shorts banana band karo"
        text = f"autopilot {'band' if _said(text).any('OFF', 'NOT') else 'chalu'} karo"
    else:
        text = " ".join([text.strip().replace("fancy", ""), *meant])
    s = _said(text)
    low = " ".join(s.words)
    if not s.words or len(s.words) > 20:
        return None
    asks = _ASKS.search(re.sub(r"\bkitn[ai] bach\w*|\bkab\b(?= bhi)", "", low))
    if asks and not _POLITE.search(low) or re.search(r"\bkya\b|क्या", low) or re.search(r"^کیا|کیا ہے", low):
        return None
    if s.has("MEMORY") and not (s.any("YOU", "ME") and s.any("OFF", "ON", "NOT")):
        return None
    if re.search(r"\b(publish|upload|post|posting)\b|पोस्ट|अपलोड|پوسٹ|اپلوڈ", low) and not s.has("AUTOPILOT"):
        return None  # posting has its own rules
    state = _onoff(s)
    n = s.number()

    def wish(values: dict, en: str, hi: str) -> Wish:
        return Wish(values, (en, hi))

    # ---- the assistant itself
    about_it = s.any("SPEAK", "TALK", "ANSWER", "VOICE", "YOU") and not s.any("CAPTION", "MUSIC", "SFX", "EFFECT", "SHORT", "CLIP", "VIDEO", "NOISE")
    if s.any("VOICE", "SPEAK", "ANSWER", "TALK") and about_it:
        if s.has("FEMALE") and state != "off":
            return wish({"companion.voice_gender": "female", "companion.voice_en": "", "companion.voice_hi": "", "companion.voice": True}, "a woman's voice", "अब औरत की आवाज़")
        if s.has("MALE") and state != "off":
            return wish({"companion.voice_gender": "male", "companion.voice_en": "", "companion.voice_hi": "", "companion.voice": True}, "a man's voice", "अब मर्द की आवाज़")
        if not s.any("RENDER", "WORK"):
            if s.has("NORMAL") and s.any("SPEAK", "SPEED"):
                return wish({"companion.voice_speed": 1.0}, "my normal speed", "बोलने की नॉर्मल रफ़्तार")
            slow = s.has("SLOW") and not s.has("FAST") or s.has("DOWN", "SPEED")
            if slow != s.has("FAST") and (s.has("SPEAK") or s.has("SPEED") or s.has("TALK")) and not (s.has("FAST") and s.has("VOICE") and not s.any("SPEAK", "SPEED")):
                if s.has("NOT"):
                    slow = not slow
                return wish({"companion.voice_speed": ("by", -0.15 if slow else 0.15, 0.7, 1.4)}, "I speak a little slower" if slow else "I speak a little faster", "अब मैं थोड़ा धीरे बोलूँगा" if slow else "अब मैं थोड़ा तेज़ बोलूँगा")
    if s.any("SPEAK", "ANSWER", "TALK") and s.any("HINDI", "ENGLISH") and state != "off" and not s.any("CAPTION", "VIDEO", "CLIP", "SHORT"):
        if s.has("HINDI", "ENGLISH") and not s.has("SAME"):
            pass
        elif s.has("ENGLISH") and not s.has("HINDI"):
            return wish({"companion.language": "english"}, "I answer in English", "अब मैं इंग्लिश में जवाब दूँगा")
        elif s.has("HINDI") and not s.has("ENGLISH"):
            return wish({"companion.language": "hindi"}, "I answer in Hindi", "अब मैं हिंदी में जवाब दूँगा")
    if s.any("SPEAK", "ANSWER", "TALK") and re.search(r"\b(jis|same|whatever|whichever) \w*|\b(jismein|jis mein)\b|जिस|جس", low) and re.search(r"language|zaba+n|bhasha|zuba+n|भाषा|ज़बान|ज़ुबान|زبان", low):
        return wish({"companion.language": "same"}, "I answer in the language you use", "जिस ज़बान में आप बोलेंगे, उसी में जवाब दूँगा")
    if _PATIENT.search(low):  # 0.8.8
        return wish({"companion.pace": "patient"}, "I wait longer before I answer, so you can finish", "अब आपकी बात पूरी होने तक रुकूँगा, फिर जवाब दूँगा")
    if _FASTER.search(low):
        return wish({"companion.pace": "quick"}, "I answer sooner when you stop speaking", "अब आपके रुकते ही जल्दी जवाब दूँगा")
    if s.has("MIDDLE") and s.any("SPEAK", "ME", "YOU", "TALK") and (state or s.has("SET")) and not s.any("CLIP", "SHORT", "VIDEO", "CAPTION") and re.search(r"interrupt|tok|टोक|ٹوک|beech|bich|बीच|بیچ", low):
        on = state != "off"
        return wish({"companion.interrupt": on}, "you can cut in while I speak" if on else "I finish my sentence before I listen", "अब आप मेरी बात के बीच में बोल सकते हैं" if on else "अब मैं अपनी बात पूरी करके ही सुनूँगा")
    if s.has("MEMORY") and state in ("off", "on") and not s.any("CLIP", "SHORT", "VIDEO", "CAPTION") and len(s.words) <= 12 and (re.search(r"\b(memory|yaad ?dasht)\b|یادداشت|मेमोरी|याददाश्त", low) or re.search(r"(baat\w*|things|anything|what i (say|tell)|about me|बात\w*|बातें|باتیں|باتوں)", low)):
        on = state == "on"
        return wish({"companion.remember": on}, "I remember what you tell me" if on else "I no longer keep what you tell me", "अब आपकी बातें याद रखूँगा" if on else "अब आपकी बातें याद नहीं रखूँगा")
    if s.has("TELL") and (s.any("SELF") and s.any("FINISH", "WORK", "NOT", "OFF", "ON", "SHORT", "VIDEO", "CLIP") or s.has("FINISH") and s.any("WORK", "SHORT", "VIDEO", "CLIP") or re.search(r"notification|alert", low)) and not s.has("AUTOPILOT"):
        on = state != "off"
        return wish({"companion.talk_while_working": on}, "I tell you by myself when something is finished" if on else "I no longer speak up by myself", "काम पूरा होते ही ख़ुद बता दूँगा" if on else "अब ख़ुद से कुछ नहीं बताऊँगा")

    # ---- all work, Autopilot
    if s.has("AUTOPILOT"):
        if n and s.any("CLIP", "SHORT") and 1 <= n <= 10:
            return wish({"automation.clips_per_video": n}, f"Autopilot makes {n} Shorts from each video", f"ऑटोपायलट हर वीडियो से {n} शॉर्ट्स बनाएगा")
        if s.any("CLIP", "SHORT", "UP", "DOWN"):
            return None
        if state in ("on", "off") or s.has("SET"):
            on = state != "off"
            return wish({"automation.enabled": on}, "Autopilot on" if on else "Autopilot off", "ऑटोपायलट चालू" if on else "ऑटोपायलट बंद")
        return None
    paused = s.any("OFF", "PAUSED") or s.has("NOT") and s.has("WORK")
    things = s.any("CAPTION", "MEME", "MUSIC", "SFX", "EFFECT", "ANIMATION", "ZOOM", "TRANSITION", "SILENCE", "BROLL", "SPLIT", "PROGRESS", "BLUR", "NOISE", "FILLER", "COLOUR", "VOICE", "MIC", "LISTEN", "ICON") or s.any("SHORT", "CLIP") and not s.has("WORK")
    if not things and (s.has("WORK") and s.any("EVERY", "OFF", "PAUSED", "RESUME", "ON") or s.any("PAUSED", "RESUME") and s.has("EVERY") or low in ("pause", "resume", "pause karo", "resume karo")) and len(s.words) <= 11 and not s.has("AUTO"):
        if s.any("RESUME", "ON") and not s.any("OFF", "PAUSED", "NOT"):
            return wish({"control.paused": False}, "all work goes on", "सारा काम फिर से चालू")
        if paused and not (s.has("OFF") and s.has("NOT")) and s.any("EVERY", "PAUSED", "BIT", "VERY", "OFF"):
            if s.has("FINISH") and not s.any("OFF", "PAUSED") or re.search(
                    r"\b(khatam|khatm|poora|pura|mukammal|complete|done|finished|over)\s+(ho|hua|hui|hai|for)\b|(ख़त्म|खत्म|पूरा)\s*(हो|हुआ)|(ختم|مکمل)\s*(ہو|ہوا)|\b(is|am|are|i'm|work's)\s+(done|finished|over)\b", low):
                return None  # the owner's own work is over: that stops nothing here
            return wish({"control.paused": True}, "all work paused; say “resume” to go on", "सारा काम रोक दिया; “काम चालू करो” बोलेंगे तो फिर चलेगा")

    # ---- captions
    if s.has("CAPTION") or s.any("FONT", "LETTERS") and not s.any("SILENCE", "FILLER", "ZOOM") and s.any("FONT", "CAPITAL", "ROMAN", "BIG", "SMALL"):
        if s.has("FONT") or not s.any("GLOW", "NEON", "GOLD", "CHROME", "ICE", "BIG", "SMALL"):
            found = _font_named(s, _fonts(custom_fonts))
            if found and state != "off":
                return wish({"clips.caption_font": found[0]}, f"captions in {found[1]}", f"{found[1]} फ़ॉन्ट वाले कैप्शन")
        if s.has("ROMAN") or s.has("ENGLISH") and re.search(r"letters|huroo?f|haroof|harf|akshar|अक्षर|حروف", low):
            off = state == "off"
            return wish({"clips.caption_script": "spoken" if off else "latin"}, "captions in the letters of the language" if off else "captions in Roman letters", "कैप्शन उसी भाषा के अक्षरों में" if off else "कैप्शन रोमन अक्षरों में")
        if s.has("CAPITAL") or re.search(r"\ball caps\b", low):
            upper = state != "off"
            return wish({"clips.caption_case": "upper" if upper else "sentence"}, "captions in CAPITALS" if upper else "captions in normal letters", "कैप्शन बड़े (कैपिटल) अक्षरों में" if upper else "कैप्शन साधारण अक्षरों में")
        if s.has("SENTENCE") or s.has("NORMAL", "LETTERS"):
            return wish({"clips.caption_case": "sentence"}, "captions in normal letters", "कैप्शन साधारण अक्षरों में")
        for concept, value, hi in _EFFECTS:
            if s.has(concept):
                off = state == "off"
                return wish({"clips.caption_effect": "none" if off else value}, "captions without an effect" if off else f"{value} captions", "कैप्शन बिना इफ़ेक्ट के" if off else f"{hi} कैप्शन")
        if s.has("EFFECT") and state == "off":
            return wish({"clips.caption_effect": "none"}, "captions without an effect", "कैप्शन बिना इफ़ेक्ट के")
        size = "large" if s.has("BIG") else "small" if s.has("SMALL") else "medium" if s.has("MEDIUM") or s.has("NORMAL", "SIZE") else "large" if s.has("SIZE") and s.has("UP") else "small" if s.has("SIZE") and s.has("DOWN") else ""
        if size and s.has("BIG", "SMALL"):  # "too big, make them smaller"
            size = "large" if low.rfind("bada") > low.rfind("chhot") else "small"
        if size:
            if s.has("NOT"):
                size = {"large": "small", "small": "large"}.get(size, size)
            return wish({"clips.caption_size": size}, f"{size} captions", {"large": "बड़े कैप्शन", "small": "छोटे कैप्शन", "medium": "मीडियम कैप्शन"}[size])
        if s.has("CAPTION") and state != "off" and not s.any("COLOUR") and (place := next((p for p, said in _CAPTION_PLACES if said.search(low)), "")):
            return wish({"clips.caption_place": place}, {"low": "captions at the bottom", "middle": "captions in the middle", "high": "captions at the top"}[place],
                        {"low": "कैप्शन नीचे", "middle": "कैप्शन बीच में", "high": "कैप्शन ऊपर"}[place])
        rest = s.left("CAPTION", "OFF", "GONE", "ON", "NOT", "SET", "EVERY", "KEEP", "VERY", "WRITE", "CLIP", "SHORT", "VIDEO", "GO", "ME", "BIT", "RESUME", "BACKGROUND")
        rest = [w for w in rest if w not in ("without", "any", "out", "them", "wala", "wale", "wali", "ye", "i", "you", "mere", "meri", "my", "going", "forward", "नीचे", "neeche", "screen", "burn", "burned", "वाले", "मेरे", "میرے", "نیچے")]
        if len(rest) <= 1 and state in ("on", "off") and not s.any("COLOUR"):
            on = state == "on"
            return wish({"clips.burn_captions": on}, "with captions" if on else "without captions", "कैप्शन चालू" if on else "कैप्शन बंद")
        return None

    # ---- what is cut out of the sound: "khamoshi mat kaato", "umm hata do", "shor saaf karo"
    for concept, key, en, hi in (("FILLER", "clips.remove_filler_words", "“umm” and “uh”", "“अम्म” और “आह”"), ("SILENCE", "clips.remove_silences", "silences", "ख़ामोशियाँ"), ("NOISE", "clips.voice_cleanup", "background noise", "पीछे का शोर")):
        if s.has(concept) and not s.has("MUSIC"):
            removing = s.any("CUT", "GONE")
            stop = s.has("OFF") or s.has("NOT") or s.has("KEEP") or bool(re.search(r"\b(keep|leave|rehne|rahne|don't)\b|रहने|رہنے", low))
            if not removing and not stop and not s.any("ON", "DOWN", "SET", "EVERY"):
                return None
            removes = not stop if removing else (s.has("OFF") and not s.has("NOT")) or s.any("DOWN", "ON") and not stop or concept == "NOISE" and not stop
            if s.has("OFF") and not removing and concept == "NOISE" and re.search(r"clean ?up|removal|reduction", low):
                removes = False
            return wish({key: removes}, f"{en} are cut out" if removes else f"{en} stay in", f"{hi} हट जाएँगी" if removes and concept == "SILENCE" else f"{hi} हट जाएगा" if removes else f"{hi} रहने दूँगा")
    # ---- music and sound effects
    if s.any("SFX") or s.has("SOUND") and (s.has("EFFECT") or not s.any("MUSIC", "VOICE")) or s.has("EFFECT") and s.has("VOICE") or s.has("EFFECT") and low.count("effect") and s.any("VOICE", "SOUND"):
        volume = bool(re.search(r"volume|वॉल्यूम|والیوم|loud|quiet|dheem|dhim|धीम|دھیم", low)) or s.has("VOICE") and s.has("EFFECT") and s.any("UP", "DOWN")
        if volume and s.any("UP", "DOWN", "QUIET") and state != "off":
            up = s.has("UP") and not s.has("DOWN")
            return wish({"clips.sfx_volume_db": ("by", 5 if up else -5, -30, -6)}, "louder sound effects" if up else "quieter sound effects", "साउंड इफ़ेक्ट तेज़" if up else "साउंड इफ़ेक्ट धीमे")
        if s.has("DOWN") or s.has("QUIET"):
            return wish({"clips.sound_effects": "soft"}, "soft sound effects", "हल्के साउंड इफ़ेक्ट")
        if state:
            value = {"off": "off", "on": "auto", "more": "full"}[state]
            return wish({"clips.sound_effects": value}, {"off": "without sound effects", "auto": "with sound effects", "full": "more sound effects"}[value], {"off": "साउंड इफ़ेक्ट बंद", "auto": "साउंड इफ़ेक्ट चालू", "full": "ज़्यादा साउंड इफ़ेक्ट"}[value])
        return None
    if s.has("MUSIC"):
        if n and re.search(r"\bdb\b|decibel|डीबी|डेसिबल|ڈی بی", low):
            return wish({"clips.music_volume_db": -min(40, max(6, n))}, f"music at -{n} dB", f"म्यूज़िक माइनस {n} डीबी पर")
        if _LOUD.search(low) or _FAINT.search(low):
            up = bool(_LOUD.search(low))  # said as a complaint: wishes() turns it round
            return wish({"clips.music_volume_db": ("by", 5 if up else -5, -40, -6)}, "louder music" if up else "quieter music", "म्यूज़िक तेज़" if up else "म्यूज़िक धीमा")
        if s.any("UP", "DOWN", "BIG", "SMALL", "QUIET", "SLOW", "FAST") and not (s.any("OFF", "GONE")):
            up = s.any("UP", "BIG", "FAST") and not s.any("DOWN", "SMALL", "SLOW", "QUIET")
            if s.has("NOT"):
                up = not up
            step = 3 if s.has("BIT") else 8 if s.has("VERY") else 5
            return wish({"clips.music_volume_db": ("by", step if up else -step, -40, -6)}, "louder music" if up else "quieter music", "म्यूज़िक तेज़" if up else "म्यूज़िक धीमा")
        if state in ("on", "off") and not s.any("CLIP") and len(s.words) <= 9:
            on = state == "on"
            return wish({"clips.use_licensed_music": on}, "with music from your Library" if on else "without music", "आपकी लाइब्रेरी का म्यूज़िक चालू" if on else "म्यूज़िक बंद")
        return None

    # ---- how many, how long
    makes = s.any("SHORT", "CLIP", "VIDEO")
    if n is None and s.has("MINUTE") and re.search(r"\b(a|one|ek) (minute|min)\b", low):
        n = 60 if s.has("LENGTH") or s.has("EVERY") else None
    if n and makes and s.any("SECOND", "MINUTE", "LENGTH") and (s.any("SECOND", "MINUTE")):
        habit = s.any("EVERY", "LENGTH") or re.search(r"rakh|रख|رکھ|keep|should|karo$|kar do$|करो$|कर दो$|کر دو$|banaya kar|बनाया कर|بنایا کر|chahiye|चाहिए|چاہیے|\bset\b|\bhon?\b|\bhone\b|हों|हो$|ہوں|\b(?:them|unko|inko|unhe|inhe)\b|from now|max|zyada se|se zyada|under|limit", low)
        seconds = (s.number("SECOND") or n) if s.has("SECOND") else (s.number("MINUTE") or (1 if n == 60 else n)) * 60
        if habit and 10 <= seconds <= 75 and not re.search(r"\b(chhot|shorter|longer|lamb[ai] kar|trim)\w*", low):
            near = min((20, 30, 45, 60), key=lambda x: abs(x - seconds))
            if near == seconds:
                return wish({"clips.length_mode": str(near)}, f"Shorts of about {near} seconds", f"लगभग {near} सेकंड के शॉर्ट्स")
            return wish({"clips.length_mode": "custom", "clips.min_seconds": max(3, seconds - 6), "clips.max_seconds": seconds + 4}, f"Shorts of about {seconds} seconds", f"लगभग {seconds} सेकंड के शॉर्ट्स")
        return None
    if s.any("SHORT", "CLIP") and s.has("LENGTH") and s.has("AUTO"):
        return wish({"clips.length_mode": "auto"}, "I choose each Short's length", "शॉर्ट्स की लंबाई मैं ख़ुद चुनूँगा")
    if s.any("SHORT", "CLIP") and (m := re.search(r"\b(?:ek|one|a|per|har|each|every) video\w*\b(.*)", low)) and (after := _said(m[1]).number()):
        n = after  # "ek video se bas 2 nikala karo"
    if n and s.any("SHORT", "CLIP") and 1 <= n <= 30 and (s.has("EVERY") and s.any("VIDEO", "SET", "SHORT") or re.search(r"\b(default|by default|per video|a video|ek video|one video|fi video)\b|एक वीडियो|ایک ویڈیو|फ़ी वीडियो|فی ویڈیو", low) and not re.search(r"\b(this|is|iss)\b|इस|اس", low) or s.has("NUMBER") and s.has("SET")):
        m = re.search(r"(\d{1,2})(?= ?(shorts?|clips?|reels?|शॉर्ट\S*|क्लिप\S*|रील\S*|شارٹ\S*|کلپ\S*|ریل\S*))", low)
        near = s.number("SHORT") or s.number("CLIP")
        n = int(m[1]) if m else n if n > 1 else near or n
        return wish({"clips.default_count": n}, f"{n} Shorts from each video", f"हर वीडियो से {n} शॉर्ट्स")

    # ---- the picture
    if s.has("PROGRESS") and state:
        return wish({"clips.progress_bar": state != "off"}, "without the progress bar" if state == "off" else "with a progress bar", "प्रोग्रेस बार बंद" if state == "off" else "प्रोग्रेस बार चालू")
    if s.has("SPLIT") and (state or s.has("SET")):
        off = state == "off"
        return wish({"visual.split_screen": "off" if off else "auto"}, "without a split screen" if off else "split screen when people talk together", "स्प्लिट स्क्रीन बंद" if off else "स्प्लिट स्क्रीन चालू")
    if s.has("BROLL") and state:
        return wish({"visual.broll": state != "off"}, "without B-roll" if state == "off" else "with B-roll pictures", "बी-रोल बंद" if state == "off" else "बी-रोल चालू")
    if s.has("BLUR") and (state or s.has("SET")):
        off = state == "off" or s.has("CLEAR")
        return wish({"clips.focus_blur": "off" if off else "on"}, "without the background blur" if off else "with a blurred background", "पीछे का धुंधलापन बंद" if off else "पीछे का बैकग्राउंड धुंधला")
    if s.has("ZOOM") and state and not re.search(r"\bi (?:love|like)\b", low):
        off = state == "off"
        return wish({"clips.word_zoom": "off", "clips.camera_moves": "still", "clips.punch_in_zoom": False} if off else {"clips.word_zoom": "on", "clips.camera_moves": "auto", "clips.punch_in_zoom": True}, "without zooms" if off else "with zooms", "ज़ूम बंद" if off else "ज़ूम चालू")
    if s.has("TRANSITION") and state:
        off = state == "off"
        return wish({"clips.transitions": "off" if off else "auto"}, "without transitions" if off else "with transitions", "ट्रांज़िशन बंद" if off else "ट्रांज़िशन चालू")
    for concept, key, values, en, hi in (("MEME", "clips.memes", {"off": "off", "on": "on", "more": "more", "less": "on"}, "memes and stickers", "मीम और स्टिकर"),
                                         ("ANIMATION", "clips.animations", {"off": "off", "on": "auto", "more": "more", "less": "auto"}, "animations", "एनिमेशन"),
                                         ("ICON", "clips.keyword_icons", {"off": "off", "on": "on", "more": "on", "less": "auto"}, "icons", "आइकन")):
        if s.has(concept) and state and not s.has("AUTO") and not re.search(r"\b(animated scenes?|scenes?)\b", low):
            words_en, words_hi = {"off": ("without {}", "{} बंद"), "on": ("with {}", "{} चालू"), "more": ("more {}", "ज़्यादा {}"), "less": ("fewer {}", "कम {}")}[state]
            return wish({key: values[state]}, words_en.format(en), words_hi.format(hi))
    coloured = s.any("COLOUR", "VIDEO", "SHORT", "CLIP") or len(s.words) <= 6
    if coloured and s.has("BLACK", "WHITE"):
        off = state == "off"
        return wish({"clips.color_look": "none" if off else "bw"}, "natural colours" if off else "black and white", "असली रंग" if off else "ब्लैक एंड वाइट रंग")
    if s.has("COLOUR") or coloured and s.any("CINEMATIC", "VIVID", "VINTAGE", "MOODY"):
        if s.has("COLOUR") and re.search(r"\b(natural|asli|original|real|normal|none|plain|simple)\b|असली|नॉर्मल|اصلی|قدرتی", low) or s.has("COLOUR") and state == "off" and re.search(r"look|filter|grad", low) and not s.any(*[c for c, _v, _h in _COLOURS]):
            return wish({"clips.color_look": "none"}, "natural colours", "असली रंग")
        for concept, value, hi in _COLOURS:
            if s.has(concept) and not (concept == "FILMLOOK" and not s.has("COLOUR")):
                off = state == "off"
                return wish({"clips.color_look": "none" if off else value}, "natural colours" if off else f"{value} colours", "असली रंग" if off else f"{hi} रंग")
        return None
    if s.any("RENDER", "QUALITY") and not s.any("VOICE", "SOUND", "MUSIC") or s.has("FAST") and s.any("SHORT", "VIDEO", "CLIP") and re.search(r"ban(a|ao|aya|ne)|बना|بنا|make", low) and s.any("EVERY", "QUALITY"):
        if s.has("BALANCED") or s.has("FAST") and not (s.has("BEST") and not s.has("DOWN")) or s.has("QUALITY") and s.has("DOWN"):
            return wish({"clips.render_quality": "balanced"}, "faster rendering, a little less fine", "तेज़ रेंडरिंग, क्वालिटी थोड़ी कम")
        if s.has("BEST") or s.has("QUALITY") and s.any("UP", "BIG", "VERY") or s.has("SLOW") and s.has("QUALITY"):
            return wish({"clips.render_quality": "best"}, "best quality", "सबसे अच्छी क्वालिटी")
        return None
    if s.has("AUTO") and (s.any("EVERY", "VERY", "EDITING") or re.search(r"\bfull auto\b|\bauto ?mode\b", low)) and (state or s.has("SET")):
        on = state != "off" and not s.has("MANUAL")
        return wish({"clips.full_auto": on}, "everything on Auto" if on else "Auto off: your own choices count", "सब कुछ ऑटो पर" if on else "ऑटो बंद: आपकी अपनी पसंद चलेगी")
    return None
