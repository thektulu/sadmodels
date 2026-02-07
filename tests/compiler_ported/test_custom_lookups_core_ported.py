from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import date

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models.functions import ExtractYear


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_custom_lookups_core_ported": NamespaceConfig()},
    )


_configure_runtime()


class Author(models.Model):
    name = models.CharField(max_length=20)
    age = models.IntegerField(null=True)
    birthdate = models.DateField(null=True)

    class Meta:
        namespace = "sadmodels_custom_lookups_core_ported"


class Article(models.Model):
    author = models.ForeignKey(Author, on_delete=models.CASCADE)

    class Meta:
        namespace = "sadmodels_custom_lookups_core_ported"


class Div3Lookup(models.Lookup):
    lookup_name = "div3"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = self.process_lhs(compiler, connection)
        rhs, rhs_params = self.process_rhs(compiler, connection)
        params = (*lhs_params, *rhs_params)
        return "(%s) %% 3 = %s" % (lhs, rhs), params


class Div3Transform(models.Transform):
    lookup_name = "div3"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = compiler.compile(self.lhs)
        return "(%s) %% 3" % lhs, lhs_params


class YearTransform(ExtractYear):
    lookup_name = "testyear"


class Exactly(models.lookups.Exact):
    lookup_name = "exactly"

    def get_rhs_op(self, connection, rhs):
        return connection.operators["exact"] % rhs


@contextmanager
def _register_lookup(target, lookup, lookup_name=None):
    target.register_lookup(lookup, lookup_name)
    try:
        yield
    finally:
        target._unregister_lookup(lookup, lookup_name)


@contextmanager
def _register_lookups(registrations):
    with ExitStack() as stack:
        for target, lookup, lookup_name in registrations:
            stack.enter_context(_register_lookup(target, lookup, lookup_name))
        yield


def _names(qs):
    return list(qs.values_list("name", flat=True))


def _sorted_names(qs):
    return list(qs.order_by("name").values_list("name", flat=True))


def _ages(qs):
    return list(qs.order_by("age").values_list("age", flat=True))


def _create_author_rows():
    a1 = Author.objects.create(name="a1", age=1)
    a2 = Author.objects.create(name="a2", age=2)
    a3 = Author.objects.create(name="a3", age=3)
    a4 = Author.objects.create(name="a4", age=4)
    return a1, a2, a3, a4


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Author)
        schema_editor.create_model(Article)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Article)
        schema_editor.delete_model(Author)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Article._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")


def test_custom_name_lookup():
    a1 = Author.objects.create(name="a1", birthdate=date(1981, 2, 16))
    Author.objects.create(name="a2", birthdate=date(2012, 2, 29))
    with _register_lookups(
        [
            (models.DateField, YearTransform, None),
            (models.DateField, YearTransform, "justtheyear"),
            (YearTransform, Exactly, None),
            (YearTransform, Exactly, "isactually"),
        ]
    ):
        qs1 = Author.objects.filter(birthdate__testyear__exactly=1981)
        qs2 = Author.objects.filter(birthdate__justtheyear__isactually=1981)
        with pytest.raises(UnsupportedTranslation, match="Extract lookup 'testyear'"):
            list(qs1)
        with pytest.raises(UnsupportedTranslation, match="Extract lookup 'testyear'"):
            list(qs2)


def test_basic_lookup():
    a1, a2, a3, a4 = _create_author_rows()
    with _register_lookup(models.IntegerField, Div3Lookup):
        with pytest.raises(UnsupportedTranslation, match="Lookup 'div3' is not supported"):
            list(Author.objects.filter(age__div3=0))


def test_div3_extract():
    _create_author_rows()
    with _register_lookup(models.IntegerField, Div3Transform):
        with pytest.raises(
            UnsupportedTranslation, match="Unsupported Func 'Div3Transform'"
        ):
            list(Author.objects.filter(age__div3=2))


def test_foreignobject_lookup_registration():
    field = Article._meta.get_field("author")
    with _register_lookup(models.ForeignObject, Exactly):
        assert field.get_lookup("exactly") is Exactly
    with _register_lookup(models.Field, Exactly):
        assert field.get_lookup("exactly") is None


def test_lookups_caching():
    field = Article._meta.get_field("author")
    field.get_class_lookups.cache_clear()
    assert "exactly" not in field.get_lookups()
    with _register_lookup(models.ForeignObject, Exactly):
        assert "exactly" in field.get_lookups()
    assert "exactly" not in field.get_lookups()
