"""Pydantic request and response models for the challenge API."""

from typing import List

from pydantic import BaseModel, Field


class ExpenseInput(BaseModel):
    """Input expense transaction with date and amount."""

    date: str = Field(..., description="Timestamp in format YYYY-MM-DD HH:mm:ss")
    amount: float = Field(..., description="Expense amount")


class ParsedTransaction(ExpenseInput):
    """Transaction enriched with ceiling and remanent values."""

    ceiling: float = Field(..., description="Rounded amount to next multiple of 100")
    remanent: float = Field(..., description="Amount invested from the expense")


class InvalidTransaction(ParsedTransaction):
    """Invalid parsed transaction plus validation error message."""

    message: str


class InvalidExpense(ExpenseInput):
    """Invalid expense plus validation error message."""

    message: str


class QPeriod(BaseModel):
    """Fixed remanent override period."""

    fixed: float
    start: str
    end: str


class PPeriod(BaseModel):
    """Extra remanent addition period."""

    extra: float
    start: str
    end: str


class KPeriod(BaseModel):
    """Evaluation period used to aggregate remanents."""

    start: str
    end: str


class TransactionValidatorRequest(BaseModel):
    """Request payload for transaction validator endpoint."""

    wage: float
    transactions: List[ParsedTransaction]


class TransactionValidatorResponse(BaseModel):
    """Response payload for transaction validator endpoint."""

    valid: List[ParsedTransaction]
    invalid: List[InvalidTransaction]
    duplicates: List[ParsedTransaction]


class TransactionFilterRequest(BaseModel):
    """Request payload for temporal filtering endpoint."""

    q: List[QPeriod] = Field(default_factory=list)
    p: List[PPeriod] = Field(default_factory=list)
    k: List[KPeriod] = Field(default_factory=list)
    wage: float
    transactions: List[ExpenseInput]


class FilteredTransaction(ParsedTransaction):
    """Valid transaction after temporal rules are applied."""

    inKPeriod: bool


class TransactionFilterResponse(BaseModel):
    """Response payload for temporal filtering endpoint."""

    valid: List[FilteredTransaction]
    invalid: List[InvalidExpense]


class ReturnsRequest(BaseModel):
    """Request payload for NPS/index returns endpoints."""

    age: int
    wage: float
    inflation: float
    q: List[QPeriod] = Field(default_factory=list)
    p: List[PPeriod] = Field(default_factory=list)
    k: List[KPeriod] = Field(default_factory=list)
    transactions: List[ExpenseInput]


class SavingsByDate(BaseModel):
    """Investment result for a single k-period."""

    start: str
    end: str
    amount: float
    profit: float
    taxBenefit: float
    realValue: float


class ReturnsResponse(BaseModel):
    """Response payload for returns endpoints."""

    totalTransactionAmount: float
    totalCeiling: float
    savingsByDates: List[SavingsByDate]


class PerformanceResponse(BaseModel):
    """Response payload for runtime performance endpoint."""

    time: str
    memory: str
    threads: int

