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
