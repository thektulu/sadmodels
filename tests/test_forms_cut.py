import pytest

from sadmodels import configure
from sadmodels.extracted.django.db import models


@pytest.fixture(autouse=True)
def runtime():
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
                "NAME": ":memory:",
            }
        },
        namespaces={},
    )


def test_formfield_api_is_removed():
    field = models.CharField(max_length=10)
    assert not hasattr(field, "formfield")
    with pytest.raises(AttributeError):
        getattr(field, "formfield")()
