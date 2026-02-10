from __future__ import annotations

from pathlib import Path

from sqlalchemy import literal, select

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.db import connection, models

DB_PATH = Path(__file__).resolve().with_name("subjoin_demo.sqlite3")
if DB_PATH.exists():
    DB_PATH.unlink()

configure(
    databases={
        "default": {
            "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
            "NAME": str(DB_PATH),
        }
    },
    namespaces={"example_subjoin": NamespaceConfig()},
).activate()


class NodeQuerySet(models.QuerySet):
    def descendants_of(self, root):
        root_id = root.pk if hasattr(root, "pk") else int(root)
        node = self.model.sa.t

        base = select(
            node.c.id.label("id"),
            literal(1).label("depth"),
        ).where(node.c.parent_id == root_id)

        tree = base.cte(name="tree", recursive=True)
        rel = self.model.sa.table(alias="rel")
        tree = tree.union_all(
            select(
                rel.c.id,
                (tree.c.depth + 1).label("depth"),
            ).where(rel.c.parent_id == tree.c.id)
        )

        return self.subjoin(
            tree,
            on={"id": "id"},
            how="inner",
            annotate={"depth": ("depth", models.IntegerField())},
        )


class Node(models.Model, namespace="example_subjoin"):
    name = models.CharField(max_length=80)
    parent = models.ForeignKey("self", models.CASCADE, null=True, blank=True)

    objects = models.Manager.from_queryset(NodeQuerySet)()


def create_schema() -> None:
    with connection.schema_editor() as schema_editor:
        schema_editor.create_model(Node)


def seed_data():
    root = Node.objects.create(name="root")
    n1 = Node.objects.create(name="n1", parent=root)
    n2 = Node.objects.create(name="n2", parent=n1)
    n3 = Node.objects.create(name="n3", parent=n2)
    Node.objects.create(name="n4", parent=n3)
    Node.objects.create(name="other_root")
    return root


def main() -> None:
    create_schema()
    root = seed_data()

    all_desc = list(
        Node.objects.descendants_of(root)
        .order_by("depth", "id")
        .values_list("name", "depth")
    )
    print("All descendants with depth:")
    for name, depth in all_desc:
        print(f"  - {name}: depth={depth}")

    depth_1_2_3 = list(
        Node.objects.descendants_of(root)
        .filter(depth__in=[1, 2, 3])
        .order_by("depth", "id")
        .values_list("name", "depth")
    )
    print("\nFiltered with plain ORM .filter(depth__in=[1,2,3]):")
    for name, depth in depth_1_2_3:
        print(f"  - {name}: depth={depth}")

    print(f"\nSQLite file written to: {DB_PATH}")


if __name__ == "__main__":
    main()
