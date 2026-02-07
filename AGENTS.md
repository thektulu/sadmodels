# sadmodels Agent Guide

## Goal
Fork Django ORM code as fast as possible into this repository and evolve it independently.

## Fork Strategy (Sharp Cuts)
- Prefer wholesale copy over selective extraction.
- Do not design compatibility layers or adapter layers.
- Do not preserve Django integration boundaries unless strictly required to run.
- Make direct edits in forked code and cut unwanted features aggressively.
- This is a one-way fork: no upstream sync strategy, no backports, no parity goals.

## Project Layout
- `django-main/`: bootstrap source used only for initial copy/cut work.
- `src/sadmodels/extracted/django/`: hard-forked Django code, primary implementation tree.
- `src/sadmodels/core/`: optional project-owned modules (only if needed later).
- `tools/`: optional local helpers, not for maintaining sync with upstream Django.

## Execution Rules
- Do not import from `django-main/` at runtime.
- Start by copying `django-main/django/db/models/` wholesale.
- Rewrite imports in bulk from `django.*` to local fork paths.
- Use `namespace` terminology in runtime and code (do not reintroduce `legacy label` naming).
- Use namespace registry symbols (`NamespaceConfig`, `get_namespace_config[s]`, `set_installed_namespaces`), not namespace-based aliases.
- If missing dependencies appear, copy them from `django-main/django/...` directly.
- Resolve breakages by pulling more code, not by adding abstraction layers.
- Use hard removals or `NotImplementedError` for intentionally dropped features.
- Optimize for speed of fork completion over cleanliness of architecture.
- Do not build or maintain extraction/sync automation for upstream updates.
- After fork bootstrap, treat `src/sadmodels/extracted/django` as the only source of truth.
- Never pause work to keep compatibility with upstream Django changes.
- Form and widget integration is intentionally out of scope; model field `formfield()` API is removed.

## Iteration Loop
- Copy a large chunk.
- Bulk-rewrite imports.
- Run smoke imports/tests.
- Pull missing dependencies.
- Repeat until the required model stack runs.

## Quick Commands
- `uv sync`
- `uv run python -m sadmodels`
