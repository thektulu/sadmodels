# sadmodels

`sadmodels` is a Python library project initialized with `uv`.

Purpose:
- Build a models layer inspired by Django ORM internals.
- Keep the runtime independent from Django itself.
- Extract only required code from local `django-main/` source, then adapt it in this project.

## Layout
- `src/sadmodels/core/`: independent library logic and stable API surface.
- `src/sadmodels/extracted/django/`: code extracted from `django-main`, organized by Django module path.
- `tools/`: extraction and maintenance scripts.

## Getting Started
```bash
uv sync
uv run python -m sadmodels
```

## Example
Run a complete SQLite read/write demo:

```bash
uv run python examples/sqlite_read_write.py
```

Run a recursive-tree `subjoin()` demo with depth annotation and filtering:

```bash
uv run python examples/subjoin_tree.py
```

## Runtime Bootstrap
Use `sadmodels.configure(...)` as the explicit bootstrap entrypoint.

```python
from sadmodels import NamespaceConfig, configure

sad = configure(
    databases={
        "default": {
            "ENGINE": "sadmodels.extracted.django.db.backends.sqlite3",
            "NAME": ":memory:",
        }
    },
    namespaces={"core": NamespaceConfig()},
    default_migrations="project_migrations",
)

sad.activate()
```

Namespace names are strict identifiers (no dots).

## License
This project is distributed under the BSD 3-Clause license. See `LICENSE`.

This repository contains extracted and modified code from Django. Attribution:
- `AUTHORS.django`
- `THIRD_PARTY_NOTICES.md`
