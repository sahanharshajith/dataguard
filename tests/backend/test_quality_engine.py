"""Unit tests for the Great Expectations rule runner and quality scoring."""

from decimal import Decimal

import duckdb
import pytest

from app.models.enums import QualityDimension, RuleResultStatus, RuleType, Severity
from app.models.quality import QualityRule
from app.quality.runner import RuleExecutionResult, execute_rules
from app.quality.scoring import compute_scores


def _make_rule(
    rule_id: int,
    rule_type: RuleType,
    dimension: QualityDimension,
    column_name: str | None = None,
    params: dict | None = None,
) -> QualityRule:
    return QualityRule(
        id=rule_id,
        dataset_id=1,
        name=f"rule_{rule_id}_{rule_type.value}",
        rule_type=rule_type.value,
        column_name=column_name,
        params=params or {},
        dimension=dimension.value,
        severity=Severity.HIGH.value,
        is_enabled=True,
    )


@pytest.fixture()
def sample_duckdb():
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA staging")
    con.execute("CREATE TABLE staging.customers (customer_id BIGINT)")
    con.execute("INSERT INTO staging.customers VALUES (10), (20)")

    con.execute("CREATE TABLE staging.orders (order_id BIGINT, customer_id BIGINT, status VARCHAR, total DOUBLE)")
    con.execute(
        """
        INSERT INTO staging.orders VALUES
            (1, 10, 'completed', 50.0),
            (2, 20, 'pending', 120.0),
            (3, 99, 'unknown_status', -5.0),
            (3, NULL, 'completed', 10.0)
        """
    )
    yield con
    con.close()


def test_execute_rules_detects_failures_and_isolates_errors(sample_duckdb):
    df = sample_duckdb.execute("SELECT * FROM staging.orders").df()
    rules = [
        _make_rule(1, RuleType.NOT_NULL, QualityDimension.COMPLETENESS, "customer_id"),
        _make_rule(2, RuleType.UNIQUE, QualityDimension.UNIQUENESS, "order_id"),
        _make_rule(
            3,
            RuleType.ACCEPTED_VALUES,
            QualityDimension.VALIDITY,
            "status",
            {"allowed_values": ["completed", "pending"]},
        ),
        _make_rule(
            4,
            RuleType.NUMERIC_RANGE,
            QualityDimension.VALIDITY,
            "total",
            {"min_value": 0, "max_value": 1000},
        ),
        _make_rule(
            5,
            RuleType.REFERENTIAL_INTEGRITY,
            QualityDimension.CONSISTENCY,
            "customer_id",
            {"ref_schema": "staging", "ref_table": "customers", "ref_column": "customer_id"},
        ),
        _make_rule(
            6,
            RuleType.CUSTOM_SQL,
            QualityDimension.VALIDITY,
            None,
            {"sql": "SELECT * FROM staging.orders WHERE total < 0"},
        ),
        # Invalid custom_sql (not a SELECT) should become ERROR without crashing the run.
        _make_rule(
            7,
            RuleType.CUSTOM_SQL,
            QualityDimension.VALIDITY,
            None,
            {"sql": "DELETE FROM staging.orders"},
        ),
    ]

    results = {
        r.rule_id: r
        for r in execute_rules(rules, con=sample_duckdb, df=df, schema="staging", table="orders")
    }

    assert results[1].status == RuleResultStatus.FAILED
    assert results[1].failed_rows == 1
    assert results[2].status == RuleResultStatus.FAILED
    assert results[3].status == RuleResultStatus.FAILED
    assert results[4].status == RuleResultStatus.FAILED
    assert results[5].status == RuleResultStatus.FAILED
    assert results[5].failed_rows == 1  # customer_id 99 is missing from customers
    assert results[6].status == RuleResultStatus.FAILED
    assert results[6].failed_rows == 1
    assert results[7].status == RuleResultStatus.ERROR


def test_compute_scores_handles_partial_and_empty_dimensions():
    rules = [
        _make_rule(1, RuleType.NOT_NULL, QualityDimension.COMPLETENESS, "customer_id"),
        _make_rule(2, RuleType.NUMERIC_RANGE, QualityDimension.VALIDITY, "total"),
    ]
    results = [
        RuleExecutionResult(
            rule_id=1,
            status=RuleResultStatus.PASSED,
            checked_rows=100,
            failed_rows=0,
            failed_percent=Decimal("0.00"),
        ),
        RuleExecutionResult(
            rule_id=2,
            status=RuleResultStatus.FAILED,
            checked_rows=100,
            failed_rows=10,
            failed_percent=Decimal("10.00"),
        ),
    ]

    scores = compute_scores(rules, results)
    assert scores.completeness_score == Decimal("100.00")
    assert scores.validity_score == Decimal("90.00")
    assert scores.uniqueness_score is None
    assert scores.consistency_score is None
    # Active dimensions (completeness=100, validity=90) with equal weights -> 95.00
    assert scores.quality_score == Decimal("95.00")