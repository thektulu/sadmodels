# sadmodels Agent Guide

## Goal
Fork Django ORM code as fast as possible into this repository and evolve it independently.

## Fork Strategy (Sharp Cuts)
- Prefer wholesale copy over selective extraction.
- Do not design compatibility layers or adapter layers.
- Do not preserve Django integration boundaries unless strictly required to run.
- Make direct edits in forked code and cut unwanted features aggressively.

## Project Layout
- `django-main/`: local upstream source used only as copy input.
- `src/sadmodels/extracted/django/`: hard-forked Django code, primary implementation tree.
- `src/sadmodels/core/`: optional project-owned modules (only if needed later).
- `tools/`: scripts for bulk copy and bulk import rewriting.

## Execution Rules
- Do not import from `django-main/` at runtime.
- Start by copying `django-main/django/db/models/` wholesale.
- Rewrite imports in bulk from `django.*` to local fork paths.
- If missing dependencies appear, copy them from `django-main/django/...` directly.
- Resolve breakages by pulling more code, not by adding abstraction layers.
- Use hard removals or `NotImplementedError` for intentionally dropped features.
- Optimize for speed of fork completion over cleanliness of architecture.

## Iteration Loop
- Copy a large chunk.
- Bulk-rewrite imports.
- Run smoke imports/tests.
- Pull missing dependencies.
- Repeat until the required model stack runs.

## Quick Commands
- `uv sync`
- `uv run python -m sadmodels`
