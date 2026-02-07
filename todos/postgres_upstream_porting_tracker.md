# PostgreSQL Upstream Porting Tracker

Goal: prove SQLAlchemy compiler/backend completeness by porting PostgreSQL-oriented tests from `django-main` into `sadmodels` and making them pass.

Porting rule:
- Copy upstream test intent first.
- Adapt only runtime/bootstrap (`pytest`, `configure()`, namespaces, fixture shape).
- Keep assertions equivalent unless behavior is intentionally hard-cut in `sadmodels`.

## Upstream Suite: `tests/backends/postgresql`

- [x] `django-main/tests/backends/postgresql/test_operations.py` + `test_features.py`
  local: `tests/postgres_ported/test_backends_postgresql_ops_ported.py`
- [ ] `django-main/tests/backends/postgresql/test_compilation.py`
- [ ] `django-main/tests/backends/postgresql/test_creation.py`
- [ ] `django-main/tests/backends/postgresql/test_introspection.py`
- [ ] `django-main/tests/backends/postgresql/test_server_side_cursors.py`

## Upstream Suite: `tests/postgres_tests`

- [ ] `django-main/tests/postgres_tests/test_aggregates.py`
- [ ] `django-main/tests/postgres_tests/test_app_installed_check.py`
- [ ] `django-main/tests/postgres_tests/test_apps.py`
- [ ] `django-main/tests/postgres_tests/test_array.py`
- [ ] `django-main/tests/postgres_tests/test_bulk_update.py`
- [ ] `django-main/tests/postgres_tests/test_constraints.py`
- [ ] `django-main/tests/postgres_tests/test_functions.py`
- [ ] `django-main/tests/postgres_tests/test_hstore.py`
- [ ] `django-main/tests/postgres_tests/test_indexes.py`
- [ ] `django-main/tests/postgres_tests/test_integration.py`
- [ ] `django-main/tests/postgres_tests/test_introspection.py`
- [ ] `django-main/tests/postgres_tests/test_operations.py`
- [ ] `django-main/tests/postgres_tests/test_ranges.py`
- [ ] `django-main/tests/postgres_tests/test_search.py`
- [ ] `django-main/tests/postgres_tests/test_signals.py`
- [ ] `django-main/tests/postgres_tests/test_trigram.py`
- [ ] `django-main/tests/postgres_tests/test_unaccent.py`

## Notes

- Most `tests/postgres_tests/*` rely on `contrib.postgres`, which is currently not present in `sadmodels`.
- We can still continue immediately with backend/compiler-level PostgreSQL tests and then decide whether to fork `contrib.postgres` as a hard copy.
