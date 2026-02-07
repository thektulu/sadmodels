from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.core.exceptions import FieldError
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_custom_lookups_ported": NamespaceConfig()},
    )


_configure_runtime()


class Author(models.Model):
    name = models.CharField(max_length=10)
    birthdate = models.DateField()

    class Meta:
        namespace = "sadmodels_custom_lookups_ported"


class YearTransform(models.Transform):
    lookup_name = "testyear"

    def as_sql(self, compiler, connection):
        lhs_sql, params = compiler.compile(self.lhs)
        return connection.ops.date_extract_sql("year", lhs_sql, params)

    @property
    def output_field(self):
        return models.IntegerField()


class TrackCallsYearTransform(YearTransform):
    lookup_name = "testyear"
    call_order = []

    def get_lookup(self, lookup_name):
        self.call_order.append("lookup")
        return super().get_lookup(lookup_name)

    def get_transform(self, lookup_name):
        self.call_order.append("transform")
        return super().get_transform(lookup_name)


def test_lookup_transform_call_order():
    models.DateField.register_lookup(TrackCallsYearTransform)
    try:
        with pytest.raises(FieldError, match="Unsupported lookup 'junk'"):
            Author.objects.filter(birthdate__testyear__junk=2012)
        assert TrackCallsYearTransform.call_order == ["lookup", "transform"]

        TrackCallsYearTransform.call_order = []
        with pytest.raises(FieldError, match="Unsupported lookup 'junk__more_junk'"):
            Author.objects.filter(birthdate__testyear__junk__more_junk=2012)
        assert TrackCallsYearTransform.call_order == ["transform"]

        TrackCallsYearTransform.call_order = []
        Author.objects.filter(birthdate__testyear=2012)
        assert TrackCallsYearTransform.call_order == ["lookup"]

        TrackCallsYearTransform.call_order = []
        Author.objects.filter(birthdate__testyear__exact=2012)
        assert TrackCallsYearTransform.call_order == ["lookup"]
    finally:
        models.DateField._unregister_lookup(TrackCallsYearTransform)
