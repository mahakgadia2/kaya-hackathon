"""Short datasheet quotes ("460 V", "60 Hz", "3 ph") are verified against the cited page as whole matches only.
Before, every quote under 6 characters stayed UNVERIFIED even when it was on the page word for word."""
from equiva.agents import docs

P1 = "data/blind/beta/P1_datasheet.pdf"          # "Motor: 20 hp, TEFC, 460 V, 60 Hz, 3 ph, FLA 22.9 A" on page 1


def test_short_quotes_on_the_cited_page_are_verified():
    pages = docs.page_texts(P1)
    for q in ("460 V", "60 Hz", "3 ph"):
        assert docs.excerpt_on_page(q, pages, 1) == (True, 1), q


def test_short_quotes_need_a_whole_match_on_the_cited_page():
    pages = [(1, "Configuration: BLD-A5x6-11/20HP/460V60Hz/TOP"), (2, "Motor: 13 ph, 1460 V, 60 Hzx")]
    assert docs.excerpt_on_page("60 Hz", pages, 1)[0] is False      # only inside "460V60Hz"
    assert docs.excerpt_on_page("3 ph", pages, 2)[0] is False       # only inside "13 ph"
    assert docs.excerpt_on_page("460 V", pages, 2)[0] is False      # only inside "1460 V"
    assert docs.excerpt_on_page("60 Hz", pages, 2)[0] is False      # followed by a letter
    real = docs.page_texts(P1)
    assert docs.excerpt_on_page("460 V", real, 2)[0] is False       # right text, wrong page cited
    assert docs.excerpt_on_page("460 V", real, None)[0] is False    # no page cited
    assert docs.excerpt_on_page("V", real, 1)[0] is False           # too short to mean anything


def test_long_quotes_behave_as_before():
    pages = docs.page_texts(P1)
    assert docs.excerpt_on_page("Motor: 20 hp, TEFC, 460 V, 60 Hz, 3 ph", pages, 1) == (True, 1)
    assert docs.excerpt_on_page("Motor: 25 hp, TEFC, 460 V, 60 Hz, 3 ph", pages, 1)[0] is False


def test_long_quote_with_a_changed_number_after_40_characters_is_rejected():
    # The trim tolerance (first 40 characters match) used to accept any tail; now every number must match too.
    pages = [(1, "Motor: 20 hp, TEFC, 460 V, 60 Hz, 3 ph. Short-circuit rating 65 kA for 0.5 s at the main breaker.")]
    head = "Motor: 20 hp, TEFC, 460 V, 60 Hz, 3 ph. Short-circuit rating "
    assert docs.excerpt_on_page(head + "65 kA for 0.5 s", pages, 1) == (True, 1)
    assert docs.excerpt_on_page(head + "65 kA for 0.5 sec", pages, 1) == (True, 1)   # trimmed or reworded tail
    assert docs.excerpt_on_page(head + "100 kA for 0.5 s", pages, 1)[0] is False
    assert docs.excerpt_on_page(head + "65 kA for 5 s", pages, 1)[0] is False
    assert docs.excerpt_on_page(head + "0.5 kA for 65 s", pages, 1)[0] is False      # same numbers, wrong order
