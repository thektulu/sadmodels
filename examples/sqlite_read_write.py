from __future__ import annotations

from pathlib import Path

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models

DB_PATH = Path(__file__).resolve().with_name("demo.sqlite3")
if DB_PATH.exists():
    DB_PATH.unlink()

configure(
    databases={
        "default": {
            "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
            "NAME": str(DB_PATH),
        }
    },
    namespaces={"example_sqlite": NamespaceConfig()},
).activate()


class Author(models.Model, namespace="example_sqlite"):
    name = models.CharField(max_length=120)


class Book(models.Model, namespace="example_sqlite"):
    title = models.CharField(max_length=200)
    pages = models.IntegerField()
    author = models.ForeignKey(Author, models.CASCADE, related_name="books")


def create_schema() -> None:
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Author)
        schema_editor.create_model(Book)


def seed_data() -> None:
    alice = Author.objects.create(name="Alice")
    bob = Author.objects.create(name="Bob")
    Book.objects.create(title="Graph Notes", pages=210, author=alice)
    Book.objects.create(title="Small SQL", pages=120, author=alice)
    Book.objects.create(title="Recursive Fun", pages=340, author=bob)


def read_and_write_examples() -> None:
    print("All books:")
    for title, author_name, pages in Book.objects.order_by("title").values_list(
        "title", "author__name", "pages"
    ):
        print(f"  - {title} by {author_name} ({pages} pages)")

    print("\nBooks with >= 200 pages:")
    for title in Book.objects.filter(pages__gte=200).order_by("title").values_list(
        "title", flat=True
    ):
        print(f"  - {title}")

    Book.objects.filter(title="Small SQL").update(pages=150)
    updated = Book.objects.get(title="Small SQL")
    print("\nUpdated one row:")
    print(f"  - {updated.title} now has {updated.pages} pages")


def main() -> None:
    create_schema()
    seed_data()
    read_and_write_examples()
    print(f"\nSQLite file written to: {DB_PATH}")


if __name__ == "__main__":
    main()
