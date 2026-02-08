from __future__ import annotations

from contextlib import contextmanager

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models
from sadmodels.extracted.django.db.models.fields.related_lookups import RelatedGreaterThan
from sadmodels.extracted.django.db.models.lookups import EndsWith, StartsWith


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_custom_lookups_registration_ported": NamespaceConfig()},
    )


_configure_runtime()


class Author(models.Model):
    name = models.CharField(max_length=20)
    alias = models.CharField(max_length=20)
    age = models.IntegerField(null=True)
    birthdate = models.DateField(null=True)
    average_rating = models.FloatField(null=True)

    class Meta:
        namespace = "sadmodels_custom_lookups_registration_ported"


class Article(models.Model):
    author = models.ForeignKey(Author, on_delete=models.CASCADE)

    class Meta:
        namespace = "sadmodels_custom_lookups_registration_ported"


class Div3Transform(models.Transform):
    lookup_name = "div3"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = compiler.compile(self.lhs)
        return "(%s) %% 3" % lhs, lhs_params


class SQLFuncMixin:
    def as_sql(self, compiler, connection):
        return "%s()" % self.name, []

    @property
    def output_field(self):
        return CustomField()


class SQLFuncLookup(SQLFuncMixin, models.Lookup):
    def __init__(self, name, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = name


class SQLFuncTransform(SQLFuncMixin, models.Transform):
    def __init__(self, name, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = name


class SQLFuncFactory:
    def __init__(self, key, name):
        self.key = key
        self.name = name

    def __call__(self, *args, **kwargs):
        if self.key == "lookupfunc":
            return SQLFuncLookup(self.name, *args, **kwargs)
        return SQLFuncTransform(self.name, *args, **kwargs)


class CustomField(models.TextField):
    def get_lookup(self, lookup_name):
        if lookup_name.startswith("lookupfunc_"):
            key, name = lookup_name.split("_", 1)
            return SQLFuncFactory(key, name)
        return super().get_lookup(lookup_name)

    def get_transform(self, lookup_name):
        if lookup_name.startswith("transformfunc_"):
            key, name = lookup_name.split("_", 1)
            return SQLFuncFactory(key, name)
        return super().get_transform(lookup_name)


class CustomModel(models.Model):
    field = CustomField()

    class Meta:
        namespace = "sadmodels_custom_lookups_registration_ported"


class CustomStartsWith(StartsWith):
    lookup_name = "sw"


class CustomEndsWith(EndsWith):
    lookup_name = "ew"


class RelatedMoreThan(RelatedGreaterThan):
    lookup_name = "rmt"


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
        schema_editor.create_model(Article)
        schema_editor.create_model(CustomModel)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(CustomModel)
        schema_editor.delete_model(Article)
        schema_editor.delete_model(Author)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(CustomModel._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Article._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")


def test_overridden_get_lookup():
    # Port of custom_lookups/tests.py::CustomizedMethodsTests.test_overridden_get_lookup
    q = CustomModel.objects.filter(field__lookupfunc_monkeys=3)
    with pytest.raises(UnsupportedTranslation, match="Lookup None is not supported"):
        str(q.query)


def test_overridden_get_transform():
    # Port of custom_lookups/tests.py::CustomizedMethodsTests.test_overridden_get_transform
    q = CustomModel.objects.filter(field__transformfunc_banana=3)
    with pytest.raises(
        UnsupportedTranslation, match="Unsupported Func 'SQLFuncTransform'"
    ):
        str(q.query)


def test_overridden_get_lookup_chain():
    # Port of custom_lookups/tests.py::CustomizedMethodsTests.test_overridden_get_lookup_chain
    q = CustomModel.objects.filter(field__transformfunc_banana__lookupfunc_elephants=3)
    with pytest.raises(
        UnsupportedTranslation, match="Unsupported Func 'SQLFuncTransform'"
    ):
        str(q.query)


def test_overridden_get_transform_chain():
    # Port of custom_lookups/tests.py::CustomizedMethodsTests.test_overridden_get_transform_chain
    q = CustomModel.objects.filter(field__transformfunc_banana__transformfunc_pear=3)
    with pytest.raises(
        UnsupportedTranslation, match="Unsupported Func 'SQLFuncTransform'"
    ):
        str(q.query)


def test_subquery_usage():
    # Port of custom_lookups/tests.py::SubqueryTransformTests.test_subquery_usage
    with _register_lookup(models.IntegerField, Div3Transform):
        Author.objects.create(name="a1", alias="a1", age=1)
        a2 = Author.objects.create(name="a2", alias="a2", age=2)
        Author.objects.create(name="a3", alias="a3", age=3)
        Author.objects.create(name="a4", alias="a4", age=4)
        qs = Author.objects.order_by("name").filter(
            id__in=Author.objects.filter(age__div3=2)
        )
        with pytest.raises(
            UnsupportedTranslation, match="Unsupported Func 'Div3Transform'"
        ):
            list(qs)


def test_class_lookup():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_class_lookup
    author_name = Author._meta.get_field("name")
    with _register_lookup(models.CharField, CustomStartsWith):
        assert author_name.get_lookup("sw") is CustomStartsWith
    assert author_name.get_lookup("sw") is None


def test_instance_lookup():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_instance_lookup
    author_name = Author._meta.get_field("name")
    author_alias = Author._meta.get_field("alias")
    with _register_lookup(author_name, CustomStartsWith):
        assert author_name.instance_lookups == {"sw": CustomStartsWith}
        assert author_name.get_lookup("sw") is CustomStartsWith
        assert author_alias.get_lookup("sw") is None
    assert author_name.get_lookup("sw") is None
    assert author_name.instance_lookups == {}
    assert author_alias.get_lookup("sw") is None


def test_instance_lookup_override_class_lookups():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_instance_lookup_override_class_lookups
    author_name = Author._meta.get_field("name")
    author_alias = Author._meta.get_field("alias")
    with _register_lookup(models.CharField, CustomStartsWith, lookup_name="st_end"):
        with _register_lookup(author_alias, CustomEndsWith, lookup_name="st_end"):
            assert author_name.get_lookup("st_end") is CustomStartsWith
            assert author_alias.get_lookup("st_end") is CustomEndsWith
        assert author_name.get_lookup("st_end") is CustomStartsWith
        assert author_alias.get_lookup("st_end") is CustomStartsWith
    assert author_name.get_lookup("st_end") is None
    assert author_alias.get_lookup("st_end") is None


def test_instance_lookup_override():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_instance_lookup_override
    author_name = Author._meta.get_field("name")
    with _register_lookup(author_name, CustomStartsWith, lookup_name="st_end"):
        assert author_name.get_lookup("st_end") is CustomStartsWith
        author_name.register_lookup(CustomEndsWith, lookup_name="st_end")
        assert author_name.get_lookup("st_end") is CustomEndsWith
    assert author_name.get_lookup("st_end") is None


def test_lookup_on_transform():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_lookup_on_transform
    transform = Div3Transform
    with _register_lookup(Div3Transform, CustomStartsWith):
        with _register_lookup(Div3Transform, CustomEndsWith):
            assert transform.get_lookups() == {"sw": CustomStartsWith, "ew": CustomEndsWith}
        assert transform.get_lookups() == {"sw": CustomStartsWith}
    assert transform.get_lookups() == {}


def test_transform_on_field():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_transform_on_field
    author_name = Author._meta.get_field("name")
    author_alias = Author._meta.get_field("alias")
    with _register_lookup(models.CharField, Div3Transform):
        assert author_alias.get_transform("div3") is Div3Transform
        assert author_name.get_transform("div3") is Div3Transform
    with _register_lookup(author_alias, Div3Transform):
        assert author_alias.get_transform("div3") is Div3Transform
        assert author_name.get_transform("div3") is None
    assert author_alias.get_transform("div3") is None
    assert author_name.get_transform("div3") is None


def test_related_lookup():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_related_lookup
    article_author = Article._meta.get_field("author")
    with _register_lookup(models.Field, CustomStartsWith):
        assert article_author.get_lookup("sw") is None
    with _register_lookup(models.ForeignKey, RelatedMoreThan):
        assert article_author.get_lookup("rmt") is RelatedMoreThan


def test_instance_related_lookup():
    # Port of custom_lookups/tests.py::RegisterLookupTests.test_instance_related_lookup
    article_author = Article._meta.get_field("author")
    with _register_lookup(article_author, RelatedMoreThan):
        assert article_author.get_lookup("rmt") is RelatedMoreThan
    assert article_author.get_lookup("rmt") is None
