# sadmodels Agent Guide

## Goal
Build a Django models-like library that is independent from Django runtime internals.

## Source of Truth for Extraction
- Read code from `django-main/`.
- Copy only required code into `src/sadmodels/extracted/django/...`.
- Keep adaptation and public APIs in `src/sadmodels/core/...`.

## Project Layout
- `src/sadmodels/core/`: framework-independent API and integration layer.
- `src/sadmodels/extracted/django/`: extracted code from Django, preserved in module-like structure.
- `tools/`: helper scripts for extraction, diffing, and syncing from `django-main/`.

## Working Rules
- Do not import from `django-main/` at runtime.
- Keep extracted modules minimally modified; place refactors in `core/`.
- For each extracted module, add a short top comment noting source path in `django-main`.
- Prefer small, reviewable extraction steps (one module or tightly related group at a time).

## Quick Commands
- `uv sync`
- `uv run python -m sadmodels`
