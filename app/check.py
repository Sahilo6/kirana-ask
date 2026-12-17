"""The checker: every number in the model's sentence must be a number in the facts.

The model only writes words. Code owns the numbers. If the sentence has a number that is not a
fact (or leaves out the rupee total), the user gets code's own sentence instead.
A rounded "Rs 78,000" for 78,120 fails on purpose: rounding is a choice for code, not the model.
"""

import re

# A run of digits, with commas inside (78,120 or 1,23,456) and an optional decimal part.
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> list[float]:
    """All the numbers in a piece of text, commas removed: 'Rs 1,23,456.' -> [123456.0]."""
    found = []
    for match in NUMBER.finditer(text):
        digits = match.group().replace(",", "")
        if digits:
            found.append(float(digits))
    return found


def fact_numbers(facts: dict) -> set[float]:
    """Every number the facts contain, also inside text like 'March 2026'."""
    allowed = set()
    for value in facts.values():
        if isinstance(value, bool):
            continue
        if isinstance(value, int | float):
            allowed.add(float(value))
        elif isinstance(value, str):
            allowed.update(numbers_in(value))
    return allowed


def code_sentence(facts: dict) -> str:
    """The plain sentence code writes itself when the model's sentence fails the check."""
    return (
        f"{facts['item'].capitalize()}, {facts['period']}: {facts['units']} units, Rs {facts['amount_inr']}."
    )


def check(sentence: str, facts: dict) -> tuple[str, bool, list[float]]:
    """Return (sentence to show, checked?, numbers the facts do not support)."""
    found = numbers_in(sentence)
    allowed = fact_numbers(facts)
    unsupported = [n for n in found if n not in allowed]
    if not unsupported and float(facts["amount_inr"]) in found:
        return sentence, True, []
    return code_sentence(facts), False, unsupported
