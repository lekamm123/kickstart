"""Synthetic transaction CSV analysis (P1, spec 8.2).

Schema: date,category,amount,transaction_type[,description[,transaction_id]]
Sign convention: ``amount`` is a positive magnitude; ``transaction_type`` is
``debit`` (expense) or ``credit`` (income/refund). Credits are never counted
as expenses. Duplicate transaction IDs are rejected. Rows are bounded by
``max_csv_rows`` and validated individually; malformed rows are reported,
not silently dropped.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.errors import AppValidationError
from app.guardrails.pii import mask_pii


class TransactionRow(BaseModel):
    """One validated transaction row."""

    model_config = ConfigDict(extra="forbid")

    date: date
    category: str = Field(min_length=1, max_length=60)
    amount: Decimal = Field(gt=0)
    transaction_type: str  # "debit" | "credit", validated at parse time
    description: str | None = Field(default=None, max_length=200)
    transaction_id: str | None = Field(default=None, max_length=64)


class CategoryTotal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    total: Decimal
    transaction_count: int


class MonthlyTotal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: str  # YYYY-MM
    expenses: Decimal
    credits: Decimal


class TransactionAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row_count: int
    total_expenses: Decimal
    total_credits: Decimal
    categories: list[CategoryTotal] = Field(default_factory=list)
    monthly: list[MonthlyTotal] = Field(default_factory=list)
    rejected_rows: list[dict[str, Any]] = Field(default_factory=list)


def parse_transactions_csv(
    csv_text: str,
    *,
    max_rows: int = 1000,
) -> list[TransactionRow]:
    """Parse and validate CSV text. Raises AppValidationError with row numbers."""
    if not csv_text.strip():
        raise AppValidationError("CSV content is empty")

    reader = csv.DictReader(io.StringIO(csv_text))
    required = {"date", "category", "amount", "transaction_type"}
    if reader.fieldnames is None or not required.issubset({f.strip() for f in reader.fieldnames}):
        raise AppValidationError(
            f"CSV header must contain at least {sorted(required)}",
        )

    errors: list[str] = []
    rows: list[TransactionRow] = []
    seen_ids: dict[str, int] = {}

    for idx, raw in enumerate(reader, start=2):  # header is line 1
        if len(rows) >= max_rows:
            raise AppValidationError(f"CSV exceeds maximum of {max_rows} data rows")

        raw = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in raw.items()}
        line_no = idx

        def _err(msg: str, *, line: int = line_no) -> None:
            errors.append(f"row {line}: {msg}")

        # date
        try:
            d = datetime.strptime(str(raw["date"]), "%Y-%m-%d").date()
        except (KeyError, ValueError):
            _err("invalid or missing date (expected YYYY-MM-DD)")
            continue
        # amount
        try:
            amount = Decimal(str(raw["amount"]))
        except (KeyError, InvalidOperation):
            _err("invalid or missing amount")
            continue
        if not amount.is_finite() or amount <= 0:
            _err(f"amount must be a positive finite number, got {amount}")
            continue
        # transaction type
        ttype = str(raw.get("transaction_type", "")).lower()
        if ttype not in ("debit", "credit"):
            _err(f"transaction_type must be 'debit' or 'credit', got {ttype!r}")
            continue
        # category
        category = str(raw.get("category", ""))
        if not category:
            _err("empty category")
            continue
        # transaction id (optional) — duplicates rejected
        tid = raw.get("transaction_id") or None
        if tid:
            if tid in seen_ids:
                _err(f"duplicate transaction_id {tid} (first seen at row {seen_ids[tid]})")
                continue
            seen_ids[tid] = idx

        rows.append(
            TransactionRow(
                date=d,
                category=mask_pii(category),  # shown in the summary
                amount=amount,
                transaction_type=ttype,
                description=raw.get("description") or None,
                transaction_id=tid,
            )
        )

    if errors:
        raise AppValidationError(
            "CSV validation failed",
            details={"row_errors": errors},
        )
    return rows


def analyze_transactions(rows: list[TransactionRow]) -> TransactionAnalysis:
    """Aggregate categories and monthly totals. Credits are never expenses."""
    categories: dict[str, Decimal] = {}
    cat_counts: dict[str, int] = {}
    monthly: dict[str, dict[str, Decimal]] = {}
    total_expenses = Decimal("0")
    total_credits = Decimal("0")

    for row in rows:
        month_key = row.date.strftime("%Y-%m")
        bucket = monthly.setdefault(month_key, {"expenses": Decimal("0"), "credits": Decimal("0")})
        if row.transaction_type == "debit":
            total_expenses += row.amount
            categories[row.category] = categories.get(row.category, Decimal("0")) + row.amount
            cat_counts[row.category] = cat_counts.get(row.category, 0) + 1
            bucket["expenses"] += row.amount
        else:
            total_credits += row.amount
            bucket["credits"] += row.amount

    return TransactionAnalysis(
        row_count=len(rows),
        total_expenses=total_expenses,
        total_credits=total_credits,
        categories=[
            CategoryTotal(
                category=c,
                total=t,
                transaction_count=cat_counts[c],
            )
            for c, t in sorted(categories.items(), key=lambda kv: -kv[1])
        ],
        monthly=[
            MonthlyTotal(
                month=m,
                expenses=v["expenses"],
                credits=v["credits"],
            )
            for m, v in sorted(monthly.items())
        ],
        rejected_rows=[],
    )
