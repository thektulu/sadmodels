from __future__ import annotations

import pytest

from sadmodels import NamespaceConfig, configure
from sadmodels.extracted.django.core.exceptions import EmptyResultSet, FullResultSet
from sadmodels.extracted.django.db import connection
from sadmodels.extracted.django.db.models.sql.where import AND, OR, NothingNode, WhereNode


def _configure_runtime() -> None:
    configure(
        databases={
            "default": {
                "ENGINE": "sadmodels.db.backends.sqlalchemy.sqlite",
                "NAME": ":memory:",
            }
        },
        namespaces={"sadmodels_queries_tests_ported": NamespaceConfig()},
    )


_configure_runtime()


class DummyNode:
    def as_sql(self, compiler, connection):
        return "dummy", []


class MockCompiler:
    def compile(self, node):
        return node.as_sql(self, connection)

    def __call__(self, name):
        return connection.ops.quote_name(name)


def test_empty_full_handling_conjunction():
    compiler = MockCompiler()
    w = WhereNode(children=[NothingNode()])
    with pytest.raises(EmptyResultSet):
        w.as_sql(compiler, connection)
    w.negate()
    with pytest.raises(FullResultSet):
        w.as_sql(compiler, connection)
    w = WhereNode(children=[DummyNode(), DummyNode()])
    assert w.as_sql(compiler, connection) == ("(dummy AND dummy)", [])
    w.negate()
    assert w.as_sql(compiler, connection) == ("NOT (dummy AND dummy)", [])
    w = WhereNode(children=[NothingNode(), DummyNode()])
    with pytest.raises(EmptyResultSet):
        w.as_sql(compiler, connection)
    w.negate()
    with pytest.raises(FullResultSet):
        w.as_sql(compiler, connection)


def test_empty_full_handling_disjunction():
    compiler = MockCompiler()
    w = WhereNode(children=[NothingNode()], connector=OR)
    with pytest.raises(EmptyResultSet):
        w.as_sql(compiler, connection)
    w.negate()
    with pytest.raises(FullResultSet):
        w.as_sql(compiler, connection)
    w = WhereNode(children=[DummyNode(), DummyNode()], connector=OR)
    assert w.as_sql(compiler, connection) == ("(dummy OR dummy)", [])
    w.negate()
    assert w.as_sql(compiler, connection) == ("NOT (dummy OR dummy)", [])
    w = WhereNode(children=[NothingNode(), DummyNode()], connector=OR)
    assert w.as_sql(compiler, connection) == ("dummy", [])
    w.negate()
    assert w.as_sql(compiler, connection) == ("NOT (dummy)", [])


def test_empty_nodes():
    compiler = MockCompiler()
    empty_w = WhereNode()
    w = WhereNode(children=[empty_w, empty_w])
    with pytest.raises(FullResultSet):
        w.as_sql(compiler, connection)
    w.negate()
    with pytest.raises(EmptyResultSet):
        w.as_sql(compiler, connection)
    w.connector = OR
    with pytest.raises(EmptyResultSet):
        w.as_sql(compiler, connection)
    w.negate()
    with pytest.raises(FullResultSet):
        w.as_sql(compiler, connection)
    w = WhereNode(children=[empty_w, NothingNode()], connector=OR)
    with pytest.raises(FullResultSet):
        w.as_sql(compiler, connection)
    w = WhereNode(children=[empty_w, NothingNode()], connector=AND)
    with pytest.raises(EmptyResultSet):
        w.as_sql(compiler, connection)
