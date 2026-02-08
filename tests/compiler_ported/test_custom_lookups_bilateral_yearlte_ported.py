from __future__ import annotations

from contextlib import contextmanager
from datetime import date

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models.functions import Lower


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={
            "sadmodels_custom_lookups_bilateral_yearlte_ported": NamespaceConfig()
        },
    )


_configure_runtime()


class Author(models.Model):
    name = models.CharField(max_length=20)
    alias = models.CharField(max_length=20, default="")
    age = models.IntegerField(null=True)
    average_rating = models.FloatField(null=True)
    birthdate = models.DateField(null=True)

    class Meta:
        namespace = "sadmodels_custom_lookups_bilateral_yearlte_ported"


class Div3BilateralTransform(models.Transform):
    bilateral = True
    lookup_name = "div3"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = compiler.compile(self.lhs)
        return "(%s) %% 3" % lhs, lhs_params


class Mult3BilateralTransform(models.Transform):
    bilateral = True
    lookup_name = "mult3"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = compiler.compile(self.lhs)
        return "3 * (%s)" % lhs, lhs_params


class UpperBilateralTransform(models.Transform):
    bilateral = True
    lookup_name = "upper"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = compiler.compile(self.lhs)
        return "UPPER(%s)" % lhs, lhs_params


class LastDigitTransform(models.Transform):
    lookup_name = "lastdigit"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = compiler.compile(self.lhs)
        return "SUBSTR(CAST(%s AS CHAR(2)), 2, 1)" % lhs, lhs_params


class InMonth(models.lookups.Lookup):
    lookup_name = "inmonth"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = self.process_lhs(compiler, connection)
        rhs, rhs_params = self.process_rhs(compiler, connection)
        params = lhs_params + rhs_params + lhs_params + rhs_params
        return (
            "%s >= date_trunc('month', %s) and "
            "%s < date_trunc('month', %s) + interval '1 months'" % (lhs, rhs, lhs, rhs),
            params,
        )


class YearTransform(models.Transform):
    lookup_name = "testyear"

    def as_sql(self, compiler, connection):
        lhs_sql, params = compiler.compile(self.lhs)
        return connection.ops.date_extract_sql("year", lhs_sql, params)

    @property
    def output_field(self):
        return models.IntegerField()


@YearTransform.register_lookup
class YearExact(models.lookups.Lookup):
    lookup_name = "exact"

    def as_sql(self, compiler, connection):
        lhs_sql, lhs_params = self.process_lhs(compiler, connection, self.lhs.lhs)
        rhs_sql, rhs_params = self.process_rhs(compiler, connection)
        params = lhs_params + rhs_params + lhs_params + rhs_params
        return (
            "%(lhs)s >= (%(rhs)s || '-01-01')::date "
            "AND %(lhs)s <= (%(rhs)s || '-12-31')::date"
            % {"lhs": lhs_sql, "rhs": rhs_sql},
            params,
        )


@YearTransform.register_lookup
class YearLte(models.lookups.LessThanOrEqual):
    def as_sql(self, compiler, connection):
        real_lhs = self.lhs.lhs
        lhs_sql, params = self.process_lhs(compiler, connection, real_lhs)
        rhs_sql, rhs_params = self.process_rhs(compiler, connection)
        params = (*params, *rhs_params)
        return "%s <= (%s || '-12-31')::date" % (lhs_sql, rhs_sql), params


@contextmanager
def _register_lookup(target, lookup, lookup_name=None):
    target.register_lookup(lookup, lookup_name)
    try:
        yield
    finally:
        target._unregister_lookup(lookup, lookup_name)


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Author)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Author)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")


def _author_names(qs):
    return list(qs.order_by("name").values_list("name", flat=True))


def _seed_year_authors(*, with_fexpr_ages=False):
    a1 = Author.objects.create(name="a1", alias="a1", birthdate=date(1981, 2, 16))
    a2 = Author.objects.create(
        name="a2",
        alias="a2",
        birthdate=date(2012, 2, 29),
        age=2011 if with_fexpr_ages else None,
    )
    a3 = Author.objects.create(
        name="a3",
        alias="a3",
        birthdate=date(2012, 1, 31),
        age=2012 if with_fexpr_ages else None,
    )
    a4 = Author.objects.create(
        name="a4",
        alias="a4",
        birthdate=date(2012, 3, 1),
        age=2013 if with_fexpr_ages else None,
    )
    return a1, a2, a3, a4


def test_custom_lookup_with_subquery():
    # Port of custom_lookups/tests.py::LookupTests.test_custom_lookup_with_subquery
    class NotEqual(models.Lookup):
        lookup_name = "ne"

        def as_sql(self, compiler, connection):
            lhs, lhs_params = self.process_lhs(compiler, connection)
            rhs, rhs_params = self.process_rhs(compiler, connection)
            params = lhs_params + rhs_params
            return "%s <> %s" % (lhs, rhs), params

    Author.objects.create(name="Isabella", alias="i")

    with _register_lookup(models.Field, NotEqual):
        qs = Author.objects.annotate(
            unknown_age=models.Subquery(
                Author.objects.filter(age__isnull=True).order_by("name").values("name")[
                    :1
                ]
            )
        ).filter(unknown_age__ne="Plato")
        with pytest.raises(UnsupportedTranslation, match="Lookup 'ne' is not supported"):
            list(qs)

        qs = Author.objects.annotate(
            unknown_age=Lower(
                Author.objects.filter(age__isnull=True).order_by("name").values("name")[
                    :1
                ]
            )
        ).filter(unknown_age__ne="plato")
        with pytest.raises(UnsupportedTranslation, match="Lookup 'ne' is not supported"):
            list(qs)


def test_custom_exact_lookup_none_rhs():
    # Port of custom_lookups/tests.py::LookupTests.test_custom_exact_lookup_none_rhs
    field = Author._meta.get_field("birthdate")
    old_exact = field.get_lookup("exact")
    author = Author.objects.create(name="author", alias="author", birthdate=None)
    try:
        field.register_lookup(YearExact, "exact")
        assert Author.objects.get(birthdate__exact=None) == author
    finally:
        field.register_lookup(old_exact, "exact")


def test_birthdate_month():
    # Port of custom_lookups/tests.py::LookupTests.test_birthdate_month
    _seed_year_authors()
    with _register_lookup(models.DateField, InMonth):
        with pytest.raises(
            UnsupportedTranslation, match="Lookup 'inmonth' is not supported"
        ):
            list(Author.objects.filter(birthdate__inmonth=date(2012, 2, 1)))


def test_bilateral_upper():
    # Port of custom_lookups/tests.py::BilateralTransformTests.test_bilateral_upper
    with _register_lookup(models.CharField, UpperBilateralTransform):
        Author.objects.create(name="Doe", alias="doe")
        Author.objects.create(name="doe", alias="doe")
        Author.objects.create(name="Foo", alias="foo")
        with pytest.raises(
            UnsupportedTranslation, match="Unsupported Func 'UpperBilateralTransform'"
        ):
            list(Author.objects.filter(name__upper="doe"))


def test_bilateral_inner_qs():
    # Port of custom_lookups/tests.py::BilateralTransformTests.test_bilateral_inner_qs
    with _register_lookup(models.CharField, UpperBilateralTransform):
        with pytest.raises(
            (NotImplementedError, UnsupportedTranslation),
            match="Bilateral transformations on nested querysets are not implemented.|UpperBilateralTransform",
        ):
            list(Author.objects.filter(name__upper__in=Author.objects.values_list("name")))


def test_bilateral_multi_value():
    # Port of custom_lookups/tests.py::BilateralTransformTests.test_bilateral_multi_value
    with _register_lookup(models.CharField, UpperBilateralTransform):
        Author.objects.bulk_create(
            [Author(name="Foo", alias="f"), Author(name="Bar", alias="b"), Author(name="Ray", alias="r")]
        )
        with pytest.raises(
            UnsupportedTranslation, match="Unsupported Func 'UpperBilateralTransform'"
        ):
            _author_names(Author.objects.filter(name__upper__in=["foo", "bar", "doe"]))


def test_div3_bilateral_extract():
    # Port of custom_lookups/tests.py::BilateralTransformTests.test_div3_bilateral_extract
    with _register_lookup(models.IntegerField, Div3BilateralTransform):
        Author.objects.bulk_create(
            [
                Author(name="a1", alias="a1", age=1),
                Author(name="a2", alias="a2", age=2),
                Author(name="a3", alias="a3", age=3),
                Author(name="a4", alias="a4", age=4),
            ]
        )
        with pytest.raises(
            UnsupportedTranslation, match="Unsupported Func 'Div3BilateralTransform'"
        ):
            list(Author.objects.filter(age__div3=2).order_by("name"))


def test_bilateral_order():
    # Port of custom_lookups/tests.py::BilateralTransformTests.test_bilateral_order
    with _register_lookup(models.IntegerField, Mult3BilateralTransform):
        with _register_lookup(models.IntegerField, Div3BilateralTransform):
            Author.objects.bulk_create(
                [
                    Author(name="a1", alias="a1", age=1),
                    Author(name="a2", alias="a2", age=2),
                    Author(name="a3", alias="a3", age=3),
                    Author(name="a4", alias="a4", age=4),
                ]
            )
            with pytest.raises(
                UnsupportedTranslation,
                match="Unsupported Func 'Mult3BilateralTransform'|Unsupported Func 'Div3BilateralTransform'",
            ):
                list(Author.objects.filter(age__mult3__div3=42).order_by("name"))


def test_transform_order_by():
    # Port of custom_lookups/tests.py::BilateralTransformTests.test_transform_order_by
    with _register_lookup(models.IntegerField, LastDigitTransform):
        Author.objects.bulk_create(
            [
                Author(name="a1", alias="a1", age=11),
                Author(name="a2", alias="a2", age=23),
                Author(name="a3", alias="a3", age=32),
                Author(name="a4", alias="a4", age=40),
            ]
        )
        with pytest.raises(
            UnsupportedTranslation, match="Joined/transformed order_by is not supported"
        ):
            list(Author.objects.order_by("age__lastdigit"))


def test_bilateral_fexpr():
    # Port of custom_lookups/tests.py::BilateralTransformTests.test_bilateral_fexpr
    with _register_lookup(models.IntegerField, Mult3BilateralTransform):
        Author.objects.bulk_create(
            [
                Author(name="a1", alias="a1", age=1, average_rating=3.2),
                Author(name="a2", alias="a2", age=2, average_rating=0.5),
                Author(name="a3", alias="a3", age=3, average_rating=1.5),
                Author(name="a4", alias="a4", age=4),
            ]
        )
        with pytest.raises(
            UnsupportedTranslation, match="Unsupported Func 'Mult3BilateralTransform'"
        ):
            list(Author.objects.filter(age__mult3=models.F("age")).order_by("name"))


def test_year_lte():
    # Port of custom_lookups/tests.py::YearLteTests.test_year_lte
    _seed_year_authors()
    with _register_lookup(models.DateField, YearTransform):
        with pytest.raises(UnsupportedTranslation, match="Unsupported Func 'YearTransform'"):
            list(Author.objects.filter(birthdate__testyear__lte=2012).order_by("name"))


def test_year_lte_fexpr():
    # Port of custom_lookups/tests.py::YearLteTests.test_year_lte_fexpr
    _seed_year_authors(with_fexpr_ages=True)
    with _register_lookup(models.DateField, YearTransform):
        with pytest.raises(UnsupportedTranslation, match="Unsupported Func 'YearTransform'"):
            list(
                Author.objects.filter(birthdate__testyear__lte=models.F("age")).order_by(
                    "name"
                )
            )


def test_year_lte_sql():
    # Port of custom_lookups/tests.py::YearLteTests.test_year_lte_sql
    _seed_year_authors()
    with _register_lookup(models.DateField, YearTransform):
        with pytest.raises(UnsupportedTranslation, match="Unsupported Func 'YearTransform'"):
            str(Author.objects.filter(birthdate__testyear__lte=2011).query)


def test_postgres_year_exact():
    # Port of custom_lookups/tests.py::YearLteTests.test_postgres_year_exact
    _seed_year_authors()
    with _register_lookup(models.DateField, YearTransform):
        with pytest.raises(UnsupportedTranslation, match="Unsupported Func 'YearTransform'"):
            str(Author.objects.filter(birthdate__testyear=2011).query)
