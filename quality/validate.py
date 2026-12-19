"""Exécute réellement Great Expectations sur un DataFrame Spark et publie les résultats."""
from datetime import datetime, timezone
from pathlib import Path

from quality.rules import rules
from spark.common import REPORTS, insert


def run_suite(df, table: str, source: str, html: bool = True) -> list[dict]:
    import great_expectations as gx

    context = gx.get_context(mode="ephemeral")
    batch = (context.data_sources.add_spark("spark").add_dataframe_asset(table)
             .add_batch_definition_whole_dataframe("lot")
             .get_batch(batch_parameters={"dataframe": df}))
    # Règles passées au constructeur : add_expectation() écarte sans le dire une règle dont les
    # paramètres sont identiques à ceux d'une autre (présence et unicité de « id », par exemple).
    suite = gx.ExpectationSuite(name=f"silver_entree_{table}", expectations=[
        gx.expectations.ExpectTableColumnsToMatchSet(
            column_set=expected_columns(table), exact_match=False, meta={"rule": "schema_respecte"}),
        *[getattr(gx.expectations, rule.expectation)(
            column=rule.column, meta={"rule": rule.name}, **rule.kwargs) for rule in rules(table)]])
    outcome = batch.validate(suite)
    missing = ({rule.name for rule in rules(table)}
               - {item.expectation_config.meta["rule"] for item in outcome.results})
    if missing:
        raise RuntimeError(f"Règles non évaluées par Great Expectations : {sorted(missing)}")

    # Great Expectations réordonne ses résultats : on les relie à leur règle par l'étiquette.
    results = []
    for item in outcome.results:
        detail = item.result or {}
        results.append({
            "expectation": item.expectation_config.meta["rule"],
            "column": item.expectation_config.kwargs.get("column"),
            "success": bool(item.success), "evaluated": detail.get("element_count"),
            "unexpected": detail.get("unexpected_count"),
            "percent": detail.get("unexpected_percent")})
    now = datetime.now(timezone.utc)
    insert("monitoring.quality_results",
           ["run_at", "source", "table_name", "expectation", "column_name", "success",
            "evaluated", "unexpected", "unexpected_percent"],
           [(now, source, table, r["expectation"], r["column"], r["success"], r["evaluated"],
             r["unexpected"], r["percent"]) for r in results])
    if html:
        write_html(outcome, f"{source}_{table}")
    return results


def expected_columns(table: str) -> list[str]:
    from spark.silver import SCHEMAS

    return list(SCHEMAS[table])


def write_html(outcome, name: str) -> None:
    """Rapport « Data Docs » autonome, rendu par Great Expectations."""
    from great_expectations.core.run_identifier import RunIdentifier
    from great_expectations.render.renderer import ValidationResultsPageRenderer
    from great_expectations.render.view import DefaultJinjaPageView

    # Validation directe d'un lot : l'identifiant d'exécution attendu par le rendu est à fournir.
    outcome.meta["run_id"] = RunIdentifier(run_name=name, run_time=datetime.now(timezone.utc))
    folder = Path(REPORTS) / "quality"
    folder.mkdir(parents=True, exist_ok=True)
    page = DefaultJinjaPageView().render(ValidationResultsPageRenderer().render(outcome))
    (folder / f"{name}.html").write_text(page, encoding="utf-8")
