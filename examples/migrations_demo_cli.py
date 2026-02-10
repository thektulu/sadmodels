from __future__ import annotations

import argparse
from pathlib import Path

from sadmodels import auto, configure
from sadmodels.extracted.django.db import connection
from sadmodels.extracted.django.db.migrations.autodetector import MigrationAutodetector
from sadmodels.extracted.django.db.migrations.executor import MigrationExecutor
from sadmodels.extracted.django.db.migrations.questioner import MigrationQuestioner
from sadmodels.extracted.django.db.migrations.state import ProjectState
from sadmodels.extracted.django.db.migrations.writer import MigrationWriter
from sadmodels.extracted.django.namespaces.registry import namespaces as global_apps

NAMESPACE = "migdemo"
DEFAULT_DB_PATH = Path(__file__).resolve().with_name("migrations_demo.sqlite3")


def bootstrap_runtime(db_path: Path):
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": str(db_path),
            }
        },
        namespaces={
            **auto("migrations_demo.migdemo"),
        },
    ).activate().legacy_registry()
    from migrations_demo.migdemo import Entry

    return Entry


def detect_namespace_model_changes(namespace: str):
    executor = MigrationExecutor(connection)
    from_state = executor.loader.project_state()
    to_state = ProjectState.from_namespaces(global_apps)
    autodetector = MigrationAutodetector(
        from_state,
        to_state,
        questioner=MigrationQuestioner(specified_namespaces={namespace}),
    )
    changes = autodetector.changes(
        graph=executor.loader.graph,
        trim_to_namespaces={namespace},
    )
    return changes.get(namespace, [])


def cmd_add(args, Entry):
    pending_model_changes = detect_namespace_model_changes(NAMESPACE)
    if pending_model_changes:
        print("Refusing to add entry: pending model changes detected.")
        print("Run 'makemigrations' and then 'migrate' first.")
        for migration in pending_model_changes:
            print(f"  - pending migration: {migration.name}")
        return 2

    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes(NAMESPACE)
    plan = executor.migration_plan(targets)
    if plan:
        print("Refusing to add entry: unapplied migrations detected.")
        print("Run 'migrate' first.")
        for migration, backwards in plan:
            if backwards:
                continue
            if migration.namespace != NAMESPACE:
                continue
            print(f"  - unapplied: {migration.namespace}.{migration.name}")
        return 3

    entry = Entry.objects.create(
        title=args.title,
        done=args.done,
        priority=args.priority,
    )
    print(f"Added entry id={entry.id}")
    return 0


def cmd_list(_args, Entry):
    rows = list(
        Entry.objects.order_by("id").values_list("id", "title", "done", "priority")
    )
    if not rows:
        print("No entries.")
        return 0
    for row_id, title, done, priority in rows:
        print(f"{row_id}: title={title!r} done={done} priority={priority}")
    return 0


def cmd_makemigrations(_args, _Entry):
    changes = detect_namespace_model_changes(NAMESPACE)
    if not changes:
        print("No model changes detected.")
        return 0
    written_paths = []
    for migration in changes:
        writer = MigrationWriter(migration)
        with open(writer.path, "w", encoding="utf-8") as migration_file:
            migration_file.write(writer.as_string())
        written_paths.append(writer.path)
    print("Wrote migration files:")
    for path in written_paths:
        print(f"  - {path}")
    return 0


def cmd_migrate(_args, _Entry):
    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes(NAMESPACE)
    plan = executor.migration_plan(targets)
    if not plan:
        print("No unapplied migrations.")
        return 0
    executor.migrate(targets)
    print("Applied migrations.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="migdemo CLI")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH), help="SQLite database path")
    subparsers = parser.add_subparsers(dest="command", required=True)

    add_parser = subparsers.add_parser("add", help="Add an entry")
    add_parser.add_argument("title")
    add_parser.add_argument("--done", action="store_true")
    add_parser.add_argument("--priority", type=int, default=0)

    subparsers.add_parser("list", help="List entries")
    subparsers.add_parser("makemigrations", help="Create migration files from model changes")
    subparsers.add_parser("migrate", help="Apply pending migrations")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    db_path = Path(args.db).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    Entry = bootstrap_runtime(db_path)

    if args.command == "add":
        return cmd_add(args, Entry)
    if args.command == "list":
        return cmd_list(args, Entry)
    if args.command == "makemigrations":
        return cmd_makemigrations(args, Entry)
    if args.command == "migrate":
        return cmd_migrate(args, Entry)
    parser.error(f"Unknown command: {args.command}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
