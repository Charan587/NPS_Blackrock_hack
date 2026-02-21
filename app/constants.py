"""Constants used by the auto-saving challenge API."""

from decimal import Decimal

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
ROUNDING_UNIT = Decimal("100")

NPS_ANNUAL_RATE = Decimal("0.0711")
INDEX_ANNUAL_RATE = Decimal("0.1449")
DEFAULT_RETIREMENT_AGE = 60
POST_RETIREMENT_YEARS = 5
MAX_NPS_DEDUCTION = Decimal("200000")

