"""Execute QualityRule checks against DuckDB tables using Great Expectations and SQL."""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

import duckdb
import great_expectations as gx
import pandas as pd

from app.integrations.duckdb_client import validate_identifier
from app.models.enums import RuleResultStatus, RuleType
from app.models.quality import QualityRule


@dataclass(frozen=True)
class RuleExecutionResult:
    """Normalized outcome of a single rule, ready to persist as QualityRuleResult."""

    rule_id: int
    status: RuleResultStatus
    checked_rows: int | None = None
    failed_rows: int | None = None
    failed_percent: Decimal | None = None
    details: dict[str, Any] = field(default_factory=dict)


def _to_percent(failed: int, checked: int) -> Decimal:
    if checked <= 0:
        return Decimal("0.00")
    pct = (Decimal(failed) / Decimal(checked)) * Decimal("100")
    return pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _build_gx_expectation(rule: QualityRule) -> Any:
    """Map a single-table QualityRule to a Great Expectations Expectation object."""
    params = rule.params or {}
    col = rule.column_name

    match RuleType(rule.rule_type):
        case RuleType.NOT_NULL:
            return gx.expectations.ExpectColumnValuesToNotBeNull(column=col)
        case RuleType.UNIQUE:
            return gx.expectations.ExpectColumnValuesToBeUnique(column=col)
        case RuleType.DATA_TYPE:
            return gx.expectations.ExpectColumnValuesToBeOfType(
                column=col,
                type_=params["expected_type"],
            )
        case RuleType.ACCEPTED_VALUES:
            return gx.expectations.ExpectColumnValuesToBeInSet(
                column=col,
                value_set=params["allowed_values"],
            )
        case RuleType.NUMERIC_RANGE:
            return gx.expectations.ExpectColumnValuesToBeBetween(
                column=col,
                min_value=params.get("min_value"),
                max_value=params.get("max_value"),
            )
        case RuleType.SCHEMA:
            return gx.expectations.ExpectTableColumnsToMatchSet(
                column_set=params["expected_columns"],
                exact_match=params.get("exact_match", False),
            )
        case _:
            raise ValueError(f"Rule type {rule.rule_type!r} is not a GX expectation")


def _to_json_safe(value: Any) -> Any:
    """Convert pandas/numpy/Decimal values from GX into plain JSON-serializable types."""
    if value is None:
        return None
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_to_json_safe(v) for v in value]
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "item"):
        return _to_json_safe(value.item())
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _run_gx_rule(rule: QualityRule, df: pd.DataFrame) -> RuleExecutionResult:
    """Validate a DataFrame against one Great Expectations expectation."""
    context = gx.get_context(mode="ephemeral")
    data_source = context.data_sources.add_pandas(name="pandas_src")
    data_asset = data_source.add_dataframe_asset(name="table_asset")
    batch_def = data_asset.add_batch_definition_whole_dataframe("whole")
    batch = batch_def.get_batch(batch_parameters={"dataframe": df})

    expectation = _build_gx_expectation(rule)
    validation = batch.validate(expectation)
    res = validation.result or {}

    checked = int(res.get("element_count", len(df)))
    if "unexpected_count" in res:
        failed = int(res["unexpected_count"])
    else:
        # Table-level expectations (e.g. schema) don't emit unexpected_count.
        failed = 0 if validation.success else checked

    failed = min(failed, checked)
    status = RuleResultStatus.PASSED if validation.success else RuleResultStatus.FAILED

    return RuleExecutionResult(
        rule_id=rule.id,
        status=status,
        checked_rows=checked,
        failed_rows=failed,
        failed_percent=_to_percent(failed, checked),
        details={
            "expectation": type(expectation).__name__,
            "sample_unexpected": _to_json_safe(res.get("partial_unexpected_list", [])[:10]),
            "observed_value": _to_json_safe(res.get("observed_value")),
        },
    )


def _run_referential_integrity(
    rule: QualityRule,
    con: duckdb.DuckDBPyConnection,
    schema: str,
    table: str,
) -> RuleExecutionResult:
    """Check that non-null child values exist in the referenced parent table."""
    params = rule.params or {}
    child_col = validate_identifier(rule.column_name or "")
    ref_schema = validate_identifier(params["ref_schema"])
    ref_table = validate_identifier(params["ref_table"])
    ref_col = validate_identifier(params["ref_column"])
    src_schema = validate_identifier(schema)
    src_table = validate_identifier(table)

    checked = con.execute(
        f'SELECT COUNT(*) FROM "{src_schema}"."{src_table}" WHERE "{child_col}" IS NOT NULL'
    ).fetchone()[0]

    failed = con.execute(
        f"""
        SELECT COUNT(*)
        FROM "{src_schema}"."{src_table}" c
        LEFT JOIN "{ref_schema}"."{ref_table}" p
          ON c."{child_col}" = p."{ref_col}"
        WHERE c."{child_col}" IS NOT NULL
          AND p."{ref_col}" IS NULL
        """
    ).fetchone()[0]

    status = RuleResultStatus.PASSED if failed == 0 else RuleResultStatus.FAILED
    return RuleExecutionResult(
        rule_id=rule.id,
        status=status,
        checked_rows=int(checked),
        failed_rows=int(failed),
        failed_percent=_to_percent(int(failed), int(checked)),
        details={"reference": f"{ref_schema}.{ref_table}.{ref_col}"},
    )


def _run_custom_sql(
    rule: QualityRule,
    con: duckdb.DuckDBPyConnection,
    schema: str,
    table: str,
) -> RuleExecutionResult:
    """
    Run a read-only custom SQL rule.

    Expects `params["sql"]` to be a SELECT query returning failing rows.
    """
    sql = (rule.params or {}).get("sql", "").strip().rstrip(";")
    if not sql.lower().startswith("select"):
        raise ValueError("custom_sql rule must be a SELECT query")

    src_schema = validate_identifier(schema)
    src_table = validate_identifier(table)
    checked = con.execute(
        f'SELECT COUNT(*) FROM "{src_schema}"."{src_table}"'
    ).fetchone()[0]
    failed = con.execute(f"SELECT COUNT(*) FROM ({sql}) AS _failing").fetchone()[0]
    failed = min(int(failed), int(checked))

    status = RuleResultStatus.PASSED if failed == 0 else RuleResultStatus.FAILED
    return RuleExecutionResult(
        rule_id=rule.id,
        status=status,
        checked_rows=int(checked),
        failed_rows=failed,
        failed_percent=_to_percent(failed, int(checked)),
        details={"sql": sql},
    )


def execute_rules(
    rules: list[QualityRule],
    *,
    con: duckdb.DuckDBPyConnection,
    df: pd.DataFrame,
    schema: str,
    table: str,
) -> list[RuleExecutionResult]:
    """Execute all enabled rules for a single dataset, isolating per-rule errors."""
    results: list[RuleExecutionResult] = []
    for rule in rules:
        try:
            rule_type = RuleType(rule.rule_type)
            if rule_type == RuleType.REFERENTIAL_INTEGRITY:
                results.append(_run_referential_integrity(rule, con, schema, table))
            elif rule_type == RuleType.CUSTOM_SQL:
                results.append(_run_custom_sql(rule, con, schema, table))
            else:
                results.append(_run_gx_rule(rule, df))
        except Exception as exc:
            results.append(
                RuleExecutionResult(
                    rule_id=rule.id,
                    status=RuleResultStatus.ERROR,
                    details={"error": str(exc)},
                )
            )
    return results