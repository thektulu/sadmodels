import importlib
from pathlib import Path

import sadmodels.extracted.django as django
from sadmodels.extracted.django.namespaces import namespaces
from sadmodels.extracted.django.conf import settings
from sadmodels.extracted.django.db.migrations import Migration
from sadmodels.extracted.django.db.migrations.graph import MigrationGraph
from sadmodels.extracted.django.db.migrations.loader import MigrationLoader


def _ensure_django_ready():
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


def test_migration_graph_forward_and_backward_plans():
    graph = MigrationGraph()

    m1 = Migration("0001_initial", "books")
    m2 = Migration("0002_author", "books")
    m3 = Migration("0003_index", "books")

    n1 = ("books", "0001_initial")
    n2 = ("books", "0002_author")
    n3 = ("books", "0003_index")

    graph.add_node(n1, m1)
    graph.add_node(n2, m2)
    graph.add_node(n3, m3)

    graph.add_dependency(m2, n2, n1)
    graph.add_dependency(m3, n3, n2)

    assert graph.root_nodes("books") == [n1]
    assert graph.leaf_nodes("books") == [n3]
    assert graph.forwards_plan(n3) == [n1, n2, n3]
    assert graph.backwards_plan(n1) == [n3, n2, n1]


def test_migration_loader_discovers_disk_migrations(tmp_path, monkeypatch):
    _ensure_django_ready()

    namespace_name = "migration_loader_namespace"
    namespace_dir = tmp_path / namespace_name
    migrations_dir = namespace_dir / "migrations"
    migrations_dir.mkdir(parents=True)

    (namespace_dir / "__init__.py").write_text("", encoding="utf-8")
    (migrations_dir / "__init__.py").write_text("", encoding="utf-8")
    (migrations_dir / "0001_initial.py").write_text(
        (
            "from sadmodels.extracted.django.db import migrations\n\n"
            "class Migration(migrations.Migration):\n"
            "    initial = True\n"
            "    dependencies = []\n"
            "    operations = []\n"
        ),
        encoding="utf-8",
    )
    (migrations_dir / "0002_extra.py").write_text(
        (
            "from sadmodels.extracted.django.db import migrations\n\n"
            "class Migration(migrations.Migration):\n"
            "    dependencies = [('migration_loader_namespace', '0001_initial')]\n"
            "    operations = []\n"
        ),
        encoding="utf-8",
    )

    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()

    namespaces.set_installed_namespaces([namespace_name])
    try:
        loader = MigrationLoader(connection=None, load=True)
        first = (namespace_name, "0001_initial")
        second = (namespace_name, "0002_extra")

        assert first in loader.disk_migrations
        assert second in loader.disk_migrations
        assert loader.graph.root_nodes(namespace_name) == [first]
        assert loader.graph.leaf_nodes(namespace_name) == [second]
        assert loader.graph.forwards_plan(second) == [first, second]
    finally:
        namespaces.unset_installed_namespaces()
