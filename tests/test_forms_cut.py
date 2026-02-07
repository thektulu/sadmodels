import pytest

import sadmodels.extracted.django as django
from sadmodels.extracted.django.namespaces import namespaces
from sadmodels.extracted.django.conf import settings
from sadmodels.extracted.django.db import models


if not settings.configured:
    settings.configure(
        INSTALLED_NAMESPACES=[],
        DATABASES={
            "default": {
                "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
                "NAME": ":memory:",
            }
        },
    )

if not namespaces.ready:
    django.setup(set_prefix=False)


def test_formfield_api_is_removed():
    field = models.CharField(max_length=10)
    assert not hasattr(field, "formfield")
    with pytest.raises(AttributeError):
        getattr(field, "formfield")()
