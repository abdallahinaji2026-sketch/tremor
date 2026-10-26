"""Tremor CLI.

Commands:
  scope validate   -- validate config/scope.yaml and print the allowlist
  db init          -- apply migrations to the derived DuckDB catalog (idempotent)
  db tables        -- list created tables
  license check    -- show a derived license class for a set of inputs
  publish dry-run  -- demonstrate the publish gate refusing non-commercial_ok rows
  ledger show      -- list curated ledger events and verification status
  curation merge   -- fold validated curation rows into events.yaml (offline, dry-run default)
  curation enrich  -- fetch source metadata into the sources cache (network; dry-run default)
  prices fetch     -- fetch daily bars to data/curated/prices.csv (research_only)
  study run        -- run the event study over a price CSV
  site build       -- render the static site into site/ (chart pages when not shareable)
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


def _cmd_ledger_show(args: argparse.Namespace) -> int:  # noqa: ARG001
    import json
    from pathlib import Path

    from tremor.ledger.loader import REJECTS_PATH, ledger_summary, load_gated_events

    rejects: list[dict] = []
    if Path(REJECTS_PATH).exists():
        rejects = json.loads(Path(REJECTS_PATH).read_text(encoding="utf-8"))
    print(ledger_summary(load_gated_events(), rejects=rejects))
    return 0


def _curation_files(override: Sequence[str] | None) -> list[Path]:
    from pathlib import Path

    if override:
        return [Path(p) for p in override]
    return sorted(Path("ledger_seed").glob("curation_*.yaml"))


def _cmd_curation_merge(args: argparse.Namespace) -> int:
    """Fold validated curation rows into events.yaml. Offline; dry-run by default."""
    from tremor.ledger.loader import LEDGER_PATH
    from tremor.ledger.merge import apply_merge, describe, plan_merge
    from tremor.ledger.models import load_curation_template

    if args.update_existing and not args.apply:
        print("--update-existing requires --apply", file=sys.stderr)
        return 2
    files = _curation_files(args.curation)
    rows = []
    for path in files:
        rows.extend(load_curation_template(path))
    plan = plan_merge(rows, args.ledger or LEDGER_PATH)
    print(describe(plan))
    if plan.blocked:
        print(
            "\nmerge refused: blocked rows present (REJECT/CONFLICT/POSSIBLE_DUPLICATE); "
            "nothing is written (atomic). Fix them, then re-run.",
            file=sys.stderr,
        )
        return 2
    if not args.apply:
        print(
            "\ndry-run: nothing written. Re-run with --apply to write ADDs, "
            "--apply --update-existing to also write UPDATEs."
        )
        return 0
    added, updated = apply_merge(plan, args.ledger or LEDGER_PATH, update_existing=args.update_existing)
    edited = f", {updated} UPDATE(s)" if args.update_existing and updated else ""
    print(f"\nwrote {added} ADD(s){edited} to {args.ledger or LEDGER_PATH}")
    return 0


def _cmd_curation_enrich(args: argparse.Namespace) -> int:
    """Fetch source metadata into the cache. Network; dry-run by default."""
    from tremor.ledger.enrich import report, run_enrich

    files = _curation_files(args.curation)
    results = run_enrich(files, apply=args.apply, timeout=args.timeout, limit=args.limit)
    print(report(results))
    if not args.apply:
        print("\ndry-run: ledger_seed/sources_cache.yaml not written. Re-run with --apply to write it.")
    return 0


def _cmd_prices_fetch(args: argparse.Namespace) -> int:
    """Fetch daily bars and write a CSV the event study can read.

    yfinance is research_only; the CSV adapter preserves that class so nothing
    downstream can accidentally publish.
    """
    from datetime import UTC, date, datetime

    from tremor.prices.csv_adapter import write_csv
    from tremor.prices.yfinance_adapter import YFinancePriceAdapter

    scope = get_scope()
    tickers = [t for t in scope.instruments if t != scope.benchmark]
    if args.instruments:
        tickers = [t.strip().upper() for t in args.instruments.split(",")]
    tickers.append(scope.benchmark)

    start = date.fromisoformat(args.start) if args.start else date(2010, 1, 1)
    end = date.fromisoformat(args.end) if args.end else datetime.now(UTC).date()

    adapter = YFinancePriceAdapter() if args.source == "yfinance" else None
    if adapter is None:
        print("only --source yfinance is wired up in M2; use CsvPriceAdapter for imports", file=sys.stderr)
        return 2

    print(f"fetching {len(tickers)} tickers {start}..{end} from yfinance (research_only)...")
    fetched = adapter.fetch(tickers, start, end)
    out: dict[str, list] = {}
    for ticker, series in fetched.items():
        print(f"  {ticker:<6} {len(series):>5} bars  {series.listing_start} .. {series.listing_end}")
        if series.bars:
            out[ticker] = list(series.bars)
    path = write_csv(args.out, out)
    print(f"wrote {path}")
    return 0


def _cmd_study_run(args: argparse.Namespace) -> int:
    from tremor.study.pipeline import run_m2

    result = run_m2(price_csv=args.prices, instruments=None)
    print(result.coverage_table())
    print()
    print(result.car_table(args.events.split(",") if args.events else None))
    return 0


def _dashboard_analog_stats(con) -> tuple[int, int, str | None]:
    """Counts for the dashboard, scoped to the latest pipeline run.

    `analog_stats` is append-only, so a plain COUNT(*) grows with every rebuild
    and understates nothing but tells you nothing about the current build.
    """
    latest = con.execute(
        "SELECT pipeline_run_id FROM analog_stats ORDER BY known_at DESC, pipeline_run_id DESC LIMIT 1"
    ).fetchone()
    if latest is None:
        return 0, 0, None
    run_id = latest[0]
    n_stats = con.execute(
        "SELECT COUNT(*) FROM analog_stats WHERE pipeline_run_id = ?", [run_id]
    ).fetchone()[0]
    n_studied = con.execute(
        "SELECT COUNT(*) FROM analog_stats WHERE status = 'ok' AND pipeline_run_id = ?", [run_id]
    ).fetchone()[0]
    best = con.execute(
        "SELECT event_id, COUNT(*) AS n FROM analog_stats WHERE pipeline_run_id = ? "
        "GROUP BY event_id ORDER BY n DESC LIMIT 1",
        [run_id],
    ).fetchone()
    return n_stats, n_studied, best[0] if best else None


def _cmd_site_build(args: argparse.Namespace) -> int:
    from tremor.db.connection import connect
    from tremor.ledger.loader import load_gated_events
    from tremor.site import SiteBuildError, build_site

    events = load_gated_events()
    try:
        con = connect(read_only=True)
        n_stats, n_studied, best_event = _dashboard_analog_stats(con)
    except Exception:
        n_stats, n_studied, best_event = 0, 0, None
    dashboard_data = {
        "events": len(events),
        "analog_stats_rows": n_stats,
        "studied_pairs": n_studied,
        "best_event": best_event or "—",
    }
    try:
        result = build_site(
            shareable=args.shareable,
            sources=(("ledger", "research_only"), ("prices", "research_only")),
            dashboard_data=dashboard_data,
        )
    except SiteBuildError as exc:
        print(f"site build refused: {exc}", file=sys.stderr)
        return 4
    print("built pages:", ", ".join(result.pages))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tremor", description="Tremor research pipeline.")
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

    led_p = sub.add_parser("ledger", help="curated event ledger")
    led_sub = led_p.add_subparsers(dest="cmd", required=True)
    led_show = led_sub.add_parser("show", help="list ledger events and verification status")
    led_show.set_defaults(func=_cmd_ledger_show)

    cur_p = sub.add_parser("curation", help="curation drafts (merge is offline, enrich fetches)")
    cur_sub = cur_p.add_subparsers(dest="cmd", required=True)
    cur_merge = cur_sub.add_parser("merge", help="fold validated curation rows into events.yaml (file to file, offline)")
    cur_merge.add_argument("--curation", action="append", default=None, help="curation file; repeatable; defaults to ledger_seed/curation_*.yaml")
    cur_merge.add_argument("--ledger", default=None, help="ledger file to merge into (default ledger_seed/events.yaml)")
    cur_merge.add_argument("--apply", action="store_true", help="write ADDs")
    cur_merge.add_argument("--update-existing", action="store_true", help="with --apply, also write UPDATEs to curation-owned fields")
    cur_merge.set_defaults(func=_cmd_curation_merge)
    cur_enrich = cur_sub.add_parser("enrich", help="fetch source metadata into sources_cache.yaml (network; dry-run default)")
    cur_enrich.add_argument("--curation", action="append", default=None, help="curation file; repeatable; defaults to ledger_seed/curation_*.yaml")
    cur_enrich.add_argument("--timeout", type=int, default=20, help="per-request timeout in seconds")
    cur_enrich.add_argument("--limit", type=int, default=None, help="cap fetch attempts per run")
    cur_enrich.add_argument("--apply", action="store_true", help="write ledger_seed/sources_cache.yaml")
    cur_enrich.set_defaults(func=_cmd_curation_enrich)

    prices_p = sub.add_parser("prices", help="price ingestion")
    prices_sub = prices_p.add_subparsers(dest="cmd", required=True)
    prices_fetch = prices_sub.add_parser("fetch", help="fetch daily bars to CSV")
    prices_fetch.add_argument("--source", default="yfinance", choices=["yfinance"])
    prices_fetch.add_argument("--out", default="data/curated/prices.csv")
    prices_fetch.add_argument("--start", default=None)
    prices_fetch.add_argument("--end", default=None)
    prices_fetch.add_argument("--instruments", default=None, help="comma-separated override")
    prices_fetch.set_defaults(func=_cmd_prices_fetch)

    study_p = sub.add_parser("study", help="event study")
    study_sub = study_p.add_subparsers(dest="cmd", required=True)
    study_run = study_sub.add_parser("run", help="run the M2 event study over a price CSV")
    study_run.add_argument("--prices", default="data/curated/prices.csv")
    study_run.add_argument("--events", default=None, help="comma-separated event ids for the CAR table")
    study_run.set_defaults(func=_cmd_study_run)

    site_p = sub.add_parser("site", help="static site")
    site_sub = site_p.add_subparsers(dest="cmd", required=True)
    site_build = site_sub.add_parser("build", help="render the static site into site/")
    site_build.add_argument("--shareable", action="store_true", help="refuse if any source is not commercial_ok")
    site_build.set_defaults(func=_cmd_site_build)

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
