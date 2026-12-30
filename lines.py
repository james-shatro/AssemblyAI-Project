"""Everything the agent says, in English and German. Pre-written, never generated.

{name} placeholders are filled in by agent.py: {spelled} is a charger ID read in short
groups ("DE-BER-04-12"), {nearby} is the working charger next to a faulty one.
Wording follows the TTS prompting guide: commas and "..." give short pauses.
"""

LINES = {
    "greeting": {
        "en": "Hello, Kalmo Charge driver support. Sie können auch gerne Deutsch sprechen. What can I help you with today?",
        "de": "Hallo, hier ist der Fahrer-Support von Kalmo Charge. You can also speak English. Wie kann ich Ihnen heute helfen?",
    },
    "ask_problem": {
        "en": "What can I help you with today?",
        "de": "Wie kann ich Ihnen heute helfen?",
    },
    "hello_back": {
        "en": "Hi there!",
        "de": "Hallo!",
    },
    "how_are_you": {
        "en": "I'm doing well, thanks for asking.",
        "de": "Danke, mir geht es gut.",
    },
    "off_topic": {
        "en": "Sorry, I can only help with our charging stations.",
        "de": "Entschuldigung, ich kann nur bei Fragen zu unseren Ladesäulen helfen.",
    },
    "sorry_wont_start": {
        "en": "Oh, sorry to hear that... let's get it working.",
        "de": "Oh, das tut mir leid... das bekommen wir hin.",
    },
    "ask_id": {
        "en": "Okay, so first, please tell me the charger ID. It's on the sticker on the front of the charger.",
        "de": "Okay, nennen Sie mir bitte zuerst die Nummer der Ladesäule. Sie steht auf dem Aufkleber vorne an der Säule.",
    },
    "ask_id_short": {  # for a second charger in the same call
        "en": "Sure, what's the ID of that charger?",
        "de": "Gerne, wie lautet die Nummer dieser Ladesäule?",
    },
    "ask_id_again": {
        "en": "Sorry about that. Please read me the full charger ID again.",
        "de": "Entschuldigung. Bitte lesen Sie mir die ganze Nummer der Ladesäule noch einmal vor.",
    },
    # Short re-asks after a turn that didn't answer the question, one per step.
    "reask_ask_problem": {
        "en": "Sorry, I didn't quite catch that. What can I help you with today?",
        "de": "Entschuldigung, das habe ich nicht ganz verstanden. Wie kann ich Ihnen helfen?",
    },
    "reask_ask_id": {
        "en": "Sorry, I didn't catch the ID. Could you read me what's on the sticker again?",
        "de": "Entschuldigung, die Nummer habe ich nicht verstanden. Können Sie mir vorlesen, was auf dem Aufkleber steht?",
    },
    "reask_confirm_id": {
        "en": "Sorry, is {spelled} the right charger ID? Just yes or no is fine.",
        "de": "Entschuldigung, ist {spelled} die richtige Nummer? Ein Ja oder Nein reicht.",
    },
    "reask_ask_fixed": {
        "en": "Okay, just to check... does the display in your car say it's charging?",
        "de": "Okay, nur zur Sicherheit... zeigt Ihr Auto an, dass es lädt?",
    },
    "partial_id": {
        "en": "I got part of that. Could you read me the whole ID, starting with the letters D, E?",
        "de": "Ich habe einen Teil davon. Können Sie mir die ganze Nummer vorlesen, mit D, E am Anfang?",
    },
    "confirm_id": {
        "en": "I have {spelled}. Is that right?",
        "de": "Ich habe {spelled}. Ist das richtig?",
    },
    "unknown_id": {
        "en": "Hmm, I can't find that charger. Are you sure that's the right ID? Could you read it to me again?",
        "de": "Hm, diese Ladesäule finde ich nicht. Sind Sie sicher, dass die Nummer stimmt? Können Sie sie mir noch einmal vorlesen?",
    },
    "unknown_again": {
        "en": "Hmm, still no luck with that one, so I'll pass you over to a colleague. Have a good day!",
        "de": "Hm, die finde ich leider auch nicht, deshalb verbinde ich Sie mit einer Kollegin oder einem Kollegen. Einen schönen Tag noch!",
    },
    "fix": {
        "en": "Right, I've restarted it remotely. Please unplug the cable from your car, plug it back in firmly, and start charging again.",
        "de": "So, ich habe sie gerade neu gestartet. Bitte ziehen Sie das Kabel aus Ihrem Auto, stecken Sie es fest wieder ein und starten Sie den Ladevorgang neu.",
    },
    "ask_fixed": {
        "en": "Is it charging now?",
        "de": "Lädt Ihr Auto jetzt?",
    },
    "charging": {
        "en": "Oh, great, it's charging!",
        "de": "Prima, es lädt!",
    },
    "charging_slowly": {
        "en": "Okay, good, it's charging. It can start a little slowly and should speed up in a few minutes. If it doesn't, just call us back.",
        "de": "Gut, es lädt. Am Anfang kann es etwas langsamer gehen, das sollte in ein paar Minuten besser werden. Falls nicht, rufen Sie uns einfach wieder an.",
    },
    "anything_else": {
        "en": "Is there anything else I can help you with?",
        "de": "Kann ich Ihnen sonst noch helfen?",
    },
    "reask_anything_else": {
        "en": "Sorry, is there anything else I can help you with?",
        "de": "Entschuldigung, kann ich Ihnen sonst noch bei etwas helfen?",
    },
    "what_else": {
        "en": "Sure, what else can I help you with?",
        "de": "Gerne, wobei kann ich Ihnen noch helfen?",
    },
    "goodbye": {
        "en": "Thanks for calling Kalmo Charge, and have a good trip.",
        "de": "Danke für Ihren Anruf bei Kalmo Charge und gute Fahrt.",
    },
    "of_course": {"en": "Yes, of course!", "de": "Ja, natürlich!"},
    "about_agent": {
        "en": "I'm Kalmo Charge's automated assistant, but I can put you through to a colleague at any time.",
        "de": "Ich bin der digitale Assistent von Kalmo Charge, aber ich kann Sie jederzeit mit einer Kollegin oder einem Kollegen verbinden.",
    },
    "sure": {"en": "Of course.", "de": "Natürlich."},
    "still_broken": {
        "en": "Oh, I'm sorry it's still not working.",
        "de": "Oh, das tut mir leid.",
    },
    "hardware_fault": {
        "en": "Hmm, that charger is reporting a hardware fault, so it needs a technician.",
        "de": "Hm, diese Ladesäule meldet einen Hardwarefehler, dafür braucht es eine Technikerin oder einen Techniker.",
    },
    "offer_nearby": {
        "en": "The good news is that charger {nearby}, right next to it, is working. Would you like to just use that one? Otherwise I can put you through to a colleague.",
        "de": "Die gute Nachricht: Die Ladesäule {nearby} direkt daneben funktioniert. Möchten Sie einfach dort laden? Sonst verbinde ich Sie gerne mit einer Kollegin oder einem Kollegen.",
    },
    "reask_offer_nearby": {
        "en": "Would you like to use charger {nearby} instead, or shall I put you through to a colleague?",
        "de": "Möchten Sie an der Ladesäule {nearby} laden, oder soll ich Sie mit einer Kollegin oder einem Kollegen verbinden?",
    },
    "use_nearby": {
        "en": "Great. I've reported the fault on the other charger, so a technician will take a look at it.",
        "de": "Prima. Ich habe den Fehler an der anderen Ladesäule gemeldet, eine Technikerin oder ein Techniker schaut sich das an.",
    },
    "other_issue": {
        "en": "Okay, that's not something I can sort out myself.",
        "de": "Okay, das kann ich leider nicht selbst erledigen.",
    },
    "too_many_retries": {
        "en": "I'm sorry, I'm having trouble understanding.",
        "de": "Es tut mir leid, ich habe Sie leider nicht gut verstanden.",
    },
    "safety": {
        "en": "Please step away from the charger and don't touch the cable. If anyone is hurt or in danger, call 112. I'm connecting you to a colleague right now.",
        "de": "Bitte gehen Sie von der Ladesäule weg und berühren Sie das Kabel nicht. Wenn jemand verletzt oder in Gefahr ist, rufen Sie die 112. Ich verbinde Sie sofort mit einer Kollegin oder einem Kollegen.",
    },
    "wait": {
        "en": "No problem, take your time. Just tell me when you're ready.",
        "de": "Kein Problem, lassen Sie sich Zeit. Sagen Sie mir einfach Bescheid.",
    },
    "needs_human": {
        "en": "Okay, no problem, I'll get you some help with that.",
        "de": "Okay, kein Problem, dafür hole ich Ihnen Unterstützung.",
    },
    "technical_problem": {
        "en": "Sorry, I'm having a technical problem.",
        "de": "Entschuldigung, ich habe gerade ein technisches Problem.",
    },
    "handoff": {
        "en": "I'll connect you to a colleague now. Have a good day!",
        "de": "Ich verbinde Sie jetzt mit einer Kollegin oder einem Kollegen. Einen schönen Tag noch!",
    },
}
