"""Tremor CLI.

M1 commands:
  scope validate   -- validate config/scope.yaml and print the allowlist
  db init          -- apply migrations to the derived DuckDB catalog (idempotent)
  db tables        -- list created tables
  license check    -- show a derived license class for a set of inputs
  publish dry-run  -- demonstrate the publish gate refusing non-commercial_ok rows
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from tremor.config.scope import OutOfScope, ScopeError, get_scope
from tremor.db.connection import connect, known_tables
from tremor.db.license import LicenseViolation, assert_publishable, derive_license
from tremor.schemas.common import LicenseClass


def _cmd_scope_validate(args: argparse.Namespace) -> int:
    scope = get_scope()
    problems = scope.validate()
    print(scope.summary())
    if problems:
        print("\nscope.yaml is INVALID:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nscope.yaml is valid.")
    return 0


def _cmd_db_init(args: argparse.Namespace) -> int:  # noqa: ARG001
    con = connect()
    tables = known_tables(con)
    print(f"derived catalog: {len(tables)} tables")
    for table in tables:
        print(f"  - {table}")
    return 0


def _cmd_db_tables(args: argparse.Namespace) -> int:  # noqa: ARG001
    con = connect()
    for table in known_tables(con):
        print(table)
    return 0


def _cmd_license_check(args: argparse.Namespace) -> int:
    classes = [LicenseClass(c) for c in args.inputs]
    audit = derive_license("cli", classes)
    print(f"inputs     : {[c.value for c in classes]}")
    print(f"derived    : {audit.license_class.value}")
    print(f"publishable: {audit.publishable}")
    return 0


def _cmd_publish_dry_run(args: argparse.Namespace) -> int:
    rows = [
        {"id": "score_run-001", "license_class": "commercial_ok"},
        {"id": "price_bar-BNO-2019-06-14", "license_class": "research_only"},
    ]
    try:
        assert_publishable(rows, label="score_run")
    except LicenseViolation as exc:
        print("publish gate refused, as expected:")
        print(f"  {exc}")
        return 0
    print("unexpected: publish gate allowed a research_only row")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tremor", description="Tremor v1 research pipeline.")
    sub = parser.add_subparsers(dest="group", required=True)

    scope_p = sub.add_parser("scope", help="scope gate")
    scope_sub = scope_p.add_subparsers(dest="cmd", required=True)
    scope_validate = scope_sub.add_parser("validate", help="validate scope.yaml")
    scope_validate.set_defaults(func=_cmd_scope_validate)

    db_p = sub.add_parser("db", help="database")
    db_sub = db_p.add_subparsers(dest="cmd", required=True)
    db_init = db_sub.add_parser("init", help="apply migrations (idempotent)")
    db_init.set_defaults(func=_cmd_db_init)
    db_tables = db_sub.add_parser("tables", help="list tables")
    db_tables.set_defaults(func=_cmd_db_tables)

    lic_p = sub.add_parser("license", help="license classes")
    lic_sub = lic_p.add_subparsers(dest="cmd", required=True)
    lic_check = lic_sub.add_parser("check", help="derive a license class")
    lic_check.add_argument("inputs", nargs="+", help="input license classes")
    lic_check.set_defaults(func=_cmd_license_check)

    pub_p = sub.add_parser("publish", help="publish gate")
    pub_sub = pub_p.add_subparsers(dest="cmd", required=True)
    pub_dry = pub_sub.add_parser("dry-run", help="show the gate refusing research_only rows")
    pub_dry.set_defaults(func=_cmd_publish_dry_run)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ScopeError, OutOfScope) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    except LicenseViolation as exc:
        print(f"license refusal: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
