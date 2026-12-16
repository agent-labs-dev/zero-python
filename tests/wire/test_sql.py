"""The SQL tier: the same ZQL run by upstream's `ZQLDatabase.run` and by `SQLAlchemyDatabase.run`, against
the same Postgres. Compares result rows, never SQL text."""

from typing import Any

import pytest
from hypothesis import given

from tests.harness import Harness
from tests.strategies import as_js
from tests.wire.conftest import ADAPTERS, SqlDB
from tests.wire.programs import apply, programs
from zero_server.query.builder import create_builder
from zero_server.schema import Schema, load_schema


@pytest.fixture(scope="session")
def schema(harness: Harness) -> Schema:
    return load_schema(harness.call("schema"))


def run_python(sql_db: SqlDB, schema: Schema, program: dict[str, Any], adapter: str = "sqlalchemy") -> dict[str, Any]:
    db = sql_db.py[adapter](schema)
    try:
        query = apply(create_builder(schema).table(program["table"]), program["ops"])
        return {"rows": sql_db.run(db.run(query))}
    except Exception as error:
        return {"error": str(error)}


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_queries_return_upstreams_rows(harness: Harness, sql_db: SqlDB, schema: Schema, adapter: str) -> None:
    @given(programs(schema))
    def check(program: dict[str, Any]) -> None:
        expected = harness.call("runQuery", url=sql_db.url, program=program)
        assert as_js(run_python(sql_db, schema, program, adapter)) == as_js(expected)

    check()


def _q(table: str, *ops: list[Any]) -> dict[str, Any]:
    return {"table": table, "ops": list(ops)}


exists = ["exists", "comments", {"ops": [["where", "body", "a"]]}, None]
# Paths a random draw can miss: each column conversion, each operator family, and each refusal.
PINNED = [
    # A static parameter, which only a query the server fills in has bound.
    _q("issue", ["where", "title", {"$param": ["authData", "sub"]}]),
    _q("issue", ["orderBy", "title", "sideways"], ["orderBy", "id", "\ufffdasc"]),
    _q("audit"),
    _q("audit", ["where", "at", ">", 0], ["orderBy", "day", "desc"], ["start", {"day": None, "id": "a2"}, True]),
    _q("audit", ["where", "mood", "IS NOT", None], ["where", "tags", "IS", None]),
    _q("audit", ["start", {"at": 1, "id": "a1"}, False], ["orderBy", "at", "asc"]),
    _q("counter", ["where", "n", "<", 10]),
    _q("counter", ["where", "id", "!=", "k8"]),
    _q("counter"),
    _q("issue", ["whereFn", ["not", exists]], ["orderBy", "priority", "desc"], ["limit", 3]),
    _q("issue", ["whereFn", ["cmpLit", [1, 2], "IN", [1]]]),
    _q("issue", ["whereFn", ["cmpLit", 1, "IN", [1, 2]]]),
    _q("issue", ["whereFn", ["cmpLit", "a", "LIKE", "a%"]]),
    _q("issue", ["whereFn", ["cmpLit", 1, "=", {"$param": ["authData", "sub"]}]]),
    _q("issue", ["whereFn", ["cmpLit", 1, "IN", []]]),
    _q("issue", ["whereFn", ["cmpLit", None, "IN", []]]),
    _q("issue", ["whereFn", ["cmpLit", [], "IN", "a"]]),
    _q("issue", ["whereFn", ["cmpLit", True, "=", True]]),
    _q("issue", ["where", "title", "IN", []], ["where", "open", "IS", True]),
    _q("issue", ["related", "labels", {"ops": [["where", "name", "!=", "a"], ["start", {"id": "l1"}, None]]}]),
    _q("issue", ["related", "owner", None], ["one"]),
    _q("user", ["where", "id", "nobody"], ["one"]),
    _q("issue", ["limit", 0]),
    # The second null reuses the first's placeholder, which Postgres has already typed as text.
    _q("comment", ["where", "authorID", None], ["where", "authorID", "IN", None]),
    # Two empty lists are two objects, so two placeholders: one binds "", the other "[]".
    _q("comment", ["where", "authorID", []], ["where", "authorID", "IN", []]),
    # Literals upstream's builder takes though its wire schema would not.
    _q("issue", ["where", "meta", {"a": 1}]),
    _q("issue", ["where", "title", {"a": 1}], ["where", "title", "IN", [{"a": 1}]]),
    _q("issue", ["where", "title", "IN", [None, "a"]]),
    _q("issue", ["where", "title", "IN", [["a"], "b"]]),
    _q("audit", ["where", "tags", "IN", [["a"]]]),
    _q("issue", ["whereFn", ["cmpLit", 1, "IN", [None, 1]]]),
    _q("issue", ["whereFn", ["cmpLit", "a", "IN", [{"a": 1}]]]),
    _q("issue", ["whereFn", ["cmpLit", {"a": 1}, "=", {"a": 1}]]),
    # Builder arguments upstream refuses late or never.
    _q("issue", ["limit", None]),
    _q("issue", ["limit", "3"]),
    _q("issue", ["limit", "-1"]),
    _q("issue", ["limit", True]),
    _q("issue", ["where", 1, "a"]),
    _q("issue", ["start", ["a"], None]),
    _q("issue", ["whereExists", "owner", None, {"flip": "yes"}]),
    _q("issue", ["where", "title", "==", "a"]),
    _q("issue", ["whereFn", ["cmpLit", 1, "<>", 1]]),
    _q("issue", ["whereFn", ["not", ["cmp", "title", "==", "a"]]]),
    _q("issue", ["orderBy", "title", "\ufffdasc"], ["orderBy", "id", "ASC"], ["start", {"title": "b"}, None]),
    _q("issue", ["orderBy", "priority", None], ["limit", 3]),
    _q("issue", ["where", "title", {"$param": ["x", "y"]}]),
    _q("issue", ["where", ["title"], "x"], ["limit", 2.0]),
    # An error building the SQL beats one formatting it, wherever each is; between two errors formatting
    # it, the first in the text wins.
    _q("issue", ["where", "title", "==", "a"], ["whereFn", ["cmpLit", {"a": 1}, "=", 1]]),
    _q("issue", ["whereFn", ["cmpLit", 1, "IN", [None]]], ["where", "title", "==", "a"]),
    # A comparison cast to each Postgres type, in a table of a schema other than `public`.
    _q("gadget", ["where", "serial", "00000000-0000-0000-0000-00000000000A"]),
    _q("gadget", ["where", "serial", "IN", ["{a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a12}"]]),
    _q("gadget", ["where", "ip", "10.0.0.1/32"], ["where", "amount", ">", 1.25]),
    _q("gadget", ["where", "code", "<", "abcde"], ["where", "mood", "IN", ["happy", "meh"]]),
    _q("gadget", ["where", "moods", "=", ["happy"]]),
    # A `char(n)` column compares as `bpchar`, which ignores trailing spaces, but matches a LIKE pattern as
    # text, which keeps them. A pattern that is not a string matches as its string.
    _q("gadget", ["where", "tag", "ab "], ["where", "pad", "IN", ["x", "xy "]]),
    _q("gadget", ["where", "tag", "LIKE", "ab "], ["where", "pad", "NOT ILIKE", "X%"]),
    _q("gadget", ["where", "tag", "LIKE", None]),
    _q("gadget", ["where", "tag", "NOT LIKE", 1]),
    _q("gadget", ["where", "tag", "ILIKE", ["a", "b"]]),
    _q("gadget", ["where", "seen", ">=", 946_684_800_000.5], ["orderBy", "seen", "desc"]),
    _q("gadget", ["orderBy", "serial", "asc"], ["start", {"serial": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11"}, True]),
    _q("gadget", ["orderBy", "amount", "desc"], ["start", {"amount": 1.5, "id": "g3"}, False]),
    _q("user", ["whereExists", "gadgets", {"ops": [["where", "ip", "::1"]]}, None], ["related", "gadgets", None]),
    # A relationship from a table to itself, and a `one` relationship through a junction table.
    _q("user", ["related", "manager", {"ops": [["related", "reports", None]]}], ["whereExists", "reports", None, None]),
    _q("issue", ["related", "label", None], ["whereExists", "label", {"ops": [["where", "name", "a"]]}, None]),
    # Through the junction table, flipped and not.
    _q("issue", ["whereExists", "labels", {"ops": [["where", "name", "a"]]}, {"flip": True}]),
    _q("issue", ["whereExists", "labels", None, {"flip": False, "scalar": True}]),
    # A NUL is refused when the value is bound, after Postgres has planned the statement.
    _q("comment", ["whereFn", ["and", [["cmp", "authorID", ["\x00"]], ["cmpLit", "", "=", 0]]]]),
    _q("comment", ["where", "authorID", "a\x00"]),
    # postgres.js types an array by its first leaf: a boolean-led one is the boolean `false`.
    _q("issue", ["where", "ownerID", ">", [True, "b"]], ["where", "title", "!=", [False]]),
    _q("issue", ["where", "title", "IN", [True, "b"]], ["where", "ownerID", ">", [False, "u1"]]),
    # postgres.js binds a lone surrogate as U+FFFD.
    _q("issue", ["where", "title", "=", "a\ud800"], ["where", "title", "IN", ["\udc00", "b"]]),
    # Each aggregate of a column of each kind: a number, text, an enum and a type Zero takes as text, which
    # order as their text, and a timestamp, which is epoch milliseconds.
    _q("issue", ["count"]),
    _q("issue", ["where", "open", True], ["count"]),
    *[_q("issue", [fn, "priority"]) for fn in ("sum", "avg", "min", "max")],
    _q("issue", ["min", "title"]),
    _q("issue", ["where", "id", "nobody"], ["sum", "priority"]),
    _q("gadget", ["min", "ip"], ["where", "amount", ">", 0]),
    _q("gadget", ["max", "mood"]),
    _q("audit", ["max", "at"]),
    _q("counter", ["sum", "n"]),
    _q("counter", ["count"]),
    # Bounded, the order picks the rows the aggregate reduces.
    _q("issue", ["orderBy", "priority", "desc"], ["limit", 3], ["sum", "priority"]),
    _q("issue", ["orderBy", "title", "asc"], ["start", {"title": "a", "id": "i3"}, None], ["count"]),
    # A JSON leaf, in jsonb, json and array columns: numbers for a sum, numbers before strings for a min.
    *[_q("issue", [fn, {"json": ["meta", "a"]}]) for fn in ("sum", "avg", "min", "max")],
    _q("issue", ["max", {"json": ["meta", "k", "n"]}]),
    _q("issue", ["min", {"json": ["meta", "b", 1]}]),
    _q("audit", ["max", {"json": ["note", "a"]}]),
    _q("audit", ["min", {"json": ["tags", 0]}]),
    _q("counter", ["max", {"json": ["history", 1]}]),
    _q("issue", ["sum", {"json": ["title", "a"]}]),
    # A field that is none, or not a string, which upstream selects as a local identifier, one per value in
    # a statement, or an identifier Postgres refuses.
    _q("issue", ["sum"]),
    _q("issue", ["sum", 1]),
    _q("issue", ["min", 1]),
    _q("issue", ["related", "comments", {"ops": [["sum", 1]]}], ["related", "owner", {"ops": [["avg", 1]]}]),
    _q("issue", ["sum", ""]),
    _q("issue", ["related", "labels", {"ops": [["sum", ""]]}]),
    _q("issue", ["whereFn", ["or", [["cmp", "title", "a"], ["cmp", "open", True]]]], ["count"]),
    # A user-defined type, cast by its schema-qualified name.
    _q("gadget", ["where", "isbn", "978-0-306-40615-7"]),
    _q("gadget", ["where", "isbn", "IN", ["0-306-40615-2", "nope"]]),
    # distinct(), and a count of it, ordered by the columns as given and then ascending.
    _q("issue", ["distinct", ["ownerID"]]),
    _q("issue", ["where", "open", True], ["distinct", ["ownerID", "open"]], ["orderBy", "open", "desc"]),
    _q("issue", ["distinct", ["open"]], ["count"]),
    _q("gadget", ["distinct", ["ip", "mood"]], ["orderBy", "mood", "desc"]),
    _q("audit", ["distinct", ["day"]]),
    # groupBy(), each aggregate per group, in the group's order.
    _q("issue", ["groupBy", ["ownerID"], "count"]),
    _q("issue", ["groupBy", ["open"], "sum", "priority"], ["orderBy", "open", "desc"]),
    _q("issue", ["groupBy", ["ownerID", "open"], "min", "title"]),
    _q("issue", ["where", "priority", ">", 0], ["groupBy", ["open"], "avg", {"json": ["meta", "a"]}]),
    _q("issue", ["groupBy", ["open"], "max", {"json": ["meta", "k", "n"]}]),
    _q("gadget", ["groupBy", ["mood"], "max", "ip"], ["orderBy", "mood", "asc"]),
    _q("synthetic", ["groupBy", ["n"], "count"]),
    # An aggregate per parent row: direct, bounded, through a junction with and without a destination
    # filter, and over a JSON leaf.
    _q("issue", ["related", "comments", {"ops": [["count"]]}]),
    _q("issue", ["related", "comments", {"ops": [["where", "body", "!=", ""], ["max", "body"]]}]),
    _q("issue", ["related", "comments", {"ops": [["orderBy", "id", "desc"], ["limit", 2], ["count"]]}]),
    _q("issue", ["related", "owner", {"ops": [["sum", "age"]]}], ["related", "comments", None]),
    _q("user", ["related", "issues", {"ops": [["avg", {"json": ["meta", "a"]}]]}]),
    _q("issue", ["related", "labels", {"ops": [["count"]]}]),
    _q("issue", ["related", "labels", {"ops": [["where", "name", "!=", "a"], ["count"]]}]),
    _q("issue", ["related", "labels", {"ops": [["min", "name"]]}]),
    _q("issue", ["related", "labels", {"ops": [["where", "name", "IN", ["a", "b"]], ["max", "id"]]}]),
    _q("label", ["related", "issues", {"ops": [["sum", "priority"]]}], ["related", "issues", None]),
    # A JSON path compared each way: as jsonb for a string or boolean, gated and cast for a number, true
    # for another type under a negated operator, and the LIKE family as text.
    *[
        _q("issue", ["whereFn", ["cmp", {"json": ["meta", *path]}, op, value]])
        for path, op, value in (
            (["a"], "=", "1"),
            (["a"], "=", 1),
            (["a"], "=", True),
            (["b", 0], "!=", 3),
            (["b", 0], "!=", "x"),
            (["a"], "<", 2),
            (["a"], ">=", "1"),
            (["a"], "IN", ["x", "1"]),
            (["a"], "IN", [True]),
            (["a"], "IN", [1, 2.5]),
            (["a"], "IN", []),
            (["a"], "IN", None),
            (["a"], "NOT IN", [1, -3]),
            (["a"], "NOT IN", ["x"]),
            (["a"], "NOT IN", []),
            (["a"], "NOT IN", None),
            (["a"], "IS", None),
            (["a"], "IS NOT", None),
            (["a"], "IS", 1),
            (["a"], "LIKE", "%"),
            (["a"], "LIKE", 1),
            (["a"], "NOT LIKE", "x%"),
            (["a"], "ILIKE", None),
            (["a"], "NOT ILIKE", True),
            (["a"], "LIKE", ["a"]),
            (["a"], "IN", 1),
            (["a"], "IN", "x"),
            (["a"], "=", ["a"]),
            (["a"], "!=", None),
            (["k", "n"], ">", 3),
            ([0], "=", 1),
            ([1], "=", "x"),
            ([0, 0], "=", 1),
            (["0"], "=", 1),
        )
    ],
    _q("issue", ["whereFn", ["cmp", {"json": ["meta", "a"]}, {"$param": ["authData", "sub"]}]]),
    _q("issue", ["whereFn", ["cmp", {"json": ["meta", "a"]}, "NOT IN", {"$param": ["authData", "sub"]}]]),
    _q("issue", ["whereFn", ["cmp", {"json": ["title", "a"]}, 1]]),
    _q("audit", ["whereFn", ["cmp", {"json": ["note", "a"]}, "!=", 1]]),
    _q("audit", ["whereFn", ["cmp", {"json": ["tags", 0]}, "IN", ["a", "b"]]]),
    _q("gadget", ["whereFn", ["cmp", {"json": ["moods", 0]}, "happy"]]),
    _q("counter", ["whereFn", ["cmp", {"json": ["history", 0]}, ">", 0]]),
]


@pytest.mark.parametrize("adapter", ADAPTERS)
@pytest.mark.parametrize("program", PINNED)
def test_pinned_queries_return_upstreams_rows(
    harness: Harness, sql_db: SqlDB, schema: Schema, adapter: str, program: dict[str, Any]
) -> None:
    expected = harness.call("runQuery", url=sql_db.url, program=program)
    assert as_js(run_python(sql_db, schema, program, adapter)) == as_js(expected)


@pytest.mark.parametrize("adapter", ADAPTERS)
@pytest.mark.parametrize("operator", ["IN", "NOT IN"])
@pytest.mark.parametrize("excluded", [[], ["a"], [None, "a"]])
def test_membership_matches_upstreams_rows(
    harness: Harness, sql_db: SqlDB, schema: Schema, adapter: str, operator: str, excluded: list[str | None]
) -> None:
    """Pin both membership operators, including empty and null-containing SQL arrays."""
    program = _q("issue", ["where", "title", operator, excluded])
    expected = harness.call("runQuery", url=sql_db.url, program=program)
    assert as_js(run_python(sql_db, schema, program, adapter)) == as_js(expected)
