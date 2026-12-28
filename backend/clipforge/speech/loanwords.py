"""English words inside Hindi speech, written back in English for Hinglish captions (0.10.0): "सैटेलाइट" → satellite, "मोटिवेशन" → motivation.

A speech model writes them in Hindi letters. Two questions, answered without a network: is this an English word at all (its letter groups,
learned from word pairs people wrote), and which one (by its sound, against a pronouncing dictionary). A Hindi word stays Hindi.

Data: assets/speech/english_in_hindi.json.gz, made from the CMU Pronouncing Dictionary (BSD) and the mined word pairs of Aksharantar (CC0)."""

from __future__ import annotations

import functools
import gzip
import json
import re
import unicodedata
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "assets" / "speech" / "english_in_hindi.json.gz"
_DOT, _HALT = "\u093c", "\u094d"
#: One sign per sound; t/d as in "take" (T, D) and as in "think/that" (t, d) stay apart, short and long i and u too.
_LETTERS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ", "kkggnccjjnTTDDnttddnpfbbmyrlvSSshl", strict=True))
_VOWELS = {"अ": "a", "आ": "A", "इ": "i", "ई": "I", "उ": "u", "ऊ": "U", "ए": "E", "ऐ": "Q", "ओ": "o", "औ": "o", "ऑ": "o", "ऍ": "Q", "ऋ": "ri"}
_SIGNS = {"ा": "A", "ि": "i", "ी": "I", "ु": "u", "ू": "U", "े": "E", "ै": "Q", "ो": "o", "ौ": "o", "ॉ": "o", "ॅ": "Q", "ृ": "ri"}
_FRAME = str.maketrans({"T": "t", "D": "d", "j": "s", "z": "s", "S": "s", "c": "s", "m": "n", "y": None, "h": None, **dict.fromkeys("aAiIuUEQo")})
_NEAR = {"aA": .2, "Ao": .35, "ao": .3, "Ea": .3, "Qa": .35, "Ei": .4, "Qi": .45, "EI": .45, "QI": .5, "ia": .35, "Ia": .4, "uo": .4, "Uo": .45, "AE": .6, "AQ": .65, "ua": .45, "Ua": .5,
         "Tt": .4, "Dd": .4, "sS": .4, "sz": .15, "jz": .05, "js": .5, "jS": .6, "nm": .5, "cS": .5, "zS": .6, "cj": .8, "iI": .12, "uU": .12, "EQ": .12, "iy": .1, "Iy": .1}
_NEAR = {frozenset(k): v for k, v in _NEAR.items()}
_SKIP = {"a": .15, **dict.fromkeys("AiIuUEQo", .6), "y": .35, "h": .5, "r": .8}
_VOWEL = frozenset("aAiIuUEQo")
#: Everyday Hindi words that sound like an English one.
HINDI = frozenset(
    """चीज़ चीज लायक अन्दर अंदर फैल अनेक स्वर फूट कान बल फल मिट काट पीपल पैर वर्गीय सैनिक लूट कंबल इन्कार इंकार फर्क फ़र्क मर रस परस्पर लैस कमर बीज
    प्रबल नस्लीय मेज मेज़ रद्द अक्सर डर बीस गैर ग़ैर आस बर्फ बर्फ़ इसपर सटीक आपस नस्ल कब्र क़ब्र मांस सन फैसले फ़ैसले फैसला फ़ैसला फैले फैला
    फैली सैर कीट बंद बम बस इन उन उस इस अब जब तब कब जो दो सो लो बोल खोल मोल तोल गोल मिल दिल बिल नल कल पल हल चल जल मन तन धन वन बन गुन रन मान जान
    शान पान दान हर सर पर कर भर मार हार चार यार वार बार पार कार डाल माल चाल हाल ढाल काल साल बाल लाल सेब लोग रोग योग भोग मेला केला रेला चेला अकेला
    सेवा मेवा सीमा बीमा कीमा मीठा सीधा पीला नीला ढीला मेरा तेरा डेरा सवेरा काफी काफ़ी बोली गोली होली डोली खोली रोटी मोटी छोटी चोटी बेटी पेटी
    मोटा छोटा बेटा आटा काटा कटा लौटा टूटा टूट टूटे छूट लौट डूब डरा डरे डटा डाला डाली डाले डालना टिका टेढ़ा टाल टालना टांग डंडा अंडा झंडा ठंडा
    ठंडी अंडे घंटा बंटा टंकी डंक सटा हटा हटाना मिटा मिटाना काटना लौटना छूटना टूटना मिटना डूबना डरना बैठ बैठे बैठा हट फट फटा रट कट्टर टक्कर चक्कर
    शक्कर पक्का सच्चा बच्चा कच्चा कच्ची बच्चे बच्ची पत्ता कुत्ता सत्ता पता माता नाता खाता जाता सारे मारे हारे तारे प्यारे राम श्याम शाम आम काम
    नाम दाम जाम वर्ग मार्ग वर्ष हर्ष स्पर्श शर्म गर्म नर्म कर्म धर्म मर्द दर्द सर्द ज़र्द फर्श फ़र्श अर्थ कैद क़ैद मैल बैल तैर खैर ख़ैर गैंडा
    पैदा पैदल मैदान हैरान बैर शैतान सैलाब कैसे जैसे वैसे ऐसे फ़ौज फौज मौज़ मौज कौन मौन शौक फ़ैज़ मज़ा सज़ा रज़ा क़र्ज़ कर्ज मर्ज़ी मर्जी अर्ज़ी
    फ़र्ज़ फर्ज तर्ज़ रोज़ रोज़ा रोज रोज़ाना ज़ोर जोर शोर मोर चोर सर्दी गर्मी नरमी कमी नमी ज़मीन जमीन रंगीन संगीन बेहद बेशक बेकार बेचैन बेवजह
    बेसन बर्तन कार्य आर्य राज्य मूल्य सत्य नित्य समान सामान सम्मान अनुमान विमान आसमान परिवार आकार प्रकार विचार प्रचार संचार व्यापार समाचार
    अत्याचार इनाम ईमान इमारत ईनाम रफ़्तार रफ्तार सिर्फ सिर्फ़ उर्फ तरफ तरफ़ शरीफ तारीफ तारीफ़ साफ माफ हाफ़िज़ सफर सफ़र सफेद सफ़ेद फसल फ़सल फिसल
    अफसोस अफ़सोस अफसर अफ़सर दफ़्तर दफ्तर ज़हर ज़िद ज़िला जिला ज़ुल्म ज़ाहिर नज़र नजर नज़दीक अंदाज़ अंदाज आज़ाद बाज़ार बाजार हज़ारों ताज़ा ताज़ी
    मेज़बान रोकना मैं वे वो सौ कर्ज़""".split())
#: Names of places and people, months and firms, which take a capital.
NAMES = frozenset(
    """africa african america american asia asian australia australian austria austrian belgium brazil britain british california canada canadian
    chicago china chinese christmas cuba denmark dubai egypt england english europe european finland florida france french german germany greece
    greek holland hollywood hong iceland india indian indonesia iran iraq ireland irish israel italian italy jamaica japan japanese kashmir
    kenya korea korean london malaysia mexico moscow nepal netherlands nigeria norway oxford harvard cambridge pakistan pakistani paris
    philippines poland portugal qatar russia russian scotland singapore spain spanish sweden swedish switzerland syria taiwan texas thailand
    tokyo toronto turkey turkish ukraine vancouver vietnam washington york zealand amsterdam berlin boston sydney melbourne manchester liverpool
    barcelona google facebook amazon microsoft netflix instagram youtube twitter spotify uber tesla apple samsung nokia disney monday tuesday
    wednesday thursday friday saturday sunday january february april june july august september october november december adam alex albert alice
    andrew anna arthur charles charlie chris daniel david edward elizabeth emma frank george harry henry jack jacob james jennifer jessica john
    johnson jones joseph kevin linda lisa maria mark martin mary michael mike nelson oliver paul peter richard robert roger ronaldo messi sarah
    simon smith steve steven stephen thomas tony trump victoria william wilson islam muslim hindu christian buddha jesus bible quran internet
    olympic olympics titanic""".split()) - {"internet", "apple", "mark", "turkey"}


#: Everyday words whose sound alone is not enough (क्लास is as near to "close" as to "class"), and letters said one by one (सीईओ). "~" is a space.
COMMON = {k: v.replace("~", " ") for k, v in (p.split("=") for p in """एम्बुलेंस=ambulance रेस्टोरेंट=restaurant मार्जिन=margin एनवायरनमेंट=environment ब्रोकर=broker मोनेटाइजेशन=monetization फार्मेसी=pharmacy लंच=lunch शेफ=chef कूरियर=courier आर्टिस्ट=artist एडवांस=advance कलीग=colleague नेचर=nature वेदर=weather अर्थक्वेक=earthquake हरिकेन=hurricane कंपनियों=companies कंपनियां=companies कंपनियाँ=companies पार्टियों=parties फैक्ट्रियों=factories
कप=cup कप्स=cups बजट=budget स्टॉक=stock स्टॉक्स=stocks सेल=sale इन्फ्लुएंसर=influencer इन्फ्लुएंसर्स=influencers क्लास=class बुक=book बुक्स=books
गोल=goal जिम=gym वेट=weight मेडिसिन=medicine मूवी=movie मूवीज=movies हीरो=hero हीरोइन=heroine विलेन=villain थिएटर=theatre गिटार=guitar फैंस=fans
फैन=fan सेल्फी=selfie पिज्जा=pizza आइसक्रीम=ice~cream शूज=shoes स्पीकर=speaker इंजीनियर=engineer इंजीनियरिंग=engineering पुलिस=police
इंश्योरेंस=insurance इंजन=engine पासपोर्ट=passport वीजा=visa वीज़ा=visa गेट=gate टिकट=ticket होटल=hotel अफ्रीका=Africa अफ़्रीका=Africa अफ्रीकी=African
अफ़्रीकी=African अमेरिका=America अमरीका=America अमेरिकी=American कनाडा=Canada इंडिया=India लंदन=London दुबई=Dubai पाकिस्तान=Pakistan यूरोप=Europe
फ्रांस=France फ़्रांस=France जर्मनी=Germany जापान=Japan चाइना=China रशिया=Russia न्यूयॉर्क=New~York मुंबई=Mumbai दिल्ली=Delhi कराची=Karachi
लाहौर=Lahore ऑस्ट्रेलिया=Australia इंग्लैंड=England इटली=Italy स्पेन=Spain ब्राजील=Brazil यूक्रेन=Ukraine इजराइल=Israel इजरायल=Israel सऊदी=Saudi
नेपाल=Nepal बांग्लादेश=Bangladesh श्रीलंका=Sri~Lanka एक्सपीरियंस=experience फॉर्मूला=formula रिज्यूमे=resume सीईओ=CEO किचन=kitchen टीवी=TV
स्विच=switch मेडल=medal फिलॉसफी=philosophy सर्जरी=surgery जंगल=jungle फार्म=farm नेचुरल=natural मशीन=machine मशीनें=machines हैकर=hacker फीचर=feature
फीचर्स=features बग=bug मदर=mother फादर=father ब्रदर=brother सिस्टर=sister बेबी=baby हॉरर=horror सीजन=season सीज़न=season यूएस=US यूके=UK यूएई=UAE
एआई=AI सीसीटीवी=CCTV एटीएम=ATM पीसी=PC डीजे=DJ वीआईपी=VIP ओके=okay जीपीएस=GPS यूएसबी=USB पीडीएफ=PDF ईएमआई=EMI जीएसटी=GST आईडी=ID आईपीएल=IPL सीए=CA
एमबीए=MBA एनजीओ=NGO डीएनए=DNA सीपीयू=CPU जीपीयू=GPU एचआर=HR आईटी=IT यूआई=UI यूपीआई=UPI एसयूवी=SUV सिग्नेचर=signature सप्लाई=supply
बूटस्ट्रैप=bootstrap पिच=pitch ट्रेडिंग=trading ट्रेडर=trader ट्रेड=trade डोनेशन=donation बल्ब=bulb सोफा=sofa टोल=toll गैरेज=garage शुगर=sugar
शॉवर=shower सैलून=salon टीशर्ट=t-shirt सिनेमा=cinema डांस=dance डांसर=dancer कैमरामैन=cameraman कंसोल=console वॉचमैन=watchman कूपन=coupon पास्ट=past
लकी=lucky हार्ड=hard इजी=easy ईजी=easy फास्ट=fast वीक=week चांस=chance आइडिया=idea आइडियाज=ideas रूल=rule रूल्स=rules क्वेश्चन=question
क्वेश्चंस=questions आंसर=answer एग्जांपल=example एग्ज़ाम्पल=example ओबवियसली=obviously सर=sir वॉव=wow हेलो=hello हैलो=hello हाय=hi चेंज=change
मिस=miss लव=love हग=hug नेशनल=national इंटरनेशनल=international पोटैशियम=potassium आयोडीन=iodine कैमरा=camera कैमरे=camera वीडियो=video वीडियोज=videos
वीडियोज़=videos चैनल=channel मोबाइल=mobile फोन=phone फ़ोन=phone लैपटॉप=laptop कंप्यूटर=computer कम्प्यूटर=computer इंटरनेट=internet गूगल=Google
फेसबुक=Facebook यूट्यूब=YouTube इंस्टाग्राम=Instagram व्हाट्सएप=WhatsApp व्हाट्सऐप=WhatsApp वॉट्सऐप=WhatsApp ट्विटर=Twitter टिकटॉक=TikTok
नेटफ्लिक्स=Netflix अमेजन=Amazon अमेज़न=Amazon टेस्ला=Tesla एप्पल=Apple ऐप=app एप=app ऐप्स=apps एप्स=apps डॉक्टर=doctor डॉक्टर्स=doctors टीचर=teacher
स्टूडेंट=student स्टूडेंट्स=students स्कूल=school कॉलेज=college यूनिवर्सिटी=university पेपर=paper डिग्री=degree कोर्स=course नोट्स=notes
होमवर्क=homework मैथ=math मैथ्स=maths साइंस=science हिस्ट्री=history इंग्लिश=English हॉस्पिटल=hospital कोर्ट=court केस=case जज=judge
बैंक=bank पार्टी=party मीटिंग=meeting कंपनी=company कम्पनी=company कंपनीज=companies बिजनेस=business बिज़नेस=business ऑफिस=office ऑफ़िस=office जॉब=job
बॉस=boss मैनेजर=manager सैलरी=salary टैक्स=tax लोन=loan मार्केट=market मार्केटिंग=marketing ब्रांड=brand ब्रांड्स=brands कस्टमर=customer
कस्टमर्स=customers प्रोडक्ट=product प्रोडक्ट्स=products सर्विस=service प्रॉफिट=profit लॉस=loss डील=deal डिस्काउंट=discount पेमेंट=payment कैश=cash
कार्ड=card शॉप=shop मॉल=mall फ्री=free डेटा=data डाटा=data फाइल=file स्क्रीन=screen कोड=code कोडिंग=coding सर्वर=server गेम=game गेम्स=games
गेमिंग=gaming प्लेयर=player प्लेयर्स=players टीम=team मैच=match क्रिकेट=cricket फुटबॉल=football कोच=coach स्कोर=score रन=run
विकेट=wicket बैट=bat बॉल=ball ट्रॉफी=trophy ट्रेन=train कार=car कारें=cars बाइक=bike ट्रक=truck टैक्सी=taxi फ्लाइट=flight एयरपोर्ट=airport रोड=road
सिटी=city स्टेशन=station पेट्रोल=petrol डीजल=diesel बैटरी=battery चार्जर=charger चार्ज=charge पावर=power लाइट=light फ्रिज=fridge बेड=bed रूम=room
बाथरूम=bathroom फ्लैट=flat टेबल=table चेयर=chair ग्लास=glass प्लेट=plate बोतल=bottle बॉटल=bottle कॉफी=coffee कॉफ़ी=coffee जूस=juice बर्गर=burger
चॉकलेट=chocolate केक=cake चिकन=chicken राइस=rice ब्रेड=bread बिस्कुट=biscuit फ्रूट=fruit सलाद=salad शर्ट=shirt जींस=jeans ड्रेस=dress बैग=bag
वॉच=watch फैशन=fashion मेकअप=makeup प्रॉब्लम=problem प्रॉब्लम्स=problems सॉल्यूशन=solution टाइम=time लाइफ=life वर्ल्ड=world पीपल=people फ्रेंड=friend
फ्रेंड्स=friends फैमिली=family फ़ैमिली=family मम्मी=mummy पापा=papa अंकल=uncle आंटी=aunty वाइफ=wife हस्बैंड=husband गर्लफ्रेंड=girlfriend
बॉयफ्रेंड=boyfriend मैरिज=marriage बर्थडे=birthday गिफ्ट=gift सॉरी=sorry थैंक्यू=thank~you थैंक=thank यू=you प्लीज=please प्लीज़=please येस=yes नो=no
गुड=good बेस्ट=best बैड=bad नाइस=nice सुपर=super न्यू=new ओल्ड=old बिग=big स्मॉल=small हाई=high फुल=full हाफ=half डबल=double सिंगल=single लास्ट=last
फर्स्ट=first फ़र्स्ट=first सेकंड=second मिनट=minute नंबर=number नम्बर=number परसेंट=percent पर्सेंट=percent मिलियन=million बिलियन=billion डॉलर=dollar
डॉलर्स=dollars पॉइंट=point लेवल=level टॉप=top स्टार्ट=start स्टॉप=stop एंड=and ट्राई=try वर्क=work यूज=use यूज़=use चेक=check सेट=set सेव=save
डिलीट=delete डाउनलोड=download अपलोड=upload शेयर=share लाइक=like कमेंट=comment कमेंट्स=comments सब्सक्राइब=subscribe फॉलो=follow फॉलोअर्स=followers
लिंक=link पोस्ट=post स्टोरी=story रील=reel रील्स=reels शॉर्ट्स=shorts वायरल=viral कंटेंट=content क्रिएटर=creator क्रिएटर्स=creators एडिटिंग=editing
एडिट=edit एल्गोरिदम=algorithm व्यूज=views व्यूज़=views पॉडकास्ट=podcast इंटरव्यू=interview न्यूज=news न्यूज़=news रिपोर्ट=report मीडिया=media
फोटो=photo फ़ोटो=photo पिक्चर=picture फिल्म=film फ़िल्म=film फिल्में=films एक्टर=actor एक्ट्रेस=actress सॉन्ग=song म्यूजिक=music म्यूज़िक=music
शो=show सीन=scene स्टार=star स्टेज=stage कॉमेडी=comedy जोक=joke फनी=funny ड्रामा=drama फिट=fit फिटनेस=fitness हेल्थ=health हेल्दी=healthy बॉडी=body
हार्ट=heart ब्रेन=brain माइंड=mind माइंडसेट=mindset डाइट=diet एक्सरसाइज=exercise प्रोटीन=protein कैंसर=cancer वायरस=virus टेस्ट=test स्ट्रेस=stress
डिप्रेशन=depression मोटिवेशन=motivation कॉन्फिडेंस=confidence सक्सेस=success सक्सेसफुल=successful फेल=fail फेलियर=failure गोल्स=goals फोकस=focus
हैबिट=habit हैबिट्स=habits स्किल=skill स्किल्स=skills टैलेंट=talent लीडर=leader प्लान=plan प्लानिंग=planning सिस्टम=system प्रोसेस=process
प्रोजेक्ट=project रिस्क=risk रिजल्ट=result रिज़ल्ट=result क्वालिटी=quality लिमिट=limit कंट्रोल=control प्रेशर=pressure इमोशन=emotion इमोशनल=emotional
फील=feel फीलिंग=feeling हैप्पी=happy सैड=sad क्रेजी=crazy सीरियस=serious नॉर्मल=normal स्पेशल=special पर्सनल=personal प्राइवेट=private पब्लिक=public
सोशल=social पॉलिटिक्स=politics गवर्नमेंट=government मिनिस्टर=minister इलेक्शन=election वोट=vote आर्मी=army सिक्योरिटी=security पासवर्ड=password
अकाउंट=account हैक=hack स्कैम=scam फ्रॉड=fraud क्राइम=crime मर्डर=murder जेल=jail पावरफुल=powerful एनर्जी=energy साइंटिस्ट=scientist स्पेस=space
रॉकेट=rocket रोबोट=robot टेक्नोलॉजी=technology इंडस्ट्री=industry फैक्ट्री=factory इकोनॉमी=economy इन्वेस्ट=invest इन्वेस्टमेंट=investment
इन्वेस्टर=investor क्रिप्टो=crypto बिटकॉइन=bitcoin वॉलेट=wallet स्मार्टफोन=smartphone डिसीजन=decision फ्यूचर=future मॉडर्न=modern कल्चर=culture
लोकल=local लोकेशन=location पार्क=park गाइज=guys ब्रो=bro मैडम=madam मैम=ma'am एक्चुअली=actually बेसिकली=basically डेफिनेटली=definitely
लिटरली=literally फाइनली=finally परफेक्ट=perfect इंपॉर्टेंट=important इम्पोर्टेन्ट=important पॉसिबल=possible इम्पॉसिबल=impossible डिफरेंट=different
डिफिकल्ट=difficult सिंपल=simple सिम्पल=simple इंटरेस्टिंग=interesting अमेजिंग=amazing ब्यूटीफुल=beautiful एक्साइटेड=excited शॉक=shock शॉकिंग=shocking
सीक्रेट=secret मिस्ट्री=mystery रियल=real रियली=really फेक=fake रीजन=reason पॉइंट्स=points टॉपिक=topic स्टेप=step स्टेप्स=steps मेथड=method
ऑप्शन=option चैलेंज=challenge मिस्टेक=mistake हेल्प=help सपोर्ट=support रिस्पेक्ट=respect ट्रस्ट=trust रिलेशनशिप=relationship ब्रेकअप=breakup डेट=date
मैसेज=message कॉल=call नोटिफिकेशन=notification सेटिंग=setting सेटिंग्स=settings अपडेट=update वर्जन=version सॉफ्टवेयर=software हार्डवेयर=hardware
वेबसाइट=website ऑनलाइन=online ऑफलाइन=offline डिजिटल=digital डिजाइन=design डिज़ाइन=design डिजाइनर=designer""".split())}


@functools.lru_cache(maxsize=1)
def _data() -> tuple[dict[str, float], dict[str, str], dict[str, list[tuple[str, str, float]]], dict[str, tuple[str, float]]]:
    with gzip.open(DATA, "rt", encoding="utf-8") as f:
        raw = json.load(f)
    by_frame: dict[str, list[tuple[str, str, float]]] = {}
    sounds: dict[str, tuple[str, float]] = {}
    for line in raw["sounds"].split("\n"):
        word, sound, rare = line.split(" ")
        by_frame.setdefault(frame(sound), []).append((word, sound, float(rare)))
        sounds.setdefault(word, (sound, float(rare)))
    return raw["letters"], dict(p.split(" ") for p in raw["pairs"].split("\n")), by_frame, sounds


def frame(sound: str) -> str:
    """The consonants alone, close ones as one: how the dictionary is searched."""
    return re.sub(r"(.)\1+", r"\1", sound.translate(_FRAME))


def sound_of(word: str) -> str:
    """How a word in Hindi letters sounds, one sign per sound; "" when it has letters no English word is written with."""
    letters: list[str] = []
    for ch in unicodedata.normalize("NFD", word):
        if ch == _DOT and letters:
            letters[-1] += ch
        elif ch not in "\u200c\u200d":
            letters.append(ch)
    out = ""
    for n, ch in enumerate(letters):
        after = letters[n + 1] if n + 1 < len(letters) else ""
        if ch in ("ड़", "ढ़"):
            return ""
        if ch[0] in _LETTERS:
            out += "z" if ch == "ज़" else _LETTERS[ch[0]]
            if after and after[0] not in _SIGNS and after != _HALT:
                out += "a"
        elif ch in _VOWELS or ch in _SIGNS:
            out += _VOWELS.get(ch) or _SIGNS[ch]
        elif ch in "ंँ":
            out += "m" if after and after[0] in "पफबभम" else "n"
        elif ch != _HALT:
            return ""
    return re.sub(r"(.)\1+", r"\1", out)


def apart(a: str, b: str) -> float:
    """How far two sounds are apart; 0: the same."""
    before = [0.0]
    for y in b:
        before.append(before[-1] + _SKIP.get(y, 1.5))
    for x in a:
        row = [before[0] + _SKIP.get(x, 1.5)]
        for n, y in enumerate(b, 1):
            change = 0.0 if x == y else _NEAR.get(frozenset((x, y)), 0.8 if x in _VOWEL and y in _VOWEL else 2.5)
            row.append(min(before[n - 1] + change, before[n] + _SKIP.get(x, 1.5), row[-1] + _SKIP.get(y, 1.5)))
        before = row
    return before[-1]


def looks_english(word: str) -> float:
    """Above 0: more likely an English word in Hindi letters than a Hindi word."""
    weights = _data()[0]
    s = "^" + unicodedata.normalize("NFD", word).replace(_DOT, "") + "$"
    return weights[""] + sum(weights.get(g, 0.0) for g in {s[i:i + n] for n in (1, 2, 3) for i in range(len(s) - n + 1)})


@functools.lru_cache(maxsize=20000)
def english(word: str) -> str:
    """The English word that is written here in Hindi letters, or "" for a Hindi one."""
    word = unicodedata.normalize("NFC", word)
    if usual := COMMON.get(word):
        return usual
    if len(word) < 2 or word in HINDI or word.replace(_DOT, "") in HINDI:
        return ""
    if len(word) > 4 and word.endswith("ों"):  # टीचरों, कैमरों: teachers, cameras
        one = COMMON.get(word[:-2]) or COMMON.get(word[:-2] + "ा") or (english(word[:-2]) if looks_english(word[:-2]) > 1 else "")
        return "" if not one else one if one.endswith("s") else one[:-1] + "ies" if re.search("[^aeiou]y$", one) else one + "s"
    likely = looks_english(word)
    if likely <= -1:
        return ""
    _, pairs, by_frame, sounds = _data()
    said = sound_of(word)
    if not said:
        return ""
    found = [(d / max(3, len(s)) ** 0.5 + 0.04 * (rare - 4), d, w) for w, s, rare in by_frame.get(frame(said), ()) for d in (apart(said, s),)]
    paired = pairs.get(word, "")
    if paired in sounds:
        s, rare = sounds[paired]
        d = apart(said, s)
        found.append((d / max(3, len(s)) ** 0.5 + 0.04 * (rare - 4) - 0.08, min(d, 0.3), paired))
    elif paired:
        found.append((0.12, 0.3, paired))
    if not found:
        return ""
    _, d, best = min(found)
    if best == paired or (likely > 0 and d <= min(1.05, 0.35 + 0.25 * likely)) or (d <= 0.3 and sounds[best][1] < 4.7):
        return best.capitalize() if best in NAMES else best
    return ""
