"""App names: validation and lookups (pure)."""
import pytest

from stepstitch_service.app_labels import AppLabels


def test_unknown_app_shows_its_raw_id():
    labels = AppLabels.from_dict({"apps": {"web": {"name": "Web checkout", "owner": "Payments"}}})
    assert labels.name("web") == "Web checkout"
    assert labels.owner("web") == "Payments"
    assert labels.name("mobile") == "mobile"
    assert labels.owner("mobile") is None
    assert AppLabels.from_dict({}).name("web") == "web"


@pytest.mark.parametrize("raw", [
    {"apps": {"web": {"name": "x" * 81}}},
    {"apps": {"web": {"name": "ok", "owner": "y" * 81}}},
    {"apps": {"web": {"name": 7}}},
    {"apps": {"web": {"name": "ok", "owner": ["a"]}}},
    {"apps": {"web": {"name": "bad\x00name"}}},
    {"apps": {"web": {"name": "  "}}},
    {"apps": {"web": "Web"}},
    {"apps": ["web"]},
    ["not", "a", "dict"],
])
def test_labels_reject_long_or_non_text_values(raw):
    with pytest.raises(ValueError):
        AppLabels.from_dict(raw)


def test_labels_round_trip_and_blank_owner_is_none():
    labels = AppLabels.from_dict({"apps": {"web": {"name": " Web ", "owner": " "}}})
    assert labels.as_dict() == {"apps": {"web": {"name": "Web", "owner": None}}}
    assert AppLabels.from_dict(labels.as_dict()) == labels
