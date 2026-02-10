from __future__ import annotations

import pytest
from sqlalchemy import literal, select

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_subjoin_tests": NamespaceConfig()},
    )


_configure_runtime()


class Node(models.Model):
    name = models.CharField(max_length=64)
    parent = models.ForeignKey(
        "self", models.CASCADE, null=True, blank=True, related_name="children"
    )

    class Meta:
        namespace = "sadmodels_subjoin_tests"


@pytest.fixture(scope="module", autouse=True)
def schema():
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Node)
    yield
    with connection.schema_editor() as schema_editor:
        schema_editor.delete_model(Node)


@pytest.fixture(autouse=True)
def clean_tables():
    qn = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {qn(Node._meta.db_table)}")


@pytest.fixture
def seeded_nodes():
    root = Node.objects.create(name="root")
    child_a = Node.objects.create(name="child_a", parent=root)
    grandchild = Node.objects.create(name="grandchild", parent=child_a)
    orphan = Node.objects.create(name="orphan")
    return {
        "root": root,
        "child_a": child_a,
        "grandchild": grandchild,
        "orphan": orphan,
    }


def _recursive_tree_from(root_id: int):
    node = Node.sa.t
    base = select(node.c.id.label("id"), literal(0).label("depth")).where(
        node.c.id == root_id
    )
    tree = base.cte(name="tree", recursive=True)
    tree = tree.union_all(
        select(node.c.id, (tree.c.depth + 1).label("depth")).where(
            node.c.parent_id == tree.c.id
        )
    )
    return tree


def test_manager_subjoin_recursive_inner(seeded_nodes):
    tree = _recursive_tree_from(seeded_nodes["root"].pk)
    qs = Node.objects.subjoin(
        tree,
        on={"id": "id"},
        how="inner",
        annotate={"depth": ("depth", models.IntegerField())},
    )
    assert qs.query._sad_subjoins[0]["alias"] == "sj1"
    rows = list(
        qs
        .order_by("id")
        .values_list("name", "depth")
    )
    assert rows == [("root", 0), ("child_a", 1), ("grandchild", 2)]


def test_queryset_subjoin_recursive_left_keeps_unmatched(seeded_nodes):
    tree = _recursive_tree_from(seeded_nodes["root"].pk)
    rows = list(
        Node.objects.filter(name__contains="o")
        .subjoin(
            tree,
            alias="tree",
            on={"id": "id"},
            how="left",
            annotate={"depth": ("depth", models.IntegerField())},
        )
        .order_by("id")
        .values_list("name", "depth")
    )
    assert rows == [("root", 0), ("orphan", None)]
