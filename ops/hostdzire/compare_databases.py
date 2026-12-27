"""Compare two PostgreSQL databases before trusting the copy. Reads only.

    SOURCE_DATABASE_URL=... TARGET_DATABASE_URL=... python compare_databases.py

Compares the migration revision, tables, columns, constraints, indexes, sequence positions, and for
every table the row count and a hash of all rows. Prints names and counts, never row contents.
Exit code 0 only when everything matches.
"""

from __future__ import annotations

import os
import re
import sys

import psycopg
from psycopg import sql

DEFINITIONS = {
    "columns": """
        select table_name || '.' || column_name,
               concat_ws(' ', data_type, character_maximum_length, numeric_precision, numeric_scale,
                         is_nullable, column_default)
        from information_schema.columns where table_schema = 'public'""",
    "constraints": """
        select conrelid::regclass || '.' || conname, pg_get_constraintdef(oid)
        from pg_constraint where connamespace = 'public'::regnamespace""",
    "indexes": "select indexname, indexdef from pg_indexes where schemaname = 'public'",
    "sequences": "select sequencename, coalesce(last_value, 0)::text from pg_sequences where schemaname = 'public'",
    "revision": "select 'alembic', version_num from alembic_version",
}


def connect(name: str) -> psycopg.Connection:
    url = os.environ[name].replace("postgresql+psycopg://", "postgresql://", 1)
    conn = psycopg.connect(url)
    conn.read_only = True
    # One snapshot for every table, and identical text output on both sides.
    conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
    conn.execute("set local time zone interval '00:00' hour to minute")
    conn.execute("set local extra_float_digits = 3")
    return conn


def snapshot(conn: psycopg.Connection) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {
        kind: dict(conn.execute(query).fetchall()) for kind, query in DEFINITIONS.items()
    }
    tables = conn.execute("select tablename from pg_tables where schemaname = 'public'").fetchall()
    result["rows"] = {}
    for (table,) in tables:
        result["rows"][table] = conn.execute(
            sql.SQL(
                "select count(*), md5(coalesce(string_agg(h, '' order by h), '')) "
                "from (select md5(t::text) as h from {} t) hashed"
            ).format(sql.Identifier("public", table))
        ).fetchone()
    return result


def same_rule(definition: str) -> str:
    """PostgreSQL rewrites (ARRAY['a'::character varying, ...])::text[] on restore, casting each item
    instead of the list. Only that is treated as equal."""
    item = r"'(?:[^']|'')*'::character varying"
    return re.sub(
        rf"\(ARRAY\[({item}(?:, {item})*)\]\)::text\[\]",
        lambda match: "ARRAY[" + re.sub(item, lambda one: f"({one.group()})::text", match.group(1)) + "]",
        definition,
    )


def differences(source: dict, target: dict) -> list[str]:
    found = []
    for kind, expected in source.items():
        actual = target[kind]
        for name in sorted(expected.keys() | actual.keys()):
            if name not in actual:
                found.append(f"{kind}: {name} is missing from the target")
            elif name not in expected:
                found.append(f"{kind}: {name} exists only in the target")
            elif kind in ("constraints", "indexes"):
                if same_rule(expected[name]) != same_rule(actual[name]):
                    found.append(f"{kind}: {name} differs\n  source: {expected[name]}\n  target: {actual[name]}")
            elif expected[name] != actual[name]:
                detail = ""
                if kind == "rows":
                    before, after = expected[name][0], actual[name][0]
                    detail = f" ({before} rows, {after} rows)" if before != after else " (same count, different content)"
                found.append(f"{kind}: {name} differs{detail}")
    return found


def main() -> int:
    with connect("SOURCE_DATABASE_URL") as source_conn, connect("TARGET_DATABASE_URL") as target_conn:
        source, target = snapshot(source_conn), snapshot(target_conn)
    found = differences(source, target)
    for line in found:
        print(f"DIFFERENT {line}")
    total = sum(count for count, _ in source["rows"].values())
    print(f"tables={len(source['rows'])} rows={total} sequences={len(source['sequences'])} "
          f"constraints={len(source['constraints'])} indexes={len(source['indexes'])} differences={len(found)}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
