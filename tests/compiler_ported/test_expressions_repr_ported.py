from __future__ import annotations

from sadmodels.extracted.django.db.models import (
    Avg,
    Count,
    ExpressionList,
    F,
    Max,
    Min,
    Q,
    StdDev,
    Sum,
    Value,
    Variance,
    When,
)
from sadmodels.extracted.django.db.models.expressions import (
    Case,
    Col,
    ColPairs,
    ExpressionWrapper,
    Func,
    OrderBy,
    OuterRef,
    RawSQL,
    Ref,
)
from sadmodels.extracted.django.db.models.fields import IntegerField
from sadmodels.extracted.django.db.models.functions import (
    Coalesce,
    Concat,
    Length,
    Lower,
    Substr,
    Upper,
)


def test_repr_expressions():
    assert (
        repr(Case(When(a=1)))
        == "<Case: CASE WHEN <Q: (AND: ('a', 1))> THEN Value(None), ELSE Value(None)>"
    )
    assert (
        repr(When(Q(age__gte=18), then=Value("legal")))
        == "<When: WHEN <Q: (AND: ('age__gte', 18))> THEN Value('legal')>"
    )
    assert repr(Col("alias", "field")) == "Col(alias, field)"
    assert (
        repr(ColPairs("alias", ["t1", "t2"], ["s1", "s2"], "f"))
        == "ColPairs('alias', ['t1', 't2'], ['s1', 's2'], 'f')"
    )
    assert repr(F("published")) == "F(published)"
    assert repr(F("cost") + F("tax")) == "<CombinedExpression: F(cost) + F(tax)>"
    assert (
        repr(ExpressionWrapper(F("cost") + F("tax"), IntegerField()))
        == "ExpressionWrapper(F(cost) + F(tax))"
    )
    assert repr(Func("published", function="TO_CHAR")) == "Func(F(published), function=TO_CHAR)"
    assert repr(F("published")[0:2]) == "Sliced(F(published), slice(0, 2, None))"
    assert repr(OuterRef("name")[1:5]) == "Sliced(OuterRef(name), slice(1, 5, None))"
    assert repr(OrderBy(Value(1))) == "OrderBy(Value(1), descending=False)"
    assert repr(RawSQL("table.col", [])) == "RawSQL(table.col, [])"
    assert repr(Ref("sum_cost", Sum("cost"))) == "Ref(sum_cost, Sum(F(cost)))"
    assert repr(Value(1)) == "Value(1)"
    assert repr(ExpressionList(F("col"), F("anothercol"))) == "ExpressionList(F(col), F(anothercol))"
    assert (
        repr(ExpressionList(OrderBy(F("col"), descending=False)))
        == "ExpressionList(OrderBy(F(col), descending=False))"
    )


def test_repr_functions():
    assert repr(Coalesce("a", "b")) == "Coalesce(F(a), F(b))"
    assert repr(Concat("a", "b")) == "Concat(ConcatPair(F(a), F(b)))"
    assert repr(Length("a")) == "Length(F(a))"
    assert repr(Lower("a")) == "Lower(F(a))"
    assert repr(Substr("a", 1, 3)) == "Substr(F(a), Value(1), Value(3))"
    assert repr(Upper("a")) == "Upper(F(a))"


def test_repr_aggregates():
    assert repr(Avg("a")) == "Avg(F(a))"
    assert repr(Count("a")) == "Count(F(a))"
    assert repr(Count("*")) == "Count('*')"
    assert repr(Max("a")) == "Max(F(a))"
    assert repr(Min("a")) == "Min(F(a))"
    assert repr(StdDev("a")) == "StdDev(F(a), sample=False)"
    assert repr(Sum("a")) == "Sum(F(a))"
    assert repr(Variance("a", sample=True)) == "Variance(F(a), sample=True)"


def test_repr_distinct_aggregates():
    assert repr(Count("a", distinct=True)) == "Count(F(a), distinct=True)"
    assert repr(Count("*", distinct=True)) == "Count('*', distinct=True)"
