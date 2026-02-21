"""Core domain services for parsing, validation, temporal processing, and returns."""

from __future__ import annotations

import bisect
import heapq
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from typing import List, Sequence, Tuple

from app.constants import (
    DEFAULT_RETIREMENT_AGE,
    INDEX_ANNUAL_RATE,
    MAX_NPS_DEDUCTION,
    NPS_ANNUAL_RATE,
    POST_RETIREMENT_YEARS,
    ROUNDING_UNIT,
    TIMESTAMP_FORMAT,
)
from app.models import (
    ExpenseInput,
    FilteredTransaction,
    InvalidExpense,
    InvalidTransaction,
    KPeriod,
    PPeriod,
    ParsedTransaction,
    QPeriod,
    SavingsByDate,
)


def parse_timestamp(value: str) -> datetime:
    """Parse and validate a timestamp using the challenge format."""
    return datetime.strptime(value, TIMESTAMP_FORMAT)


def to_decimal(value: float | int | str | Decimal) -> Decimal:
    """Create a Decimal value while avoiding binary floating point artifacts."""
    return Decimal(str(value))


def decimal_to_float(value: Decimal) -> float:
    """Convert Decimal to float with 2-decimal financial rounding."""
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_ceiling_and_remanent(amount: float) -> Tuple[Decimal, Decimal]:
    """Compute the next multiple of 100 and the remanent for a transaction amount."""
    amount_decimal = to_decimal(amount)
    if amount_decimal % ROUNDING_UNIT == 0:
        ceiling = amount_decimal
    else:
        ceiling = (amount_decimal / ROUNDING_UNIT).to_integral_value(rounding=ROUND_CEILING) * ROUNDING_UNIT
    remanent = ceiling - amount_decimal
    return ceiling, remanent


def build_transactions(expenses: Sequence[ExpenseInput]) -> List[ParsedTransaction]:
    """Transform expenses into parsed transactions with calculated ceiling and remanent."""
    parsed: List[ParsedTransaction] = []
    for expense in expenses:
        parse_timestamp(expense.date)
        ceiling, remanent = calculate_ceiling_and_remanent(expense.amount)
        parsed.append(
            ParsedTransaction(
                date=expense.date,
                amount=float(expense.amount),
                ceiling=decimal_to_float(ceiling),
                remanent=decimal_to_float(remanent),
            )
        )
    return parsed


def validate_period_ranges(
    q_periods: Sequence[QPeriod], p_periods: Sequence[PPeriod], k_periods: Sequence[KPeriod]
) -> None:
    """Validate that all periods have start <= end and correct timestamp format."""
    for period in q_periods:
        start = parse_timestamp(period.start)
        end = parse_timestamp(period.end)
        if start > end:
            raise ValueError("Invalid q period: start must be <= end")
        if period.fixed < 0:
            raise ValueError("Invalid q period: fixed cannot be negative")

    for period in p_periods:
        start = parse_timestamp(period.start)
        end = parse_timestamp(period.end)
        if start > end:
            raise ValueError("Invalid p period: start must be <= end")
        if period.extra < 0:
            raise ValueError("Invalid p period: extra cannot be negative")

    for period in k_periods:
        start = parse_timestamp(period.start)
        end = parse_timestamp(period.end)
        if start > end:
            raise ValueError("Invalid k period: start must be <= end")


def validate_parsed_transaction(transaction: ParsedTransaction) -> str | None:
    """Validate a parsed transaction and return an error message if invalid."""
    try:
        parse_timestamp(transaction.date)
    except ValueError:
        return "Invalid date format. Expected YYYY-MM-DD HH:mm:ss"

    if transaction.amount < 0:
        return "Negative amounts are not allowed"
    if transaction.ceiling < 0:
        return "Negative ceiling values are not allowed"
    if transaction.remanent < 0:
        return "Negative remanent values are not allowed"

    expected_ceiling, expected_remanent = calculate_ceiling_and_remanent(transaction.amount)
    if not math.isclose(transaction.ceiling, float(expected_ceiling), abs_tol=1e-2):
        return "Ceiling is inconsistent with amount rounding rule"
    if not math.isclose(transaction.remanent, float(expected_remanent), abs_tol=1e-2):
        return "Remanent is inconsistent with amount and ceiling"

    return None


def classify_parsed_transactions(
    transactions: Sequence[ParsedTransaction],
) -> Tuple[List[ParsedTransaction], List[InvalidTransaction], List[ParsedTransaction]]:
    """Split parsed transactions into valid, invalid, and duplicates."""
    valid: List[ParsedTransaction] = []
    invalid: List[InvalidTransaction] = []
    duplicates: List[ParsedTransaction] = []
    seen_keys: set[Tuple[str, float, float, float]] = set()

    for transaction in transactions:
        key = (transaction.date, transaction.amount, transaction.ceiling, transaction.remanent)
        if key in seen_keys:
            duplicates.append(transaction)
            continue
        seen_keys.add(key)

        error = validate_parsed_transaction(transaction)
        if error:
            invalid.append(InvalidTransaction(**transaction.model_dump(), message=error))
        else:
            valid.append(transaction)

    return valid, invalid, duplicates


def classify_expenses(expenses: Sequence[ExpenseInput]) -> Tuple[List[ExpenseInput], List[InvalidExpense]]:
    """Validate and deduplicate raw expenses by timestamp and amount."""
    valid: List[ExpenseInput] = []
    invalid: List[InvalidExpense] = []
    seen_keys: set[Tuple[str, float]] = set()

    for expense in expenses:
        try:
            parse_timestamp(expense.date)
        except ValueError:
            invalid.append(InvalidExpense(**expense.model_dump(), message="Invalid date format. Expected YYYY-MM-DD HH:mm:ss"))
            continue

        if expense.amount < 0:
            invalid.append(InvalidExpense(**expense.model_dump(), message="Negative amounts are not allowed"))
            continue

        key = (expense.date, expense.amount)
        if key in seen_keys:
            invalid.append(InvalidExpense(**expense.model_dump(), message="Duplicate transaction"))
            continue

        seen_keys.add(key)
        valid.append(expense)

    return valid, invalid


@dataclass(frozen=True)
class _QPeriodInternal:
    """Internal q-period representation with parsed date boundaries."""

    period_id: int
    start_ts: int
    end_ts: int
    fixed: Decimal


@dataclass(frozen=True)
class _PPeriodInternal:
    """Internal p-period representation with parsed date boundaries."""

    period_id: int
    start_ts: int
    end_ts: int
    extra: Decimal


def _to_timestamp_int(value: datetime) -> int:
    """Convert a datetime to integer timestamp seconds for stable ordering."""
    return int(value.timestamp())


def apply_temporal_rules(
    transactions: Sequence[ParsedTransaction], q_periods: Sequence[QPeriod], p_periods: Sequence[PPeriod]
) -> List[ParsedTransaction]:
    """Apply q override and p additive rules to transaction remanents in O((n+q+p)log(q+p))."""
    indexed_transactions = []
    for index, transaction in enumerate(transactions):
        indexed_transactions.append((index, _to_timestamp_int(parse_timestamp(transaction.date)), transaction))
    indexed_transactions.sort(key=lambda item: item[1])

    q_internal = [
        _QPeriodInternal(
            period_id=index,
            start_ts=_to_timestamp_int(parse_timestamp(period.start)),
            end_ts=_to_timestamp_int(parse_timestamp(period.end)),
            fixed=to_decimal(period.fixed),
        )
        for index, period in enumerate(q_periods)
    ]
    q_start_events = sorted(q_internal, key=lambda period: period.start_ts)

    p_internal = [
        _PPeriodInternal(
            period_id=index,
            start_ts=_to_timestamp_int(parse_timestamp(period.start)),
            end_ts=_to_timestamp_int(parse_timestamp(period.end)),
            extra=to_decimal(period.extra),
        )
        for index, period in enumerate(p_periods)
    ]
    p_start_events = sorted(p_internal, key=lambda period: period.start_ts)

    q_active = [False] * len(q_internal)
    p_active = [False] * len(p_internal)

    q_end_heap: list[Tuple[int, int]] = []
    p_end_heap: list[Tuple[int, int]] = []
    q_selection_heap: list[Tuple[int, int, int]] = []

    p_active_extra = Decimal("0")
    q_pointer = 0
    p_pointer = 0

    results: List[ParsedTransaction | None] = [None] * len(transactions)

    for original_index, tx_timestamp, transaction in indexed_transactions:
        while q_pointer < len(q_start_events) and q_start_events[q_pointer].start_ts <= tx_timestamp:
            period = q_start_events[q_pointer]
            q_active[period.period_id] = True
            heapq.heappush(q_end_heap, (period.end_ts, period.period_id))
            heapq.heappush(q_selection_heap, (-period.start_ts, period.period_id, period.period_id))
            q_pointer += 1

        while p_pointer < len(p_start_events) and p_start_events[p_pointer].start_ts <= tx_timestamp:
            period = p_start_events[p_pointer]
            p_active[period.period_id] = True
            heapq.heappush(p_end_heap, (period.end_ts, period.period_id))
            p_active_extra += period.extra
            p_pointer += 1

        while q_end_heap and q_end_heap[0][0] < tx_timestamp:
            _, period_id = heapq.heappop(q_end_heap)
            q_active[period_id] = False

        while p_end_heap and p_end_heap[0][0] < tx_timestamp:
            _, period_id = heapq.heappop(p_end_heap)
            if p_active[period_id]:
                p_active[period_id] = False
                p_active_extra -= p_internal[period_id].extra

        while q_selection_heap and not q_active[q_selection_heap[0][2]]:
            heapq.heappop(q_selection_heap)

        remanent = to_decimal(transaction.remanent)
        if q_selection_heap:
            period_id = q_selection_heap[0][2]
            remanent = q_internal[period_id].fixed

        remanent += p_active_extra
        if remanent < 0:
            remanent = Decimal("0")

        results[original_index] = ParsedTransaction(
            date=transaction.date,
            amount=transaction.amount,
            ceiling=transaction.ceiling,
            remanent=decimal_to_float(remanent),
        )

    return [item for item in results if item is not None]


def _build_prefix_for_k_periods(transactions: Sequence[ParsedTransaction]) -> Tuple[List[int], List[Decimal]]:
    """Build sorted timestamp and prefix sum arrays for fast k-period aggregation."""
    sorted_pairs = sorted(
        ((_to_timestamp_int(parse_timestamp(transaction.date)), to_decimal(transaction.remanent)) for transaction in transactions),
        key=lambda item: item[0],
    )
    timestamps: List[int] = []
    prefix = [Decimal("0")]
    running = Decimal("0")

    for timestamp, remanent in sorted_pairs:
        timestamps.append(timestamp)
        running += remanent
        prefix.append(running)

    return timestamps, prefix


def sum_remainders_by_k_periods(transactions: Sequence[ParsedTransaction], k_periods: Sequence[KPeriod]) -> List[Decimal]:
    """Aggregate remanents for each k period in O(k log n) after prefix construction."""
    timestamps, prefix = _build_prefix_for_k_periods(transactions)
    sums: List[Decimal] = []

    for period in k_periods:
        start = _to_timestamp_int(parse_timestamp(period.start))
        end = _to_timestamp_int(parse_timestamp(period.end))
        left = bisect.bisect_left(timestamps, start)
        right = bisect.bisect_right(timestamps, end)
        sums.append(prefix[right] - prefix[left])

    return sums


def is_in_any_k_period(date_value: str, k_periods: Sequence[KPeriod]) -> bool:
    """Check whether a transaction belongs to at least one k period."""
    if not k_periods:
        return False
    date_ts = _to_timestamp_int(parse_timestamp(date_value))
    for period in k_periods:
        start_ts = _to_timestamp_int(parse_timestamp(period.start))
        end_ts = _to_timestamp_int(parse_timestamp(period.end))
        if start_ts <= date_ts <= end_ts:
            return True
    return False


def build_filtered_transactions(transactions: Sequence[ParsedTransaction], k_periods: Sequence[KPeriod]) -> List[FilteredTransaction]:
    """Attach inKPeriod flags to parsed transactions."""
    output: List[FilteredTransaction] = []
    for transaction in transactions:
        output.append(
            FilteredTransaction(
                **transaction.model_dump(),
                inKPeriod=is_in_any_k_period(transaction.date, k_periods),
            )
        )
    return output


def years_to_invest(age: int) -> int:
    """Return investment duration years given the current age."""
    if age < DEFAULT_RETIREMENT_AGE:
        return DEFAULT_RETIREMENT_AGE - age
    return POST_RETIREMENT_YEARS


def calculate_compound_amount(principal: Decimal, annual_rate: Decimal, years: int) -> Decimal:
    """Calculate annual compounded amount."""
    return principal * ((Decimal("1") + annual_rate) ** years)


def calculate_real_value(nominal_amount: Decimal, inflation_rate_percent: Decimal, years: int) -> Decimal:
    """Calculate inflation-adjusted amount using real value formula."""
    return nominal_amount / ((Decimal("1") + (inflation_rate_percent / Decimal("100"))) ** years)


def calculate_tax(annual_income: Decimal) -> Decimal:
    """Calculate simplified progressive tax based on provided slabs."""
    if annual_income <= Decimal("700000"):
        return Decimal("0")
    if annual_income <= Decimal("1000000"):
        return (annual_income - Decimal("700000")) * Decimal("0.10")
    if annual_income <= Decimal("1200000"):
        return Decimal("30000") + (annual_income - Decimal("1000000")) * Decimal("0.15")
    if annual_income <= Decimal("1500000"):
        return Decimal("60000") + (annual_income - Decimal("1200000")) * Decimal("0.20")
    return Decimal("120000") + (annual_income - Decimal("1500000")) * Decimal("0.30")


def calculate_nps_tax_benefit(annual_income: Decimal, invested_amount: Decimal) -> Decimal:
    """Compute annual NPS tax benefit from deduction impact."""
    deduction_cap = annual_income * Decimal("0.10")
    deduction = min(invested_amount, deduction_cap, MAX_NPS_DEDUCTION)
    return calculate_tax(annual_income) - calculate_tax(annual_income - deduction)


def calculate_returns_by_k_periods(
    *,
    k_periods: Sequence[KPeriod],
    k_amounts: Sequence[Decimal],
    age: int,
    wage: float,
    inflation: float,
    annual_rate: Decimal,
    include_tax_benefit: bool,
) -> List[SavingsByDate]:
    """Create per-k period returns with inflation-adjusted results."""
    years = years_to_invest(age)
    annual_income = to_decimal(wage) * Decimal("12")
    inflation_decimal = to_decimal(inflation)
    results: List[SavingsByDate] = []

    for period, amount in zip(k_periods, k_amounts):
        nominal_value = calculate_compound_amount(amount, annual_rate, years)
        real_value = calculate_real_value(nominal_value, inflation_decimal, years)
        tax_benefit = calculate_nps_tax_benefit(annual_income, amount) if include_tax_benefit else Decimal("0")
        profit = real_value - amount
        results.append(
            SavingsByDate(
                start=period.start,
                end=period.end,
                amount=decimal_to_float(amount),
                profit=decimal_to_float(profit),
                taxBenefit=decimal_to_float(tax_benefit),
                realValue=decimal_to_float(real_value),
            )
        )
    return results


def build_performance_time(uptime_seconds: float) -> str:
    """Format uptime seconds as HH:mm:ss.SSS."""
    duration = timedelta(seconds=uptime_seconds)
    total_seconds = int(duration.total_seconds())
    millis = int((uptime_seconds - math.floor(uptime_seconds)) * 1000)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"

