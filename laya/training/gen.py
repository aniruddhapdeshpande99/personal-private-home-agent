"""Generate labelled requests (en, hi, hinglish) for laya-train: every row answers every question in
app.core.tools.questions(). About a tenth are follow-ups ("previous: ... | now: ..."). Deterministic.

Laya labels only what the new message says: a follow-up's missing target or settings are "none" and the
app's graph carries them over from the previous turn. Exam requests (cases.jsonl) never appear in training.
Run: uv run --group training python laya/training/gen.py [out_dir]
"""
import json
import pathlib
import random
import sys

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent.parent))
from app.core import tools  # noqa: E402

QS = tools.questions()
R = random.Random(13)
NEXT_BULB = {}

BULB = {
 "hall_1": {"en": ["hall bulb 1", "first hall bulb", "hall smartbulb 1"], "hi": ["हॉल का बल्ब 1", "हॉल की पहली लाइट"],
            "hinglish": ["hall bulb 1", "hall ki pehli light"]},
 "hall_2": {"en": ["hall bulb 2", "second hall bulb", "hall smartbulb 2"], "hi": ["हॉल का बल्ब 2", "हॉल की दूसरी लाइट"],
            "hinglish": ["hall bulb 2", "hall ki doosri light"]},
 "hall_3": {"en": ["hall bulb 3", "third hall bulb", "hall smartbulb 3"], "hi": ["हॉल का बल्ब 3", "हॉल की तीसरी लाइट"],
            "hinglish": ["hall bulb 3", "hall ki teesri light"]},
 "hall_4": {"en": ["hall bulb 4", "fourth hall bulb", "hall smartbulb 4"], "hi": ["हॉल का बल्ब 4", "हॉल की चौथी लाइट"],
            "hinglish": ["hall bulb 4", "hall ki chauthi light"]},
 "dining": {"en": ["dining light", "dining room light", "light over the dining table"],
            "hi": ["डाइनिंग की लाइट", "डाइनिंग वाली लाइट"], "hinglish": ["dining light", "dining wali light"]},
 "entry": {"en": ["entry light", "entryway light", "light by the front door"], "hi": ["एंट्री की लाइट", "दरवाज़े वाली लाइट"],
           "hinglish": ["entry light", "entry wali light", "darwaze wali light"]},
 "bedroom_1": {"en": ["bedroom bulb 1", "first bedroom bulb", "bedroom smartbulb 1"],
               "hi": ["बेडरूम का बल्ब 1", "बेडरूम की पहली लाइट"], "hinglish": ["bedroom bulb 1", "bedroom ki pehli light"]},
 "bedroom_2": {"en": ["bedroom bulb 2", "second bedroom bulb", "bedroom smartbulb 2"],
               "hi": ["बेडरूम का बल्ब 2", "बेडरूम की दूसरी लाइट"], "hinglish": ["bedroom bulb 2", "bedroom ki doosri light"]},
 "bedroom_3": {"en": ["bedroom bulb 3", "third bedroom bulb", "bedroom smartbulb 3"],
               "hi": ["बेडरूम का बल्ब 3", "बेडरूम की तीसरी लाइट"], "hinglish": ["bedroom bulb 3", "bedroom ki teesri light"]},
}
ROOM = {"hall": {"en": ["hall", "living room", "hall lights"], "hi": ["हॉल", "लिविंग रूम"], "hinglish": ["hall", "living room"]},
        "bedroom": {"en": ["bedroom", "bedroom lights"], "hi": ["बेडरूम"], "hinglish": ["bedroom"]}}
COLOR = {"red": {"en": ["red"], "hi": ["लाल"], "hinglish": ["red", "laal"]},
         "orange": {"en": ["orange"], "hi": ["नारंगी"], "hinglish": ["orange", "narangi"]},
         "yellow": {"en": ["yellow"], "hi": ["पीला"], "hinglish": ["yellow", "peela"]},
         "green": {"en": ["green"], "hi": ["हरा"], "hinglish": ["green", "hara"]},
         "blue": {"en": ["blue"], "hi": ["नीला"], "hinglish": ["blue", "neela"]},
         "purple": {"en": ["purple"], "hi": ["बैंगनी"], "hinglish": ["purple", "baingani"]},
         "pink": {"en": ["pink"], "hi": ["गुलाबी"], "hinglish": ["pink", "gulabi"]}}
WHITE = {"warm": {"en": ["warm white", "warm light"], "hi": ["गर्म सफेद"], "hinglish": ["warm white", "garam white"]},
         "neutral": {"en": ["neutral white", "plain white"], "hi": ["सामान्य सफेद"], "hinglish": ["normal white", "neutral white"]},
         "cool": {"en": ["cool white", "bright white"], "hi": ["ठंडी सफेद"], "hinglish": ["cool white", "thandi white"]}}
UNKNOWN = {"en": ["kitchen light", "garage light", "porch light", "balcony light", "bathroom light"],
           "hi": ["रसोई की लाइट", "बाथरूम की लाइट", "बालकनी की लाइट"],
           "hinglish": ["kitchen ki light", "garage ki light", "bathroom ki light", "balcony ki light"]}  # no such bulb: ask
LEVELS = ["10", "20", "25", "40", "50", "60", "75", "80"]
TEMPS = ["67", "68", "69", "71", "72", "73", "75", "77"]
LOW, HIGH = ["66", "68", "70"], ["74", "76", "78", "80"]
PRESETS = ["Movie night", "Reading", "Chill", "Dinner", "Focus", "Late night", "Party", "Sunday"]

# set_light: {x} is a bulb or a room; a template without {x} means every light ("all").
# Labels after the template are the answers it fixes; slots {c} and {w} fix color / white.
LIGHT = {
 "en": [("turn on the {x}", {"power": "on"}), ("switch the {x} off", {"power": "off"}), ("{x} off please", {"power": "off"}),
        ("turn the {x} on", {"power": "on"}), ("kill the {x}", {"power": "off"}), ("put the {x} on", {"power": "on"}),
        ("dim the {x} to {l}%", {}), ("set the {x} to {l} percent", {}), ("{x} at {l}% brightness", {}),
        ("make the {x} brighter", {"change": "more"}), ("dim the {x} a bit", {"change": "less"}),
        ("{x} a little dimmer", {"change": "less"}), ("brighten the {x}", {"change": "more"}),
        ("make the {x} {c}", {}), ("change the {x} to {c}", {}), ("set the {x} color to {c}", {}),
        ("set the {x} to {w}", {}), ("make the {x} {w}", {}), ("turn on the {x} in {c}", {"power": "on"}),
        ("turn the {x} on at {l}%", {"power": "on"}),
        ("turn every light on", {"power": "on"}), ("all lights off", {"power": "off"}), ("make everything {c}", {}),
        ("dim all the lights", {"change": "less"}), ("every light to {w}", {}), ("all lights to {l}%", {}),
        ("turn it off", {"target": "none", "power": "off"}), ("turn it on", {"target": "none", "power": "on"}),
        ("make it {c}", {"target": "none"}), ("set it to {w}", {"target": "none"}),
        ("dim it a bit", {"target": "none", "change": "less"})],
 "hi": [("{x} जलाओ", {"power": "on"}), ("{x} बंद कर दो", {"power": "off"}), ("{x} चालू करो", {"power": "on"}),
        ("{x} बुझा दो", {"power": "off"}), ("{x} {l} प्रतिशत पर करो", {}), ("{x} थोड़ी धीमी करो", {"change": "less"}),
        ("{x} थोड़ी तेज़ करो", {"change": "more"}), ("{x} {c} रंग की करो", {}), ("{x} का रंग {c} कर दो", {}),
        ("{x} {w} कर दो", {}), ("सारी लाइटें चालू करो", {"power": "on"}), ("सारी लाइटें बंद करो", {"power": "off"}),
        ("सारी लाइटें {c} कर दो", {}), ("सारी लाइटें धीमी करो", {"change": "less"}),
        ("इसे बंद करो", {"target": "none", "power": "off"}), ("इसे {c} कर दो", {"target": "none"})],
 "hinglish": [("{x} on karo", {"power": "on"}), ("{x} off kar do", {"power": "off"}), ("{x} jala do", {"power": "on"}),
              ("{x} band karo", {"power": "off"}), ("{x} {l} percent pe karo", {}), ("{x} thoda dim karo", {"change": "less"}),
              ("{x} thoda bright karo", {"change": "more"}), ("{x} {c} kar do", {}), ("{x} ka color {c} karo", {}),
              ("{x} {w} kar do", {}), ("{x} {l}% pe set karo", {}), ("saari lights on kar do", {"power": "on"}),
              ("saari lights band karo", {"power": "off"}), ("saari lights {c} kar do", {}),
              ("sab lights dim karo", {"change": "less"}), ("saari lights {w} karo", {}),
              ("ise band karo", {"target": "none", "power": "off"}), ("isko {c} kar do", {"target": "none"}),
              ("ise thoda dim karo", {"target": "none", "change": "less"})],
}
THERMO = {
 "en": [("set the thermostat to {t}", {}), ("set the AC to {t}", {}), ("make it warmer", {"change": "more"}),
        ("make it cooler", {"change": "less"}), ("a bit colder please", {"change": "less"}),
        ("turn the heat up", {"change": "more"}), ("put the thermostat on auto", {"mode": "auto"}),
        ("set it to auto {t1} to {t2}", {"mode": "auto"}), ("auto between {t1} and {t2}", {"mode": "auto"}),
        ("keep it between {t1} and {t2}", {}), ("switch to heating", {"mode": "heat"}),
        ("switch the thermostat to cooling", {"mode": "cool"}), ("put the AC on cool", {"mode": "cool"}),
        ("turn the AC on", {"mode": "cool"}), ("turn the heating on", {"mode": "heat"}),
        ("turn the AC off", {"mode": "off"}), ("turn the thermostat off", {"mode": "off"}),
        ("fan on", {"fan": "on"}), ("set the fan to auto", {"fan": "auto"}), ("keep the fan running", {"fan": "on"}),
        ("heat to {t}", {}), ("cool to {t}", {}), ("set the aircon to {t}", {}), ("make the AC colder", {"change": "less"})],
 "hi": [("तापमान {t} पर करो", {}), ("थोड़ा गरम करो", {"change": "more"}), ("थोड़ा ठंडा करो", {"change": "less"}),
        ("एसी बंद कर दो", {"mode": "off"}), ("एसी चालू करो", {"mode": "cool"}), ("थर्मोस्टेट ऑटो पर करो", {"mode": "auto"}),
        ("{t1} से {t2} के बीच ऑटो रखो", {"mode": "auto"}), ("पंखा चालू रखो", {"fan": "on"}),
        ("पंखा ऑटो पर करो", {"fan": "auto"}), ("हीटिंग चालू करो", {"mode": "heat"}), ("एसी {t} पर करो", {})],
 "hinglish": [("temperature {t} pe set karo", {}), ("thoda garam karo", {"change": "more"}),
              ("thoda thanda karo", {"change": "less"}), ("AC band kar do", {"mode": "off"}), ("AC on karo", {"mode": "cool"}),
              ("thermostat auto pe karo", {"mode": "auto"}), ("{t1} se {t2} auto pe rakho", {"mode": "auto"}),
              ("fan on rakho", {"fan": "on"}), ("fan auto pe karo", {"fan": "auto"}), ("heating chalu karo", {"mode": "heat"}),
              ("AC {t} pe kar do", {}), ("thermostat {t} kar do", {})],
}
SAVE = {"en": ["save this as {p}", "save the current lights as a preset called {p}", "store these settings as {p}",
               "remember this lighting as {p}", "make a preset named {p}"],
        "hi": ["इसे {p} नाम से सेव करो", "ये लाइटें {p} नाम से सेव कर दो"],
        "hinglish": ["isko {p} naam se save karo", "ye lights {p} ke naam se save kar do", "save karo as {p}"]}
GET_LIGHTS = {"en": [("is the {x} on", {}), ("which lights are on", {}), ("did I leave the {x} on", {}),
                     ("what's the status of the lights", {}), ("are all the lights off", {}), ("show me the lights", {})],
              "hi": [("क्या {x} जल रही है", {}), ("कौन सी लाइट चालू है", {}), ("क्या सारी लाइटें बंद हैं", {})],
              "hinglish": [("{x} on hai kya", {}), ("kaunsi lights on hain", {}), ("saari lights band hain kya", {}),
                           ("lights ka status batao", {})]}
JELLY = {"en": [("start jellyfin", {"power": "on"}), ("stop the media server", {"power": "off"}),
                ("turn jellyfin off", {"power": "off"}), ("bring up jellyfin", {"power": "on"}),
                ("launch the movie server", {"power": "on"})],
         "hi": [("जेलीफिन चालू करो", {"power": "on"}), ("मीडिया सर्वर बंद करो", {"power": "off"}),
                ("जेलीफिन बंद कर दो", {"power": "off"})],
         "hinglish": [("jellyfin start karo", {"power": "on"}), ("jellyfin band kar do", {"power": "off"}),
                      ("movie server chalu karo", {"power": "on"})]}
CAMERA = {"en": [(t, {"camera": "snapshot"}) for t in (
                "show me the camera", "snap a photo of the room", "what does the webcam see", "take a snapshot",
                "show me the door", "show me the couch", "let me see the living room", "send me a picture of home",
                "photo of the room please")] + [(t, {"camera": "live"}) for t in (
                "start the live camera", "turn on the camera feed", "live video please", "stream the camera",
                "let me watch the room live", "open the live feed", "show me the live camera")],
          "hi": [(t, {"camera": "snapshot"}) for t in ("कैमरा दिखाओ", "कमरे की फोटो लो", "दरवाज़ा दिखाओ", "घर की तस्वीर भेजो")]
                + [(t, {"camera": "live"}) for t in ("लाइव कैमरा दिखाओ", "लाइव वीडियो चालू करो", "कैमरा लाइव दिखाओ")],
          "hinglish": [(t, {"camera": "snapshot"}) for t in ("camera dikhao", "room ki photo khicho",
                                                             "webcam se snapshot lo", "darwaza dikhao", "ghar ki photo bhejo")]
                      + [(t, {"camera": "live"}) for t in ("live camera dikhao", "live video chalu karo", "camera live karo",
                                                          "live feed on karo")]}  # one camera, one view
PLAIN = {
 "get_lock": {"en": ["did I lock the door", "is the door locked or not", "check if the front door is locked",
                     "front door status", "is the apartment locked", "tell me if the lock is engaged", "door locked?"],
              "hi": ["क्या मुख्य दरवाज़ा बंद है", "दरवाज़े का लॉक चेक करो", "क्या मैंने दरवाज़ा लॉक किया था"],
              "hinglish": ["door lock hai ya nahi", "kya maine darwaza lock kiya tha", "darwaze ka lock check karo",
                           "lock ka status batao"]},
 "lock_control": {"en": ["lock the front door", "unlock the door for the cleaner", "open the front door lock",
                         "lock up the apartment", "unlock it please", "secure the door now"],
                  "hi": ["दरवाज़ा लॉक करो", "दरवाज़ा खोल दो", "मुख्य दरवाज़े का ताला खोलो"],
                  "hinglish": ["darwaza lock kar do", "door unlock karo", "darwaze ka lock khol do"]},
 "get_thermostat": {"en": ["how warm is it inside", "what's the thermostat set to", "current indoor temperature",
                           "is the heating on", "what's the humidity at home", "what's the ac status", "is the AC running",
                           "what is the aircon set to", "is the air conditioning on"],
                    "hi": ["अंदर का तापमान बताओ", "थर्मोस्टेट क्या पर सेट है", "घर में कितनी ठंड है", "एसी चालू है क्या"],
                    "hinglish": ["ghar ka temperature kitna hai", "thermostat kis pe set hai", "andar kitni thand hai",
                                 "AC on hai kya", "AC kitne pe set hai"]},
 "remote_control": {"en": ["start remote control", "turn off remote control", "is remote control running",
                           "restart the claude session", "bring the home session back"],
                    "hi": ["रिमोट कंट्रोल चालू करो", "रिमोट कंट्रोल बंद करो"],
                    "hinglish": ["remote control on karo", "remote control band kar do", "claude session restart karo"]},
 "pc_power": {"en": ["restart the computer", "shut the PC down", "put the computer to sleep", "power off the desktop",
                     "reboot it", "turn off the machine", "log out of the PC"],
              "hi": ["कंप्यूटर बंद करो", "पीसी को रीबूट करो", "कंप्यूटर स्लीप पर डालो"],
              "hinglish": ["computer band kar do", "PC reboot karo", "PC ko sleep pe daalo"]},
 "other": {"en": ["what's the weather in Paris", "tell me a joke", "summarize my notes", "why is the PC slow",
                  "turn off the wifi", "disable tailscale", "delete my downloads folder", "install a new package",
                  "what time is it in Tokyo", "send an email to mom", "how do I fix jellyfin buffering",
                  "translate this to Arabic", "write a shopping list", "run a system update",
                  "open port 22 to the internet", "what's on my calendar", "recommend a movie",
                  "explain how the lights system works", "figure out why the bulbs stopped responding",
                  "check why remote control keeps disconnecting", "find out what is using all the memory",
                  "set up a backup of my documents"],
           "hi": ["मौसम कैसा है", "एक चुटकुला सुनाओ", "वाईफाई बंद करो", "मेरी फाइलें डिलीट करो", "मुंबई में कितने बजे हैं",
                  "एक कविता लिखो", "कंप्यूटर धीमा क्यों है"],
           "hinglish": ["weather kaisa hai", "ek joke sunao", "wifi band kar do", "meri files delete karo",
                        "tokyo mein time kya hai", "ek kavita likho", "system update chalao",
                        "jellyfin buffer kyun ho raha hai", "PC slow kyun hai", "lights kaam kyun nahi kar rahi"]},
}
# "other" requests that need diagnosis, several steps, or touch the system -> Sonnet; the rest -> Haiku.
HARD = {"why is the PC slow", "turn off the wifi", "disable tailscale", "delete my downloads folder",
        "install a new package", "how do I fix jellyfin buffering", "run a system update",
        "open port 22 to the internet", "explain how the lights system works",
        "figure out why the bulbs stopped responding", "check why remote control keeps disconnecting",
        "find out what is using all the memory", "set up a backup of my documents",
        "वाईफाई बंद करो", "मेरी फाइलें डिलीट करो", "कंप्यूटर धीमा क्यों है",
        "wifi band kar do", "meri files delete karo", "system update chalao", "jellyfin buffer kyun ho raha hai",
        "PC slow kyun hai", "lights kaam kyun nahi kar rahi"}

# Previous turns as the app shows them to Laya, and follow-ups that carry on from each tool.
PREVIOUS = [("turn on the hall", "set_light", {"target": "hall", "power": True}),
            ("dim the bedroom to 30%", "set_light", {"target": "bedroom", "brightness": 30}),
            ("make hall bulb 3 blue", "set_light", {"target": "Hall Smartbulb #3", "color": "blue"}),
            ("hall bulb 2 off", "set_light", {"target": "Hall Smartbulb #2", "power": False}),
            ("set the thermostat to auto 70 to 76", "set_thermostat", {"mode": "auto", "heat": 70, "cool": 76}),
            ("make it warmer", "set_thermostat", {"heat": 72}),
            ("start jellyfin", "jellyfin", {"power": "on"}),
            ("is the door locked", "get_lock", {}),
            ("show me the room", "camera", {"view": "snapshot"})]


def previous(req, tool, args):
    """The previous turn exactly as the app's graph.context() writes it."""
    return f"previous: {req} -> {tool}({', '.join(f'{k}={v}' for k, v in args.items())}) | now: "


CARRY = {
 "set_light": {"en": [("bedroom too", {"target": "bedroom"}), ("the hall as well", {"target": "hall"}),
                      ("and the entry light", {"target": "entry"}), ("make it {c}", {}), ("a bit brighter", {"change": "more"}),
                      ("dimmer", {"change": "less"}), ("turn it off", {"power": "off"}), ("now {w}", {}),
                      ("also the dining light", {"target": "dining"}), ("everything else too", {"target": "all"})],
               "hi": [("बेडरूम में भी", {"target": "bedroom"}), ("इसे {c} कर दो", {}), ("थोड़ा और तेज़", {"change": "more"}),
                      ("अब बंद कर दो", {"power": "off"}), ("हॉल में भी", {"target": "hall"})],
               "hinglish": [("bedroom bhi", {"target": "bedroom"}), ("ise {c} kar do", {}), ("thoda aur bright", {"change": "more"}),
                            ("ab band kar do", {"power": "off"}), ("hall mein bhi", {"target": "hall"}),
                            ("dining light bhi", {"target": "dining"}), ("thoda kam karo", {"change": "less"})]},
 "set_thermostat": {"en": [("a bit more", {"change": "more"}), ("a little cooler", {"change": "less"}),
                           ("and the fan on", {"fan": "on"}), ("make it {t} instead", {}), ("switch to cool", {"mode": "cool"})],
                    "hi": [("थोड़ा और गरम", {"change": "more"}), ("पंखा भी चालू करो", {"fan": "on"})],
                    "hinglish": [("thoda aur garam", {"change": "more"}), ("fan bhi on karo", {"fan": "on"}),
                                 ("{t} kar do", {})]},
 "camera": {"en": [("now live", {"camera": "live"}), ("go live", {"camera": "live"})],
            "hi": [("अब लाइव दिखाओ", {"camera": "live"})], "hinglish": [("ab live dikhao", {"camera": "live"})]},
 "jellyfin": {"en": [("stop it now", {"power": "off"}), ("actually turn it off", {"power": "off"})],
              "hi": [("अब बंद कर दो", {"power": "off"})], "hinglish": [("ab band kar do", {"power": "off"})]},
}
SHARE = {"en": 370, "hi": 190, "hinglish": 230}
WEIGHT = {"set_light": 6.0, "set_thermostat": 2.5, "other": 2.0, "get_lights": 1.2, "get_lock": 1.2,
          "save_preset": 1.2, "get_thermostat": 1.2, "jellyfin": 0.8, "camera": 1.3, "remote_control": 0.7,
          "pc_power": 0.8, "lock_control": 0.9}
FOLLOW = 90
DECOR = {"en": (["", "please ", "hey laya, ", "can you ", "could you "], ["", " please", " now", "?", " thanks"]),
         "hi": (["", "कृपया ", "ज़रा ", "अभी "], ["", " प्लीज़", " अभी", "?"]),
         "hinglish": (["", "please ", "zara ", "jaldi ", "yaar "], ["", " please", " abhi", "?", " na"])}


def blank():
    return {q: ("simple" if q == "effort" else "none") for q in QS}


def templates(tool, lang):
    """(template, fixed labels) pairs for one tool."""
    if tool == "set_light":
        return LIGHT[lang]
    if tool == "set_thermostat":
        return THERMO[lang]
    if tool == "save_preset":
        return [(t, {}) for t in SAVE[lang]]
    if tool == "get_lights":
        return GET_LIGHTS[lang]
    if tool == "jellyfin":
        return JELLY[lang]
    if tool == "camera":
        return CAMERA[lang]
    return [(t, {"effort": "hard" if t in HARD else "simple"}) for t in PLAIN[tool][lang]]


def fill(template, fixed, tool, lang):
    """One request and its answers."""
    e = {**blank(), "tool": tool, **fixed}
    v = {}
    if "{x}" in template:
        settable = any(x in template for x in ("{c}", "{w}", "{l}")) or "change" in fixed
        names = [b for b in sorted(BULB) if not (settable and b in tools.SWITCHES)]  # switches: on/off only
        roll = R.random()
        if tool == "set_light" and roll < 0.1:
            key, where = "none", None
            v["x"] = R.choice(UNKNOWN[lang])
        elif roll < 0.7:
            i = NEXT_BULB[(lang, settable)] = (NEXT_BULB.get((lang, settable), -1) + 1) % len(names)  # round robin
            key, where = names[i], BULB
        else:
            where = ROOM
            key = R.choice(sorted(where))
        if where:
            v["x"] = R.choice(where[key][lang])
        if "target" not in fixed:
            e["target"] = key
    elif tool == "set_light" and "target" not in fixed:
        e["target"] = "all"
    if "{c}" in template:
        e["color"] = R.choice(sorted(COLOR))
        v["c"] = R.choice(COLOR[e["color"]][lang])
    if "{w}" in template:
        e["white"] = R.choice(sorted(WHITE))
        v["w"] = R.choice(WHITE[e["white"]][lang])
    v.update(l=R.choice(LEVELS), t=R.choice(TEMPS), t1=R.choice(LOW), t2=R.choice(HIGH), p=R.choice(PRESETS))
    return template.format(**v), e


def build_rows():
    """The labelled training rows; same output every call (seeded), exam requests excluded."""
    global R, NEXT_BULB
    R, NEXT_BULB = random.Random(13), {}
    exam = [json.loads(l)["text"].split("| now: ")[-1].lower().rstrip("?")
            for l in (HERE / "cases.jsonl").read_text().splitlines() if l.strip()]
    clean = lambda text: not any(x in text.lower() for x in exam)
    rows, seen = [], set()

    def add(text, e, lang):
        if text in seen or not clean(text.split("| now: ")[-1]):
            return False
        seen.add(text)
        rows.append({"text": text, "lang": lang, "expected": e})
        return True

    tools_ = list(QS["tool"]["criteria"])
    total_w = sum(WEIGHT[t] for t in tools_)
    for lang, n in SHARE.items():
        for tool in tools_:
            want, got, tries = max(6, round(n * WEIGHT[tool] / total_w)), 0, 0
            while got < want and tries < 300 * want:
                tries += 1
                template, fixed = R.choice(templates(tool, lang))
                text, e = fill(template, fixed, tool, lang)
                pre, suf = R.choice(DECOR[lang][0]), R.choice(DECOR[lang][1])
                got += add((pre + text + suf).strip(), e, lang)
    langs = list(SHARE)
    made, tries = 0, 0
    while made < FOLLOW and tries < 100 * FOLLOW:
        tries += 1
        req, ptool, args = R.choice(PREVIOUS)
        lang = R.choice(langs)
        if R.random() < 0.6 and ptool in CARRY:  # carries on from the previous turn
            template, fixed = R.choice(CARRY[ptool][lang])
            text, e = fill(template, fixed, ptool, lang)
            if ptool == "set_light" and "target" not in fixed:
                e["target"] = "none"  # not said: the app keeps the previous target
        else:  # a new subject: answered as if alone
            tool = R.choice([t for t in tools_ if t != ptool])
            template, fixed = R.choice(templates(tool, lang))
            text, e = fill(template, fixed, tool, lang)
        made += add(previous(req, ptool, args) + text, e, lang)
    R.shuffle(rows)
    return rows


def main(out_dir):
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = build_rows()
    exam = [json.loads(l) for l in (HERE / "cases.jsonl").read_text().splitlines() if l.strip()]
    for name, items in (("train.jsonl", rows), ("exam.jsonl", exam)):
        with open(out / name, "w") as f:
            for r in items:
                f.write(json.dumps({"state": r["text"], "questions": QS, "expected": r["expected"]}, ensure_ascii=False) + "\n")
    print(len(rows), "training rows,", len(exam), "exam rows ->", out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(HERE / "data"))
