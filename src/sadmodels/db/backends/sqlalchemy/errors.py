from __future__ import annotations


class UnsupportedCategory:
    EXPRESSION = "unsupported expression type"
    QUERY_SHAPE = "unsupported query shape"
    BACKEND_CAPABILITY = "unsupported backend capability"


_EXPRESSION_MARKERS = (
    "Unsupported expression type",
    "Expected SAExpression",
    "RawSQL is forbidden",
    "Lookup ",
    "Where child is not a lookup",
    "Count(",
    "COUNT(",
    "Aggregate ",
    "CombinedExpression",
    "When()",
    "Case()",
    "Cast()",
    "Lower()",
    "Upper()",
    "Length()",
    "Coalesce()",
    "Standalone When",
    "IN lookup",
    "Range lookup",
    "Unresolved OuterRef",
    "Scalar subquery must select exactly one column",
)

_BACKEND_MARKERS = (
    "Unsupported vendor",
    "unsupported for this backend",
    "unsupported on SQLite",
    "unsupported on PostgreSQL",
    "not supported on SQLite",
    "not supported on PostgreSQL",
)


def infer_unsupported_category(reason: str) -> str:
    if any(marker in reason for marker in _BACKEND_MARKERS):
        return UnsupportedCategory.BACKEND_CAPABILITY
    if any(marker in reason for marker in _EXPRESSION_MARKERS):
        return UnsupportedCategory.EXPRESSION
    return UnsupportedCategory.QUERY_SHAPE


class UnsupportedTranslation(NotImplementedError):
    def __init__(self, reason: str, category: str | None = None):
        self.reason = reason
        self.category = category or infer_unsupported_category(reason)
        super().__init__(f"SQLAlchemy compiler hard-cut [{self.category}]: {reason}")


def unsupported_expression(reason: str) -> UnsupportedTranslation:
    return UnsupportedTranslation(reason, UnsupportedCategory.EXPRESSION)


def unsupported_query_shape(reason: str) -> UnsupportedTranslation:
    return UnsupportedTranslation(reason, UnsupportedCategory.QUERY_SHAPE)


def unsupported_backend_capability(reason: str) -> UnsupportedTranslation:
    return UnsupportedTranslation(reason, UnsupportedCategory.BACKEND_CAPABILITY)
