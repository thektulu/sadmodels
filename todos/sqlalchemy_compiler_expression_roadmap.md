# SQLAlchemy Compiler Expression Roadmap

## Goal
Expand the `sadmodels.db.backends.sqlalchemy.compiler` translation surface in controlled hard-cut stages, without reintroducing fallback to extracted SQL compilers.

---

## Current Baseline
- Single-table `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
- `WHERE` lookups: `exact`, `in`, `gt`, `gte`, `lt`, `lte`, `isnull`, `contains`, `startswith`, `endswith`.
- `SELECT` expressions: `Col`, `Value`, `Count(*)`, `Count(col)`.
- `SA(...)` support with `Model.sa.<field>` for same-model expressions.
- Hard failures for unsupported shapes.

---

## Track A: Predicate/Filter Surface
### A1. String and basic lookup parity
- Add: `iexact`, `icontains`, `istartswith`, `iendswith`.
- Add: `range`, `regex`, `iregex`.
- Add: `exclude()`-heavy paths (`NOT` combinations) test coverage.
- Notes:
  - `regex` behavior is backend-specific; define exact SQLite/PostgreSQL behavior.

### A2. NULL/boolean semantics hardening
- Add explicit boolean comparisons and `Q(..., _connector=XOR)` handling.
- Normalize SQLA translation for Django truthiness edge cases.

### A3. Date/time and JSON lookups
- Date/time parts and trunc lookups used by model query paths.
- JSON lookups used by current extracted field logic (esp. PostgreSQL JSON operators).

---

## Track B: Scalar/Annotation Expressions
### B1. Core expression primitives
- Add translation for:
  - `F`
  - `CombinedExpression` arithmetic (`+`, `-`, `*`, `/`, `%`, bitwise where supported)
  - `ExpressionWrapper`

### B2. Function expressions
- Add `Func` dispatch with explicit allowlist first:
  - `Lower`, `Upper`, `Length`, `Coalesce`, `Cast`
  - date/time functions needed by existing tests/features
- Keep explicit hard-fail for unsupported functions with clear message.

### B3. Conditional expressions
- Add `Case` / `When` and related conditional operators.
- Validate interaction with annotations and `ORDER BY`.

---

## Track C: Aggregate and Grouping
### C1. Aggregate family
- Add: `Sum`, `Avg`, `Min`, `Max`, `StdDev`, `Variance`.
- Expand `Count`:
  - `distinct=True`
  - filtered aggregates (`filter=Q(...)`)

### C2. Group-by planner compatibility
- Support `.values(...).annotate(...)` and annotation-only aggregates.
- Ensure group-by column selection matches Django semantics where intentionally retained.

### C3. Having
- Translate aggregate filters that become `HAVING` clauses.
- Keep hard fail on unresolved mixed `WHERE/HAVING` shapes until fully supported.

---

## Track D: Query Shape Expansion
### D1. Join support
- Resolve SA refs against Django alias map instead of base-table only.
- Translate joined `Col` references and FK path filters (`author__name`, etc.).
- Add explicit tests for 1-1, FK, reverse FK, M2M basic filters.

### D2. Subquery/exists
- Add: `Subquery`, `Exists`, `OuterRef` (minimum subset first).
- Validate nested param binding and alias propagation.

### D3. Compound queries
- Add `UNION`, `INTERSECT`, `EXCEPT`.
- Include ordering/limit constraints where backend requires wrapping.

---

## Track E: Write Path Expression Expansion
### E1. Update expressions
- Support `F` and arithmetic updates (`field=F("field")+1`).
- Support conditional updates (`Case/When`) where SQLA can represent directly.

### E2. Insert expression/default support
- Add `DatabaseDefault` and server default-compatible paths.
- Support selected expression-based inserts where semantics are stable.

### E3. Conflict handling
- Add support for `on_conflict`, `update_fields`, `unique_fields`.
- Backend-specific implementations:
  - PostgreSQL `ON CONFLICT`
  - SQLite conflict clauses as supported

---

## Track F: Policy and Cleanup
### F1. RawSQL policy
- Keep `RawSQL` forbidden in SQLAlchemy compiler path.
- Raise explicit message: `"RawSQL is forbidden in SQLAlchemy compiler; use SA(...)."`.

### F2. Error taxonomy
- Standardize hard-fail messages by unsupported category:
  - unsupported expression type
  - unsupported query shape
  - unsupported backend capability

### F3. Compiler split hygiene
- Consider splitting compiler into modules once surface grows:
  - `expressions.py`
  - `predicates.py`
  - `select.py`
  - `writes.py`

---

## Suggested Execution Order
1. A1, B1, E1
2. B2, C1
3. C2, C3
4. D1
5. D2, D3
6. E2, E3
7. F1/F2/F3 cleanup pass

---

## Acceptance Criteria Per Stage
- No fallback to extracted compiler for SQLAlchemy backends.
- New tests for both SQLite and PostgreSQL where relevant.
- Clear hard-fail behavior for unsupported cases (never silent behavior drift).
- Existing passing suite remains green.

---

## Status Checklist
- [ ] Track A complete (Predicate/Filter Surface)
- [ ] Track B complete (Scalar/Annotation Expressions)
- [x] Track C complete (Aggregate and Grouping)
- [x] Track D complete (Query Shape Expansion)
- [ ] Track E complete (Write Path Expression Expansion)
- [ ] Track F complete (Policy and Cleanup)
- [x] Stage 1 complete (A1, B1, E1)
- [x] Stage 2 complete (B2, C1)
- [x] Stage 3 complete (C2, C3)
- [x] Stage 4 complete (D1)
- [x] Stage 5 complete (D2, D3)
- [ ] Stage 6 complete (E2, E3)
- [ ] Stage 7 complete (F1, F2, F3)
