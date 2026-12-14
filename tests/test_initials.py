"""Initials of the note's own client and author. All names are invented."""
import pytest


def red(r, t, client="Jane Citizen", author="Alex Rowan"):
    return r.redact(t, client=client, author=author).text


@pytest.mark.parametrize("t,want", [
    ("Seen by AR today.", "Seen by [STAFF] today."),
    ("Signed: AR", "Signed: [STAFF]"),
    ("Seen by A. R. today.", "Seen by [STAFF] today."),
    ("Seen by A Rowan today.", "Seen by [STAFF] today."),
    ("Seen by A. Rowan today.", "Seen by [STAFF] today."),
    ("Seen by Rowan, A today.", "Seen by [STAFF] today."),
    ("JC ate well, JC's daughter rang.", "[CLIENT] ate well, [CLIENT]'s daughter rang."),
    ("J.C. ate well.", "[CLIENT] ate well."),
    ("J Citizen ate well.", "[CLIENT] ate well."),
    ("Citizen J ate well.", "[CLIENT] ate well."),
])
def test_own_initials_are_redacted(redactor, t, want):
    assert red(redactor, t) == want


@pytest.mark.parametrize("t", ["ar to follow up", "ARB met, JCX form", "TI and PN in lounge", "AR1 form", "Room J.C.3"])
def test_not_redacted_lowercase_inside_words_or_other_peoples_initials(redactor, t):
    assert red(redactor, t) == t


def test_excluded_abbreviation_keeps_clinical_meaning(redactor):
    out = red(redactor, "PT session done, P Thomas walked well. BP stable.", client="Paula Thomas", author="")
    assert out == "PT session done, [CLIENT] walked well. BP stable."


def test_three_part_name_and_trailing_I(redactor):
    out = red(redactor, "MAK and MK seen; told Kemp I would ring.", client="Mary Anne Kemp", author="")
    assert out == "[CLIENT] and [CLIENT] seen; told [CLIENT] I would ring."


def test_single_part_name_gives_no_initials(redactor):
    assert red(redactor, "C rang.", client="Cher", author="") == "C rang."


def test_disabled_in_recipe():
    pytest.importorskip("spacy")
    import copy
    import conftest as K
    from redact_au import Redactor, load_recipe
    rec = copy.deepcopy(load_recipe()[0])
    rec["row_initials"]["enabled"] = False
    try:
        r = Redactor(clients=K.CLIENTS, staff=K.STAFF, corpus=K.CORPUS, recipe=rec)
    except OSError as ex:
        pytest.skip(type(ex).__name__)
    assert r.redact("Signed: AR", author="Alex Rowan").text == "Signed: AR"
