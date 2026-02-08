from __future__ import annotations

import datetime

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.db.backends.sqlalchemy.errors import UnsupportedTranslation
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_slicing_tofield_ported": NamespaceConfig()},
    )


_configure_runtime()


class Article(models.Model):
    name = models.CharField(max_length=20)
    created = models.DateField()

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class Number(models.Model):
    num = models.IntegerField()
    other_num = models.IntegerField(null=True)
    another_num = models.IntegerField(null=True)

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class Food(models.Model):
    name = models.CharField(max_length=20, unique=True)

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class Eaten(models.Model):
    food = models.ForeignKey(Food, models.SET_NULL, to_field="name", null=True)
    meal = models.CharField(max_length=20)

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class Node(models.Model):
    num = models.IntegerField(unique=True)
    parent = models.ForeignKey("self", models.SET_NULL, to_field="num", null=True)

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class ExtraInfo(models.Model):
    info = models.CharField(max_length=100, default="")

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class Author(models.Model):
    num = models.IntegerField(unique=True)
    extra = models.ForeignKey(ExtraInfo, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class Report(models.Model):
    creator = models.ForeignKey(Author, models.SET_NULL, to_field="num", null=True)

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


class ReportComment(models.Model):
    report = models.ForeignKey(Report, models.CASCADE)

    class Meta:
        namespace = "sadmodels_queries_slicing_tofield_ported"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Article)
        schema_editor.create_model(Number)
        schema_editor.create_model(Food)
        schema_editor.create_model(Eaten)
        schema_editor.create_model(Node)
        schema_editor.create_model(ExtraInfo)
        schema_editor.create_model(Author)
        schema_editor.create_model(Report)
        schema_editor.create_model(ReportComment)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(ReportComment)
        schema_editor.delete_model(Report)
        schema_editor.delete_model(Author)
        schema_editor.delete_model(ExtraInfo)
        schema_editor.delete_model(Node)
        schema_editor.delete_model(Eaten)
        schema_editor.delete_model(Food)
        schema_editor.delete_model(Number)
        schema_editor.delete_model(Article)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(ReportComment._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Report._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Author._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(ExtraInfo._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Node._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Eaten._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Food._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Number._meta.db_table)}")
        cursor.execute(f"DELETE FROM {qn(Article._meta.db_table)}")


@pytest.fixture
def seeded_articles():
    some_date = datetime.date(2014, 5, 16)
    return [
        Article.objects.create(name=f"Article {i}", created=some_date)
        for i in range(1, 8)
    ]


def _ordered_articles():
    return Article.objects.order_by("name")


def test_can_get_items_using_index_and_slice_notation(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_can_get_items_using_index_and_slice_notation
    assert _ordered_articles()[0].name == "Article 1"
    assert list(_ordered_articles()[1:3]) == [seeded_articles[1], seeded_articles[2]]


def test_slicing_with_steps_can_be_used(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_with_steps_can_be_used
    assert list(_ordered_articles()[::2]) == [
        seeded_articles[0],
        seeded_articles[2],
        seeded_articles[4],
        seeded_articles[6],
    ]


def test_slicing_without_step_is_lazy(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_without_step_is_lazy
    sliced = _ordered_articles()[0:5]
    assert isinstance(sliced, models.QuerySet)
    assert sliced._result_cache is None


def test_slicing_with_step_is_not_lazy(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_with_tests_is_not_lazy
    stepped = _ordered_articles()[0:5:3]
    assert isinstance(stepped, list)
    assert stepped == [seeded_articles[0], seeded_articles[3]]


def test_slicing_can_slice_again_after_slicing(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_can_slice_again_after_slicing
    assert list(_ordered_articles()[0:5][0:2]) == [seeded_articles[0], seeded_articles[1]]
    assert list(_ordered_articles()[0:5][4:]) == [seeded_articles[4]]
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(_ordered_articles()[0:5][5:])
    assert list(_ordered_articles()[2:][0:2]) == [seeded_articles[2], seeded_articles[3]]
    assert list(_ordered_articles()[2:][:2]) == [seeded_articles[2], seeded_articles[3]]
    assert list(_ordered_articles()[2:][2:3]) == [seeded_articles[4]]
    assert list(_ordered_articles()[5:]) == [seeded_articles[5], seeded_articles[6]]


def test_slicing_cannot_filter_queryset_once_sliced(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_cannot_filter_queryset_once_sliced
    with pytest.raises(TypeError, match="Cannot filter a query once a slice has been taken"):
        Article.objects.all()[0:5].filter(id=1)


def test_slicing_cannot_reorder_queryset_once_sliced(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_cannot_reorder_queryset_once_sliced
    with pytest.raises(TypeError, match="Cannot reorder a query once a slice has been taken"):
        Article.objects.all()[0:5].order_by("id")


def test_slicing_cannot_combine_queries_once_sliced(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_cannot_combine_queries_once_sliced
    with pytest.raises(TypeError, match="Cannot combine queries once a slice has been taken"):
        Article.objects.all()[0:1] & Article.objects.all()[4:5]


def test_slicing_negative_indexing_not_supported_for_single_element(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_negative_indexing_not_supported_for_single_element
    with pytest.raises(ValueError, match="Negative indexing is not supported"):
        Article.objects.all()[-1]


def test_slicing_negative_indexing_not_supported_for_range(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_slicing_negative_indexing_not_supported_for_range
    with pytest.raises(ValueError, match="Negative indexing is not supported"):
        Article.objects.all()[0:-5]
    with pytest.raises(ValueError, match="Negative indexing is not supported"):
        Article.objects.all()[-1:]


def test_invalid_index(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_invalid_index
    with pytest.raises(TypeError, match="indices must be integers or slices"):
        Article.objects.all()["foo"]


def test_can_get_number_of_items_in_queryset_using_standard_len(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_can_get_number_of_items_in_queryset_using_standard_len
    assert len(Article.objects.filter(name__exact="Article 1")) == 1


def test_can_combine_queries_using_and_and_or_operators(seeded_articles):
    # Port of queries/tests.py::QuerySetSupportsPythonIdioms.test_can_combine_queries_using_and_and_or_operators
    s1 = Article.objects.filter(name__exact="Article 1")
    s2 = Article.objects.filter(name__exact="Article 2")
    assert list((s1 | s2).order_by("name")) == [seeded_articles[0], seeded_articles[1]]
    assert list(s1 & s2) == []


def test_tickets_7698_10202():
    # Port of queries/tests.py::WeirdQuerysetSlicingTests.test_tickets_7698_10202
    Article.objects.create(name="one", created=datetime.date.today())
    Article.objects.create(name="two", created=datetime.date.today())
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Article.objects.all()[0:0])
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Article.objects.all()[0:0][:10])
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        Article.objects.all()[:0].count()
    with pytest.raises(TypeError, match="Cannot change a query once a slice has been taken"):
        Article.objects.all()[:0].latest("created")


def test_empty_resultset_sql():
    # Port of queries/tests.py::WeirdQuerysetSlicingTests.test_empty_resultset_sql
    Number.objects.create(num=1)
    Number.objects.create(num=2)
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Number.objects.all()[1:1])


def test_empty_sliced_subquery():
    # Port of queries/tests.py::WeirdQuerysetSlicingTests.test_empty_sliced_subquery
    food = Food.objects.create(name="spam")
    Eaten.objects.create(meal="spam with eggs", food=food)
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        Eaten.objects.filter(food__in=Food.objects.all()[0:0]).count()


def test_empty_sliced_subquery_exclude():
    # Port of queries/tests.py::WeirdQuerysetSlicingTests.test_empty_sliced_subquery_exclude
    food = Food.objects.create(name="spam")
    Eaten.objects.create(meal="spam with eggs", food=food)
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        Eaten.objects.exclude(food__in=Food.objects.all()[0:0]).count()


def test_zero_length_values_slicing():
    # Port of queries/tests.py::WeirdQuerysetSlicingTests.test_zero_length_values_slicing
    n = 42
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Article.objects.values()[n:n])
    with pytest.raises(UnsupportedTranslation, match="Where child is not a lookup"):
        list(Article.objects.values_list()[n:n])


def test_in_query():
    # Port of queries/tests.py::ToFieldTests.test_in_query
    apple = Food.objects.create(name="apple")
    pear = Food.objects.create(name="pear")
    lunch = Eaten.objects.create(food=apple, meal="lunch")
    dinner = Eaten.objects.create(food=pear, meal="dinner")
    assert set(Eaten.objects.filter(food__in=[apple, pear])) == {lunch, dinner}


def test_in_subquery():
    # Port of queries/tests.py::ToFieldTests.test_in_subquery
    apple = Food.objects.create(name="apple")
    lunch = Eaten.objects.create(food=apple, meal="lunch")
    assert set(Eaten.objects.filter(food__in=Food.objects.filter(name="apple"))) == {lunch}
    assert (
        set(Eaten.objects.filter(food__in=Food.objects.filter(name="apple").values("eaten__meal")))
        == set()
    )
    assert set(Food.objects.filter(eaten__in=Eaten.objects.filter(meal="lunch"))) == {apple}


def test_nested_in_subquery():
    # Port of queries/tests.py::ToFieldTests.test_nested_in_subquery
    extra = ExtraInfo.objects.create()
    author = Author.objects.create(num=42, extra=extra)
    report = Report.objects.create(creator=author)
    comment = ReportComment.objects.create(report=report)
    comments = ReportComment.objects.filter(
        report__in=Report.objects.filter(creator__in=extra.author_set.all())
    )
    assert list(comments) == [comment]


def test_reverse_in():
    # Port of queries/tests.py::ToFieldTests.test_reverse_in
    apple = Food.objects.create(name="apple")
    pear = Food.objects.create(name="pear")
    lunch_apple = Eaten.objects.create(food=apple, meal="lunch")
    lunch_pear = Eaten.objects.create(food=pear, meal="dinner")
    assert set(Food.objects.filter(eaten__in=[lunch_apple, lunch_pear])) == {apple, pear}


def test_single_object():
    # Port of queries/tests.py::ToFieldTests.test_single_object
    apple = Food.objects.create(name="apple")
    lunch = Eaten.objects.create(food=apple, meal="lunch")
    dinner = Eaten.objects.create(food=apple, meal="dinner")
    assert set(Eaten.objects.filter(food=apple)) == {lunch, dinner}


def test_single_object_reverse():
    # Port of queries/tests.py::ToFieldTests.test_single_object_reverse
    apple = Food.objects.create(name="apple")
    lunch = Eaten.objects.create(food=apple, meal="lunch")
    assert set(Food.objects.filter(eaten=lunch)) == {apple}


def test_recursive_fk():
    # Port of queries/tests.py::ToFieldTests.test_recursive_fk
    node1 = Node.objects.create(num=42)
    node2 = Node.objects.create(num=1, parent=node1)
    assert list(Node.objects.filter(parent=node1)) == [node2]


def test_recursive_fk_reverse():
    # Port of queries/tests.py::ToFieldTests.test_recursive_fk_reverse
    node1 = Node.objects.create(num=42)
    node2 = Node.objects.create(num=1, parent=node1)
    assert list(Node.objects.filter(node=node2)) == [node1]
