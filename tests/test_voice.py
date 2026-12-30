from types import SimpleNamespace as W

from voice import steady_words


def test_partials_show_only_the_words_stt_is_sure_of():
    # A real partial: "D" was a guess that became "DEBER0412" two partials later.
    words = [W(text="The", confidence=1.0), W(text="ID", confidence=1.0), W(text="is", confidence=1.0),
             W(text="D", confidence=0.38)]
    assert steady_words(words) == "The ID is"
    assert steady_words([W(text="you", confidence=0.3)]) == ""  # an early guess shows nothing yet
    assert steady_words(None) == ""
