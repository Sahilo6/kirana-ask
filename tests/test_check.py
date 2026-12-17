import pytest

from app.check import check, numbers_in

FACTS = {"item": "rice", "period": "March 2026", "units": 1280, "amount_inr": 79360}


def test_numbers_in_removes_commas_both_ways():
    assert numbers_in("Rs 78,120 and Rs 1,23,456.") == [78120.0, 123456.0]


@pytest.mark.parametrize(
    "sentence",
    [
        "In March 2026, Kesar Kirana sold 1,280 units of rice worth Rs 79,360.",
        "Rice in March 2026 brought in Rs 79360.",
        "Rice sales in March 2026 were ₹79,360 from 1280 units.",
    ],
)
def test_a_sentence_with_only_fact_numbers_passes(sentence):
    shown, ok, bad = check(sentence, FACTS)
    assert ok and shown == sentence and bad == []


def test_a_rounded_number_fails_on_purpose():
    shown, ok, bad = check("Rice in March 2026 made about Rs 79,000.", FACTS)
    assert not ok and bad == [79000.0]
    assert "79360" in shown  # the user gets code's own sentence


def test_a_made_up_number_fails():
    _, ok, bad = check("Rice made Rs 79,360, up 12% on February.", FACTS)
    assert not ok and 12.0 in bad


def test_leaving_out_the_rupee_total_fails():
    _, ok, bad = check("Rice sold 1,280 units in March 2026.", FACTS)
    assert not ok and bad == []
