"""Dialogue logic for the Kalmo "charger won't start" call. No network calls.

Code owns the call: the steps, the mocked charger lookup and every spoken line (lines.py).
Each caller turn is read twice: by simple rules, and by the LLM (llm.py), whose reading wins.
The rules still always catch safety words and the charger ID, and they run the call alone
if the LLM is slow or down.
"""

import re
from dataclasses import dataclass, field

from lines import LINES

MAX_RETRIES = 2            # unclear or rejected turns before handing off
LANG_MIN_CONFIDENCE = 0.25 # STT language_confidence needed to switch language
LANG_MIN_WORDS = 3         # "ok" or "ja" never switch the language

# Mocked status lookup: a fixable fault, a hardware fault, anything else unknown.
CHARGERS = {
    "DE-BER-0412": "session_stuck",
    "DE-MUC-0107": "hardware_fault",
    "DE-MUC-0108": "session_stuck",  # the working one next to it, in case it won't start either
}
NEARBY = {"DE-MUC-0107": "DE-MUC-0108"}  # offered when a charger has a hardware fault

# --- Rules: read one caller turn -------------------------------------------

NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "null": "0", "eins": "1", "zwei": "2", "zwo": "2", "drei": "3", "vier": "4",
    "fünf": "5", "fuenf": "5", "sechs": "6", "sieben": "7", "acht": "8", "neun": "9",
    "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14", "fifteen": "15",
    "sixteen": "16", "seventeen": "17", "eighteen": "18", "nineteen": "19",
    "zehn": "10", "elf": "11", "zwölf": "12", "zwoelf": "12",
    "oh": "o",  # a letter O, or a zero in the digits ("oh four one two")
}
# German letter names, as a caller reads them off the sticker: "de e be e er".
# "de" is left alone: "DE" said as one word is the common case.
LETTER_WORDS = {
    "be": "b", "ce": "c", "ef": "f", "ge": "g", "ha": "h", "jot": "j", "ka": "k", "el": "l",
    "em": "m", "emm": "m", "en": "n", "pe": "p", "ku": "q", "er": "r", "es": "s", "te": "t", "vau": "v",
    "we": "w", "ix": "x", "zett": "z",
}

SAFETY = re.compile(r"smok|spark|fire|burn|melt|shock|exposed wire|damaged cable|cable is damaged|broken cable|cable is broken"
                    r"|rauch|funke|feuer|brenn|brannt|schmor|geschmolz|stromschlag|kabel (ist )?(beschädigt|kaputt)|(beschädigt|kaputt)\w* kabel")
HUMAN = re.compile(r"human|real person|(talk|speak) (to|with) (a person|someone|somebody|an agent)|operator|representative|colleague"
                   r"|mensch|mitarbeiter|person sprechen|kollege|kollegin")
OTHER_ISSUE = re.compile(r"bill|invoice|refund|price|payment|charged me|card"
                     r"|rechnung|abgerechnet|erstatt|preis|zahlung|bezahl|karte")
WONT_START = re.compile(r"won'?t (start|charge|work)|(doesn'?t|does not|didn'?t|isn'?t|is not|not) (start|charg|work)|broken|stuck"
                        r"|startet nicht|lädt nicht|laedt nicht|funktioniert nicht|geht nicht|kaputt")
NEGATIVE = re.compile(r"\b(no|nope|not|wrong|isn'?t|doesn'?t|won'?t|nein|nee|nicht|falsch)\b(?! problem)")
POSITIVE = re.compile(r"\b(yes|yeah|yep|yup|correct|right|exactly|sure|ok|okay|works|working|charging"
                      r"|ja|jawohl|genau|richtig|stimmt|korrekt|lädt|funktioniert|klappt)\b")
SMALLTALK = re.compile(r"\b(hello|hi|hey|good (morning|afternoon|evening)|how are you|how's it going"
                       r"|hallo|guten (morgen|tag|abend)|moin|servus|wie geht)\b")
REPEAT = re.compile(r"say (that|it) again|\brepeat|\bpardon\b|come again|wie bitte|nochmal|noch einmal|wiederholen")
WAIT = re.compile(r"\b(hold on|hang on|one (moment|sec)|just a (moment|sec|minute)|wait( a)?( moment| sec| minute)?$|still (starting|loading)"
                  r"|(einen )?moment( bitte)?$|warten sie|einen augenblick)\b")
SLOW = re.compile(r"slow|langsam")
BYE = re.compile(r"\b(bye|goodbye|that'?s (all|it|everything)|tschüss?|auf wiedersehen|ciao|das war'?s)\b"
                 r"|^(ok(ay)?,? )?(thanks|thank you|danke)( (so much|schön|sehr))?[\s!.,]*$")
WRONG_ID = re.compile(r"wrong (id|number|charger)|falsche (nummer|säule|ladesäule)")
ASK_ENGLISH = re.compile(r"(speak|in|use) english|auf englisch|englisch (sprechen|bitte)|(sprechen sie|sprichst du) englisch")
ASK_GERMAN = re.compile(r"(speak|in|use) german|auf deutsch|deutsch (sprechen|bitte)|(sprechen sie|sprichst du) deutsch")
ABOUT_AGENT = re.compile(r"are you (a |an )?(robot|bot|human|real|person|ai|machine|computer)"
                         r"|(bist du|sind sie) (ein |eine )?(roboter|mensch|ki|bot|computer|maschine)")
# Said over the agent without meaning to take the turn: "yeah", "mhm", "ja genau".
BACKCHANNEL = re.compile(r"((yeah|yes|yep|yup|mhm+|mm+|hmm+|uh[- ]huh|ok(ay)?|right|sure|i see|got it|cool"
                         r"|ja|jo|genau|aha|alles klar|klar|stimmt|gut)[\s,.!]*)+")


STOP_WORDS = {"stop", "wait", "no", "sorry", "hold", "nein", "halt", "stopp", "moment", "warten", "entschuldigung"}


def is_backchannel(text):
    return bool(BACKCHANNEL.fullmatch(text.lower().strip()))


def wants_the_floor(partial):
    """Should this partial transcript cut the agent off? Early partials are rough, so one
    word only counts if it is a clear "stop" word; "yeah" and "mhm" never count."""
    words = re.findall(r"[\w']+", partial.lower())
    if not words or is_backchannel(partial):
        return False
    return len(words) >= 2 or words[0] in STOP_WORDS


def is_echo(heard, line):
    """Is this just the agent's own line, picked up by the mic from the speakers? With an
    open mic that would make the agent interrupt itself. Mostly its words means echo."""
    words = re.findall(r"[\w']+", heard.lower())
    said = set(re.findall(r"[\w']+", line.lower()))
    return bool(words) and sum(w in said for w in words) >= 0.7 * len(words)


@dataclass
class Understanding:
    """What one caller turn means. Rules fill it; an LLM can fill it too."""
    intent: str = "unclear"  # see INTENTS
    charger_id: str | None = None
    answer: str | None = None    # yes, no
    language_request: str | None = None  # en, de
    note: str | None = None      # LLM only: why the caller needs a person, for the ticket
    language: str | None = None  # LLM only: the language the caller spoke in, en or de


INTENTS = ["wont_start", "other_issue", "smalltalk", "off_topic", "safety", "human", "about_agent",
           "wrong_id", "repeat", "wait", "needs_human", "unclear"]


def _spoken_characters(text):
    """The words of a turn, and the characters they spell: 'D E B E R null vier' -> 'deber04'."""
    words = re.findall(r"[a-zäöüß]+|\d+", text.lower())
    return words, "".join(NUMBER_WORDS.get(w) or LETTER_WORDS.get(w, w) for w in words)


def parse_charger_id(text):
    """Return the charger ID or None. Handles "DE-BER-0412", "DEBER0412" and spelled-out IDs."""
    _, joined = _spoken_characters(text)
    found = re.search(r"dee?([a-z]{3})([\do]{4})(?![\do])", joined)  # German chargers only; "de e" for D, E
    if not found:
        return None
    letters, digits = found.groups()
    return f"DE-{letters}-{digits.replace('o', '0')}".upper()


def has_partial_id(text):
    """Some digits or spelled letters, but not a whole ID: "BER something, 0412"."""
    words, joined = _spoken_characters(text)
    return bool(re.search(r"\d{3,}", joined)) or sum(len(w) == 1 for w in words) >= 3


def rules(text):
    t = text.lower()
    u = Understanding()
    u.charger_id = parse_charger_id(text)
    if NEGATIVE.search(t):
        u.answer = "no"
    elif POSITIVE.search(t):
        u.answer = "yes"
    if ASK_GERMAN.search(t):
        u.language_request = "de"
    elif ASK_ENGLISH.search(t):
        u.language_request = "en"
    for intent, pattern in (("safety", SAFETY), ("about_agent", ABOUT_AGENT), ("human", HUMAN), ("wrong_id", WRONG_ID), ("wont_start", WONT_START),
                           ("other_issue", OTHER_ISSUE), ("repeat", REPEAT), ("wait", WAIT), ("smalltalk", SMALLTALK)):
        if pattern.search(t):
            u.intent = intent
            break
    return u


def merge(rule, llm):
    """LLM reading wins, except the rules always catch safety and the charger ID."""
    if llm is None:
        return rule
    merged = Understanding(**vars(llm))
    if rule.intent == "safety":
        merged.intent = "safety"
    merged.charger_id = rule.charger_id or llm.charger_id
    return merged


def spell(charger_id):
    """How the agent reads an ID: in short groups, like a phone number. "DE-BER-0412" -> "DE-BER-04-12".
    The TTS reads dashed groups character by character, with a short pause between groups."""
    return f"{charger_id[:-2]}-{charger_id[-2:]}" if charger_id else ""


# --- The call ---------------------------------------------------------------

@dataclass
class Agent:
    lang: str = "en"
    step: str = "ask_problem"  # ask_problem, ask_id, confirm_id, ask_fixed, offer_nearby, anything_else, done, handoff
    charger_id: str | None = None
    status: str | None = None
    issue: str | None = None   # the caller's own words about the problem
    steps_tried: list = field(default_factory=list)
    handoff: dict | None = None
    retries: int = 0           # unclear or rejected turns since the call last moved forward
    interrupted: bool = False
    last: list = field(default_factory=list)  # parts of the last reply, for repeats
    heard: str = ""            # the caller's last turn
    not_found: list = field(default_factory=list)  # IDs we looked up and couldn't find
    read_back: bool = False    # the ID is read back once per call; later IDs are checked straight away

    def start(self):
        return self._say(("greeting", {}))

    def mark_interrupted(self):
        """The caller talked over the last reply, so they may not have heard all of it."""
        self.interrupted = True

    def handle(self, text, language_code=None, language_confidence=None, llm=None):
        """Take one final caller turn and return the agent's reply text."""
        if self.step in ("done", "handoff"):
            return ""
        self.heard = text
        u = merge(rules(text), llm)
        if self.step == "ask_problem":
            self.issue = text
        self._update_language(text, u, language_code, language_confidence, llm_ok=llm is not None)
        interrupted, self.interrupted = self.interrupted, False

        if u.intent == "safety":
            return self._handoff("safety", ("safety", {}), urgent=True)
        if u.intent == "human":
            reason = "hardware fault, caller wants a colleague" if self.step == "offer_nearby" else "caller asked for a person"
            return self._handoff(reason, ("sure", {}), ("handoff", {}))
        if u.intent == "needs_human":
            return self._handoff(u.note or "caller needs help the agent can't give", ("needs_human", {}), ("handoff", {}))
        if self.step in ("ask_problem", "ask_id", "anything_else") and u.intent == "other_issue":
            return self._handoff("other issue", ("other_issue", {}), ("handoff", {}))
        if u.intent == "about_agent":  # "are you a robot?": answer, then the same question again
            return self._say(("about_agent", {}), self._question())
        if u.language_request and u.intent == "unclear" and not (u.charger_id or u.answer):
            return self._say(("of_course", {}), self._question())  # "Do you speak German?" "Ja, natürlich!"
        if u.intent == "repeat":
            return self._say(*self.last)
        if u.intent == "wait":  # not a retry; keep the last question for a later repeat
            last, reply = self.last, self._say(("wait", {}))
            self.last = last
            return reply
        if self.step in ("confirm_id", "ask_fixed") and (u.intent == "wrong_id" or
                                                         (u.charger_id and u.charger_id != self.charger_id)):
            return self._change_id(u.charger_id)

        step = getattr(self, f"_on_{self.step}")
        reply = step(u, interrupted)
        if reply is None:  # turn not understood
            return self._retry(interrupted)
        return reply

    # One handler per step. Return None when the turn didn't answer the question.

    def _on_ask_problem(self, u, interrupted):
        if u.charger_id:
            return self._got_id(u)
        if u.intent == "wont_start":
            if self.steps_tried:  # a second charger: they know where the ID is by now
                return self._next("ask_id", ("ask_id_short", {}))
            return self._next("ask_id", ("sorry_wont_start", {}), ("ask_id", {}))
        if u.intent == "smalltalk":  # a friendly reply, not counted as a retry
            line = "how_are_you" if re.search(r"how are|how's it|wie geht", self.heard.lower()) else "hello_back"
            return self._say((line, {}), ("ask_problem", {}))
        if u.intent == "off_topic":
            return self._failed(("off_topic", {}), ("ask_problem", {}))
        return None

    def _on_ask_id(self, u, interrupted):
        if u.charger_id:
            return self._got_id(u)
        if self.not_found and u.answer == "yes":  # "Yes, I'm sure it's right"
            return self._handoff("charger ID not found", ("unknown_again", {}))
        if has_partial_id(self.heard):
            return self._failed(("partial_id", {}))
        return None

    def _on_confirm_id(self, u, interrupted):
        if u.answer == "no":
            return self._failed(("ask_id_again", {}), step="ask_id")
        if u.answer == "yes" or u.charger_id == self.charger_id:  # reading the same ID again is a yes
            if interrupted:  # they may have said yes before hearing the whole ID
                return self._say(*self.last)
            return self._check_status()
        return None

    def _on_ask_fixed(self, u, interrupted):
        if u.answer == "yes":
            self.steps_tried.append(f"{self.charger_id} charging again")
            if SLOW.search(self.heard.lower()):
                self.steps_tried.append("caller says it is charging slowly")
                return self._next("anything_else", ("charging_slowly", {}), ("anything_else", {}))
            return self._next("anything_else", ("charging", {}), ("anything_else", {}))
        if u.answer == "no":
            return self._handoff("still not charging after fix", ("still_broken", {}), ("handoff", {}))
        return None

    def _on_offer_nearby(self, u, interrupted):
        nearby = NEARBY[self.charger_id]
        if u.answer == "yes" or u.charger_id == nearby:  # "yes" or "I'll use 0108"
            self.steps_tried += [f"reported hardware fault on {self.charger_id}", f"caller moved to {nearby}"]
            return self._next("anything_else", ("use_nearby", self._params()), ("anything_else", {}))
        if u.charger_id:
            return self._change_id(u.charger_id)
        if u.answer == "no":
            return self._handoff("hardware fault, caller wants a colleague", ("sure", {}), ("handoff", {}))
        return None

    def _on_anything_else(self, u, interrupted):
        """The call can go on: a new charger, a new problem, or goodbye."""
        if u.charger_id or u.intent in ("wont_start", "smalltalk", "off_topic"):
            self.step, self.status = "ask_problem", None
            return self._on_ask_problem(u, interrupted)
        if u.answer == "no" or BYE.search(self.heard.lower()):  # "No thanks", "Thanks, bye!"
            self.step = "done"
            return self._say(("goodbye", {}))
        if u.answer == "yes":
            return self._next("ask_problem", ("what_else", {}))
        return None

    # Helpers

    def _change_id(self, new_id):
        """The caller gives a different ID, or says theirs was wrong, at any later step."""
        if self.status:
            self.steps_tried.append(f"caller changed charger ID from {self.charger_id}")
        self.status = None
        if new_id:
            return self._got_id(Understanding(charger_id=new_id))
        self.charger_id = None
        self.step = "ask_id"
        return self._say(("ask_id_again", {}))

    def technical_problem(self):
        return self._handoff("technical problem", ("technical_problem", {}), ("handoff", {}))

    def _got_id(self, u):
        self.charger_id = u.charger_id
        if self.read_back:  # only the first ID of the call is read back, to keep the call short
            return self._check_status()
        self.read_back = True
        self.step = "confirm_id"  # retries are not reset until the caller confirms
        return self._say(("confirm_id", {"spelled": spell(self.charger_id)}))

    def _check_status(self):
        self.status = CHARGERS.get(self.charger_id, "unknown")
        if self.status == "session_stuck":
            self.steps_tried += [f"remote restart of {self.charger_id}", "re-plug cable"]
            return self._next("ask_fixed", ("fix", {}), ("ask_fixed", {}))
        if self.status == "hardware_fault":
            if nearby := NEARBY.get(self.charger_id):  # let the caller choose
                self.steps_tried.append(f"suggested nearby charger {nearby}")
                return self._next("offer_nearby", ("hardware_fault", {}), ("offer_nearby", self._params()))
            return self._handoff("hardware fault", ("hardware_fault", {}), ("handoff", {}))
        self.not_found.append(self.charger_id)
        self.steps_tried.append(f"{self.charger_id} not found")
        if len(self.not_found) == 1:  # one more go: they may have misread the sticker
            self.step = "ask_id"
            return self._say(("unknown_id", {}))
        return self._handoff("charger ID not found", ("unknown_again", {}))

    def _update_language(self, text, u, code, confidence, llm_ok):
        """Answer in the caller's language. The LLM judges it from the words, which beats
        STT's guess on short turns; STT's guess is only used when the LLM is unavailable."""
        new = u.language_request or u.language
        if not new and not llm_ok and code in ("en", "de") and (confidence or 0) >= LANG_MIN_CONFIDENCE \
                and len(text.split()) >= LANG_MIN_WORDS:
            new = code
        if new:
            self.lang = new

    def _retry(self, interrupted):
        if interrupted:  # they may have missed the question, so say it all again
            return self._failed(*self.last)
        return self._failed((f"reask_{self.step}", self._params()))

    def _question(self):
        """The current step's question, for after a side answer."""
        key = {"offer_nearby": "reask_offer_nearby"}.get(self.step, self.step)
        return (key, self._params())

    def _params(self):
        if not self.charger_id:
            return {}
        return {"spelled": spell(self.charger_id), "nearby": spell(NEARBY.get(self.charger_id, ""))}

    def _failed(self, *parts, step=None):
        """An unclear or rejected turn. After MAX_RETRIES of them, hand off."""
        self.retries += 1
        if self.retries > MAX_RETRIES:
            return self._handoff("could not understand caller", ("too_many_retries", {}), ("handoff", {}))
        self.step = step or self.step
        return self._say(*parts)

    def _next(self, step, *parts):
        self.step, self.retries = step, 0
        return self._say(*parts)

    def _handoff(self, reason, *parts, urgent=False):
        self.step = "handoff"
        self.handoff = {
            "reason": reason,
            "urgent": urgent,
            "charger_id": self.charger_id,
            "language": self.lang,
            "issue": self.issue,
            "status": self.status,
            "steps_tried": list(self.steps_tried),
        }
        return self._say(*parts)

    def _say(self, *parts):
        self.last = list(parts)
        return " ".join(LINES[key][self.lang].format(**params) for key, params in parts)
