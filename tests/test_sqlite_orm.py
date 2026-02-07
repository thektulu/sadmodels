import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models


configure(
    databases={
        "default": {
            "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    },
    namespaces={"sadmodels_tests": NamespaceConfig()},
)


class Author(models.Model):
    name = models.CharField(max_length=120)

    class Meta:
        namespace = "sadmodels_tests"


class Book(models.Model):
    author = models.ForeignKey(Author, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    pages = models.IntegerField(default=0)

    class Meta:
        namespace = "sadmodels_tests"


@pytest.fixture(scope="module", autouse=True)
def runtime():
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_tests": NamespaceConfig()},
    )


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Author)
        schema_editor.create_model(Book)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Book)
        schema_editor.delete_model(Author)


@pytest.fixture(autouse=True)
def clean_tables():
    Book.objects.all().delete()
    Author.objects.all().delete()


def test_crud_roundtrip():
    author = Author.objects.create(name="Frank Herbert")
    book = Book.objects.create(author=author, title="Dune", pages=412)

    assert Book.objects.count() == 1
    assert Book.objects.get(pk=book.pk).title == "Dune"

    Book.objects.filter(pk=book.pk).update(pages=500)
    assert Book.objects.get(pk=book.pk).pages == 500

    Book.objects.filter(pk=book.pk).delete()
    assert Book.objects.count() == 0


def test_relation_filter_and_ordering():
    frank = Author.objects.create(name="Frank Herbert")
    ursula = Author.objects.create(name="Ursula K. Le Guin")
    Book.objects.create(author=frank, title="Dune", pages=412)
    Book.objects.create(author=ursula, title="A Wizard of Earthsea", pages=205)
    Book.objects.create(author=ursula, title="The Left Hand of Darkness", pages=304)

    titles = list(
        Book.objects.filter(author__name="Ursula K. Le Guin")
        .order_by("-pages")
        .values_list("title", flat=True)
    )
    assert titles == ["The Left Hand of Darkness", "A Wizard of Earthsea"]
