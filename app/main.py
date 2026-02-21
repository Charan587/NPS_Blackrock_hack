"""FastAPI application implementing the auto-saving challenge endpoints."""

from __future__ import annotations

import resource
import threading
import time
from typing import List

from fastapi import FastAPI, HTTPException

from app.constants import INDEX_ANNUAL_RATE, NPS_ANNUAL_RATE
from app.models import (
    ExpenseInput,
    KPeriod,
    PPeriod,
    PerformanceResponse,
    QPeriod,
    ReturnsRequest,
    ReturnsResponse,
    TransactionFilterRequest,
    TransactionFilterResponse,
    TransactionValidatorRequest,
    TransactionValidatorResponse,
)
from app.services import (
    apply_temporal_rules,
    build_filtered_transactions,
    build_performance_time,
    build_transactions,
    calculate_returns_by_k_periods,
    classify_expenses,
    classify_parsed_transactions,
    decimal_to_float,
    sum_remainders_by_k_periods,
    to_decimal,
    validate_period_ranges,
)

APP_START = time.perf_counter()

app = FastAPI(
    title="BlackRock Auto-Saving Challenge API",
    version="1.0.0",
)


def _raise_bad_request(error: Exception) -> None:
    """Raise a user-facing HTTP 422 for domain validation errors."""
    raise HTTPException(status_code=422, detail=str(error)) from error


def _rss_to_mb(rss: int) -> float:
    """Convert RSS to MB handling Linux (KB) and macOS (bytes) semantics."""
    if rss > 10_000_000:
        return rss / (1024 * 1024)
    return rss / 1024


def _prepare_transactions_with_periods(
    expenses: List[ExpenseInput], q_periods: List[QPeriod], p_periods: List[PPeriod], k_periods: List[KPeriod]
):
    """Validate periods and return valid parsed transactions plus invalid raw expenses."""
    validate_period_ranges(q_periods, p_periods, k_periods)
    valid_expenses, invalid_expenses = classify_expenses(expenses)
    parsed_transactions = build_transactions(valid_expenses)
    adjusted = apply_temporal_rules(parsed_transactions, q_periods, p_periods)
    return adjusted, parsed_transactions, invalid_expenses


@app.post("/blackrock/challenge/v1/transactions:parse")
def parse_transactions(expenses: List[ExpenseInput]) -> List[dict]:
    """Build parsed transactions from raw expenses."""
    try:
        transactions = build_transactions(expenses)
    except Exception as error:  # pragma: no cover - framework boundary
        _raise_bad_request(error)
    return [transaction.model_dump() for transaction in transactions]


@app.post("/blackrock/challenge/v1/transactions:validator", response_model=TransactionValidatorResponse)
def validate_transactions(request: TransactionValidatorRequest) -> TransactionValidatorResponse:
    """Validate parsed transactions and return valid, invalid, and duplicates."""
    if request.wage < 0:
        _raise_bad_request(ValueError("Wage cannot be negative"))

    valid, invalid, duplicates = classify_parsed_transactions(request.transactions)
    return TransactionValidatorResponse(valid=valid, invalid=invalid, duplicates=duplicates)


@app.post("/blackrock/challenge/v1/transactions:filter", response_model=TransactionFilterResponse)
def filter_transactions(request: TransactionFilterRequest) -> TransactionFilterResponse:
    """Apply q/p rules and return valid transactions with k-period membership."""
    if request.wage < 0:
        _raise_bad_request(ValueError("Wage cannot be negative"))
    try:
        adjusted, _, invalid_expenses = _prepare_transactions_with_periods(request.transactions, request.q, request.p, request.k)
    except Exception as error:
        _raise_bad_request(error)

    valid = build_filtered_transactions(adjusted, request.k)
    return TransactionFilterResponse(valid=valid, invalid=invalid_expenses)


def _build_returns_response(request: ReturnsRequest, is_nps: bool) -> ReturnsResponse:
    """Generate returns response for either NPS or index investments."""
    if request.wage < 0:
        _raise_bad_request(ValueError("Wage cannot be negative"))
    if request.inflation < 0:
        _raise_bad_request(ValueError("Inflation cannot be negative"))
    if request.age < 0:
        _raise_bad_request(ValueError("Age cannot be negative"))
    try:
        adjusted, original_parsed, invalid_expenses = _prepare_transactions_with_periods(
            request.transactions, request.q, request.p, request.k
        )
    except Exception as error:
        _raise_bad_request(error)

    if invalid_expenses:
        # Returns endpoints are strict because negative/invalid transactions should not influence projections.
        invalid_messages = ", ".join(item.message for item in invalid_expenses)
        _raise_bad_request(ValueError(f"Invalid transactions present: {invalid_messages}"))

    k_amounts = sum_remainders_by_k_periods(adjusted, request.k)
    savings = calculate_returns_by_k_periods(
        k_periods=request.k,
        k_amounts=k_amounts,
        age=request.age,
        wage=request.wage,
        inflation=request.inflation,
        annual_rate=NPS_ANNUAL_RATE if is_nps else INDEX_ANNUAL_RATE,
        include_tax_benefit=is_nps,
    )

    total_amount = sum(to_decimal(item.amount) for item in original_parsed)
    total_ceiling = sum(to_decimal(item.ceiling) for item in original_parsed)
    return ReturnsResponse(
        totalTransactionAmount=decimal_to_float(total_amount),
        totalCeiling=decimal_to_float(total_ceiling),
        savingsByDates=savings,
    )


@app.post("/blackrock/challenge/v1/returns:nps", response_model=ReturnsResponse)
def calculate_nps_returns(request: ReturnsRequest) -> ReturnsResponse:
    """Calculate projected real returns for NPS investment option."""
    return _build_returns_response(request, is_nps=True)


@app.post("/blackrock/challenge/v1/returns:index", response_model=ReturnsResponse)
def calculate_index_returns(request: ReturnsRequest) -> ReturnsResponse:
    """Calculate projected real returns for index fund investment option."""
    return _build_returns_response(request, is_nps=False)


@app.get("/blackrock/challenge/v1/performance", response_model=PerformanceResponse)
def performance() -> PerformanceResponse:
    """Report API runtime metrics for uptime, memory and thread count."""
    uptime = time.perf_counter() - APP_START
    usage = resource.getrusage(resource.RUSAGE_SELF)
    memory_mb = _rss_to_mb(usage.ru_maxrss)
    return PerformanceResponse(
        time=build_performance_time(uptime),
        memory=f"{memory_mb:.2f} MB",
        threads=threading.active_count(),
    )

