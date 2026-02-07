# PostgreSQL Upstream Porting Tracker

Goal: prove SQLAlchemy compiler/backend completeness by porting PostgreSQL-oriented tests from `django-main` into `sadmodels` and making them pass.

Porting rule:
- Copy upstream test intent first.
- Adapt only runtime/bootstrap (`pytest`, `configure()`, namespaces, fixture shape).
- Keep assertions equivalent unless behavior is intentionally hard-cut in `sadmodels`.

## Upstream Suite: `tests/backends/postgresql`

- [x] `django-main/tests/backends/postgresql/test_operations.py` + `test_features.py`
  local: `tests/postgres_ported/test_backends_postgresql_ops_ported.py`
- [x] `django-main/tests/backends/postgresql/test_compilation.py`
  local: `tests/postgres_ported/test_backends_postgresql_compilation_ported.py`
- [x] `django-main/tests/backends/postgresql/test_creation.py`
  local: `tests/postgres_ported/test_backends_postgresql_creation_ported.py`
- [x] `django-main/tests/backends/postgresql/test_introspection.py`
  local: `tests/postgres_ported/test_backends_postgresql_introspection_ported.py`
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

## Cross-Backend Compiler Suite (Not PostgreSQL-only)

- [ ] `django-main/tests/queries/test_sqlcompiler.py`
- [ ] `django-main/tests/queries/test_query.py`
- [ ] `django-main/tests/queries/tests.py`
- [ ] `django-main/tests/expressions/tests.py`
- [ ] `django-main/tests/aggregation_regress/tests.py`
- [ ] `django-main/tests/custom_lookups/tests.py`

## Notes

- `contrib.postgres` has been copied into the fork and forms/widgets/i18n/template assets were hard-pruned.
- `test_compilation.py` delta:
  - upstream expects PostgreSQL `UNNEST` bulk insert optimization in some cases.
  - current sadmodels SQLAlchemy insert compiler uses `VALUES` batching and asserts no `UNNEST`.
  - upstream `RawSQL` case is adapted to assert the intentional hard-cut error (`RawSQL` forbidden in SQLAlchemy compiler path).
- Cross-backend compiler tests are tracked here intentionally, because compiler completeness cannot be proven by PostgreSQL-only tests.
