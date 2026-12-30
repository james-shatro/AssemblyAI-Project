"""Scripted calls through the dialogue logic. One test per behaviour. No network."""

import pytest

from agent import Agent, Understanding, is_echo, parse_charger_id, rules
from lines import LINES


def call(*turns):
    """Run a call. Each turn is text, or (text, language_code, confidence)."""
    agent = Agent()
    replies = [agent.start()]
    for turn in turns:
        text, code, conf = (turn, None, None) if isinstance(turn, str) else turn
        replies.append(agent.handle(text, code, conf))
    return agent, replies


# --- Reading the caller -----------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("The ID is DEBER0412.", "DE-BER-0412"),                         # as STT writes it
    ("Die Nummer ist D E B E R null vier eins zwo", "DE-BER-0412"),  # spelled out in German
    ("de e be e er null vier eins zwo", "DE-BER-0412"),              # German letter names
    ("D E K oh E oh four twelve", "DE-KOE-0412"),                    # "oh" as a letter and as zero
    ("my charger is broken", None),
])
def test_parse_charger_id(text, expected):
    assert parse_charger_id(text) == expected


@pytest.mark.parametrize("text, answer", [
    ("Ja, genau", "yes"), ("it's charging", "yes"), ("still not charging", "no"), ("hmm", None),
])
def test_yes_no(text, answer):
    assert rules(text).answer == answer


# --- Happy paths ------------------------------------------------------------

def test_english_call_is_resolved():
    agent, r = call(
        ("My charger won't start", "en", 0.9),
        ("It's D E B E R zero four one two", "en", 0.8),
        ("Yes, that's right", "en", 0.9),
        ("Yes it's charging now", "en", 0.9),
        ("No, that's all, thanks", "en", 0.9),
    )
    assert "please tell me the charger ID" in r[1]
    assert r[2] == "I have DE-BER-04-12. Is that right?"  # read in short groups, like a phone number
    assert r[3].startswith("Right, I've restarted it remotely")
    assert "restarted it remotely" in r[3]
    assert r[4] == "Oh, great, it's charging! Is there anything else I can help you with?"
    assert "have a good trip" in r[5]
    assert agent.step == "done" and agent.handoff is None


def test_german_call_is_resolved():
    agent, r = call(
        ("Meine Ladesäule startet nicht", "de", 0.95),
        ("Die Nummer ist D E B E R null vier eins zwei", "de", 0.95),
        ("Ja, richtig", "de", 0.6),
        ("Ja, es lädt jetzt", "de", 0.9),
        ("Nein, danke", "de", 0.9),
    )
    assert "Ist das richtig?" in r[2]
    assert "sonst noch helfen" in r[4]
    assert "gute Fahrt" in r[5]
    assert agent.lang == "de" and agent.step == "done"


# --- Opening ----------------------------------------------------------------

@pytest.mark.parametrize("text, reply", [
    ("Hello?", "Hi there! What can I help you with today?"),
    ("Hi, how are you?", "I'm doing well, thanks for asking. What can I help you with today?"),
])
def test_small_talk_gets_a_friendly_reply(text, reply):
    agent, r = call(text)
    assert r[1] == reply and agent.retries == 0


def test_off_topic_is_redirected_then_handed_off():
    agent = Agent()
    agent.start()
    off = Understanding(intent="off_topic")
    reply = agent.handle("What's the weather in Berlin?", llm=off)
    assert reply == "Sorry, I can only help with our charging stations. What can I help you with today?"
    agent.handle("Any good restaurants?", llm=off)
    agent.handle("What time is it?", llm=off)
    assert agent.step == "handoff"


def test_other_kalmo_issue_hands_off():
    agent, r = call("I was charged twice on my invoice")
    assert agent.handoff["reason"] == "other issue"
    assert agent.handoff["issue"] == "I was charged twice on my invoice"


def test_card_mentioned_in_wont_start_call_is_not_billing():
    agent, r = call("I tried my card but the charger won't start")
    assert agent.step == "ask_id" and agent.handoff is None


# --- Charger ID -------------------------------------------------------------

def test_wrong_id_asks_for_the_full_id_again():
    agent, r = call("My charger won't start", "DE BER 0421", "No")
    assert r[3] == "Sorry about that. Please read me the full charger ID again."
    reply = agent.handle("DE BER 0412")  # only the first ID is read back
    assert agent.charger_id == "DE-BER-0412" and agent.step == "ask_fixed" and "restarted it remotely" in reply


def test_unknown_id_asks_once_more_then_hands_off():
    agent, r = call("My charger won't start", "DE BER 9999", "yes", "DE BER 9998")
    assert r[3].startswith("Hmm, I can't find that charger. Are you sure that's the right ID?")
    assert agent.handoff["reason"] == "charger ID not found" and r[4].startswith("Hmm, still no luck")
    assert agent.steps_tried == ["DE-BER-9999 not found", "DE-BER-9998 not found"]


def test_unknown_id_then_the_right_one_is_fixed():
    agent, r = call("My charger won't start", "DE BER 9999", "yes", "Oh sorry, DE BER 0412")
    assert agent.step == "ask_fixed" and "restarted it remotely" in r[4] and "Is that right" not in r[4]


def test_unknown_id_and_caller_is_sure_hands_off():
    agent, r = call("My charger won't start", "DE BER 9999", "yes", "Yes, I'm sure")
    assert agent.handoff["reason"] == "charger ID not found"


def test_second_charger_gets_a_short_id_question():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "yes it's charging",
                    "My partner's charger isn't working either")
    assert r[5] == "Sure, what's the ID of that charger?" and agent.step == "ask_id"


def test_hardware_fault_offers_the_charger_next_to_it():
    agent, r = call("My charger won't start", "DE MUC 0107", "yes", "Yes, I'll use that one", "No, that's it")
    assert "hardware fault" in r[3] and "DE-MUC-01-08, right next to it, is working" in r[3]
    assert r[4].startswith("Great. I've reported the fault") and "anything else" in r[4]
    assert agent.step == "done" and agent.handoff is None  # resolved: no colleague needed
    assert agent.steps_tried == ["suggested nearby charger DE-MUC-0108", "reported hardware fault on DE-MUC-0107",
                                 "caller moved to DE-MUC-0108"]


def test_hardware_fault_hands_off_if_the_caller_wants_a_colleague():
    agent, r = call("My charger won't start", "DE MUC 0107", "yes", "No, I'd rather speak to someone")
    assert agent.handoff["reason"] == "hardware fault, caller wants a colleague"


def test_anything_else_lets_the_caller_start_again_with_another_charger():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "yes it's charging",
                    "Actually yes, my friend's charger DE MUC 0107 won't start either")
    assert agent.step == "offer_nearby" and agent.charger_id == "DE-MUC-0107"  # checked straight away
    assert "DE-BER-0412 charging again" in agent.steps_tried


def test_three_failed_turns_hand_off():
    # Unclear answers and rejected IDs share one counter, so a caller can't loop forever.
    agent, r = call("My charger won't start", "um", "DE BER 0421", "no", "hmm")
    assert r[2].startswith("Sorry, I didn't catch the ID")
    assert agent.handoff["reason"] == "could not understand caller"


def test_part_of_an_id_asks_for_the_whole_id():
    agent, r = call("My charger won't start", "It's BER something, 0412 I think")
    assert r[2].startswith("I got part of that") and agent.step == "ask_id"


def test_unsure_if_charging_asks_one_follow_up():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "I don't know, the light is blinking blue",
                    "Yes, the car says charging")
    assert "does the display in your car say it's charging" in r[4]
    assert agent.step == "anything_else"


def test_reading_the_same_id_again_confirms_it():
    agent, r = call("My charger won't start", "DE BER 0412", "D E B E R 0 4 1 2")
    assert agent.step == "ask_fixed"


def test_charging_slowly_is_resolved_with_a_note():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "It's charging, but really slowly")
    assert "speed up in a few minutes" in r[4] and agent.step == "anything_else"
    assert agent.steps_tried[-1] == "caller says it is charging slowly"


# --- Handoffs ---------------------------------------------------------------

def test_not_fixed_hands_off_with_summary():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "No, still not charging")
    assert agent.handoff == {
        "reason": "still not charging after fix",
        "urgent": False,
        "charger_id": "DE-BER-0412",
        "language": "en",
        "issue": "My charger won't start",
        "status": "session_stuck",
        "steps_tried": ["remote restart of DE-BER-0412", "re-plug cable"],
    }


def test_asking_for_a_person_hands_off():
    agent, r = call("My charger won't start", "Ich möchte mit einem Mitarbeiter sprechen")
    assert agent.handoff["reason"] == "caller asked for a person"


@pytest.mark.parametrize("text", ["There's smoke coming out of the charger", "Da kommen Funken raus"])
def test_safety_is_urgent_handoff(text):
    agent, r = call("My charger won't start", text)
    assert agent.handoff["urgent"] is True
    assert "112" in r[2]


def test_llm_cannot_override_safety():
    agent = Agent()
    agent.start()
    agent.handle("There is smoke", llm=Understanding(intent="wont_start"))
    assert agent.handoff["urgent"] is True


# --- Language ---------------------------------------------------------------

def test_switch_language_midway_keeps_step():
    agent, r = call(
        ("My charger won't start", "en", 0.9),
        ("Die Nummer ist D E B E R null vier eins zwei", "de", 0.95),
    )
    assert agent.lang == "de" and agent.step == "confirm_id"
    assert "Ist das richtig?" in r[2]


def test_short_answers_do_not_switch_language():
    agent, r = call(("My charger won't start", "en", 0.9), ("DE BER 0412", "en", 0.9), ("ja", "de", 0.99))
    assert agent.lang == "en" and agent.step == "ask_fixed"


def test_low_confidence_does_not_switch_language():
    agent, r = call(("Mein charger startet nicht", "de", 0.1))
    assert agent.lang == "en"


def test_asking_for_german_says_of_course_then_the_question_in_german():
    agent, r = call(("My charger won't start", "en", 0.9), ("Can you speak German please?", "en", 0.9))
    assert agent.lang == "de" and agent.step == "ask_id" and agent.retries == 0
    assert r[2].startswith("Ja, natürlich! Okay, nennen Sie mir bitte zuerst die Nummer")


def test_do_you_speak_german_at_the_start():
    agent, r = call("Sprechen Sie Deutsch?")
    assert r[1] == "Ja, natürlich! Wie kann ich Ihnen heute helfen?"


def test_llm_language_beats_a_wrong_stt_guess():
    # STT said "de" (0.64) for clearly English words right after the caller asked for German.
    agent = Agent()
    agent.start()
    agent.handle("Sprechen Sie Deutsch?", "de", 0.95, llm=Understanding(language_request="de", language="de"))
    reply = agent.handle("Yeah, my charger isn't working.", "de", 0.64, llm=Understanding(intent="wont_start", language="en"))
    assert agent.lang == "en" and "please tell me the charger ID" in reply


def test_are_you_a_robot_is_answered_not_handed_off():
    agent, r = call("My charger won't start", "Wait, are you a human?")
    assert r[2].startswith("I'm Kalmo Charge's automated assistant") and agent.step == "ask_id"


# --- Interruptions ----------------------------------------------------------

def test_interrupted_readback_is_read_again_before_accepting_yes():
    agent, r = call("My charger won't start", "DE BER 0412")
    agent.mark_interrupted()
    again = agent.handle("yes")
    assert "DE-BER-04-12" in again and agent.step == "confirm_id"
    assert "restarted" in agent.handle("yes")


def test_interrupted_line_is_repeated_in_full_when_unclear():
    agent, r = call("My charger won't start", "DE BER 0412", "yes")
    agent.mark_interrupted()
    assert agent.handle("sorry, what?") == r[3]


# --- Going back and global requests ----------------------------------------

def test_new_id_after_the_fix_is_checked_without_a_read_back():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "Oh wait, it's actually DE MUC 0107")
    assert agent.charger_id == "DE-MUC-0107" and agent.step == "offer_nearby" and agent.status == "hardware_fault"
    assert "Is that right" not in r[4]
    assert "caller changed charger ID from DE-BER-0412" in agent.steps_tried


def test_wrong_id_after_the_fix_asks_for_the_id_again():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "Sorry, I gave you the wrong number")
    assert agent.step == "ask_id" and agent.charger_id is None
    assert r[4] == "Sorry about that. Please read me the full charger ID again."


def test_repeat_says_the_last_line_again_without_a_retry():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "Can you say that again?")
    assert r[4] == r[3] and agent.retries == 0


def test_wait_keeps_the_step_and_the_question():
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "Hang on, it's still starting")
    assert r[4].startswith("No problem, take your time") and agent.step == "ask_fixed"
    assert "Is it charging now?" in agent.handle("say that again")  # the question is still there
    assert "anything else" in agent.handle("yes it's charging")


def test_llm_needs_human_hands_off_with_its_note():
    agent = Agent()
    agent.start()
    agent.handle("My charger won't start")
    reply = agent.handle("I don't have my glasses, I can't read the code",
                         llm=Understanding(intent="needs_human", note="caller can't read the charger ID"))
    assert reply.startswith("Okay, no problem, I'll get you some help with that.")
    assert reply.count("colleague") == 1
    assert agent.handoff["reason"] == "caller can't read the charger ID"


def test_someone_in_a_sentence_is_not_a_request_for_a_person():
    agent, r = call("Someone parked in the bay and my charger won't start")
    assert agent.step == "ask_id"


def test_llm_decides_on_person_requests_when_it_answers():
    agent = Agent()
    agent.start()
    agent.handle("can I talk to someone about this", llm=Understanding(intent="wont_start"))
    assert agent.step == "ask_id"


def test_technical_problem_hands_off():
    agent, r = call("My charger won't start")
    assert agent.technical_problem().startswith("Sorry, I'm having a technical problem.")
    assert agent.handoff["reason"] == "technical problem"


@pytest.mark.parametrize("text, expected", [
    ("yeah", True), ("mhm, okay", True), ("ja genau", True),
    ("yeah, but that's the wrong number", False), ("wait", False), ("no", False),
])
def test_backchannel(text, expected):
    from agent import is_backchannel
    assert is_backchannel(text) is expected


@pytest.mark.parametrize("text, answer, language", [
    ("It's charging, no problems", "yes", None),
    ("My German car won't charge", "no", None),
    ("Auf Deutsch bitte", None, "de"),
])
def test_rules_edge_cases(text, answer, language):
    u = rules(text)
    assert (u.answer, u.language_request) == (answer, language)


def test_language_switch_after_didnt_catch_asks_only_the_question():
    agent, r = call(("um", "en", 0.9), ("Auf Deutsch bitte", "de", 0.9))
    assert r[2] == "Ja, natürlich! Wie kann ich Ihnen heute helfen?"


@pytest.mark.parametrize("partial, expected", [
    ("You", False), ("Yeah.", False), ("mhm okay", False),   # rough early partials and backchannels
    ("Stop", True), ("Nein", True), ("Hi, my", True), ("that's wrong", True),
])
def test_wants_the_floor(partial, expected):
    from agent import wants_the_floor
    assert wants_the_floor(partial) is expected


@pytest.mark.parametrize("text", ["Thanks, bye!", "Okay, thank you", "Danke schön", "That's it"])
def test_goodbye_after_anything_else_ends_the_call(text):
    agent, r = call("My charger won't start", "DE BER 0412", "yes", "yes it's charging", text)
    assert agent.step == "done" and "have a good trip" in r[5]


def test_the_agents_own_voice_from_the_speakers_is_echo():
    line = LINES["ask_id"]["en"]
    assert is_echo("please tell me the charger ID", line)   # its own words, picked up by the mic
    assert is_echo("Sorry", LINES["ask_id_again"]["en"])
    for caller in ["yes", "DE BER 0412", "stop, wait", "The ID is DE BER 0412", "no"]:
        assert not is_echo(caller, line), caller

