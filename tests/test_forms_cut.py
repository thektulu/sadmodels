import pytest

import sadmodels.extracted.django as django
from sadmodels.extracted.django.apps import apps
from sadmodels.extracted.django.conf import settings
from sadmodels.extracted.django.db import models


if not settings.configured:
    settings.configure(
        INSTALLED_APPS=[],
        DATABASES={
            "default": {
                "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
                "NAME": ":memory:",
            }
        },
    )

if not apps.ready:
    django.setup(set_prefix=False)


def test_formfield_integration_is_disabled():
    with pytest.raises(NotImplementedError):
        models.CharField(max_length=10).formfield()
