import pytest

CLIENTS = {"Jane Citizen", "Priya Nowak", "Tom Iwanski"}
STAFF = {"Alex Rowan", "Sam Kowalczyk"}
CORPUS = ["the resident ate well and slept", "will went to the shop in the hill"] * 3


@pytest.fixture(scope="session")
def redactor():
    """All names and sentences in the tests are invented."""
    pytest.importorskip("spacy")
    from redact_au import Redactor
    try:
        return Redactor(clients=CLIENTS, staff=STAFF, corpus=CORPUS)
    except OSError as ex:          # en_core_web_lg not installed
        pytest.skip(f"spaCy model not available: {type(ex).__name__}")
