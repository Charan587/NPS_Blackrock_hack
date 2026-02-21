# BlackRock Auto-Saving Challenge API

Production-grade API implementation for expense-based micro-investing and retirement return projections.

## Features

- Transaction parsing (`ceiling` and `remanent`) with strict timestamp validation
- Transaction validation with valid/invalid/duplicates classification
- Temporal processing for `q` (fixed override), `p` (extra addition), and `k` (evaluation ranges)
- Returns calculation for:
  - `NPS` (7.11% compounded annually + tax benefit)
  - `Index Fund` (14.49% compounded annually)
- Inflation-adjusted real value projections
- Runtime performance endpoint (`time`, `memory`, `threads`)

## API Endpoints

- `POST /blackrock/challenge/v1/transactions:parse`
- `POST /blackrock/challenge/v1/transactions:validator`
- `POST /blackrock/challenge/v1/transactions:filter`
- `POST /blackrock/challenge/v1/returns:nps`
- `POST /blackrock/challenge/v1/returns:index`
- `GET /blackrock/challenge/v1/performance`

## Local Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 6477
```

Server:
- API base: `http://localhost:6477`

## Docker

Build:

```bash
docker build -t blk-hacking-ind-charant-k .
```

Run:

```bash
docker run -d -p 5477:6477 blk-hacking-ind-charant-k
```

Compose:

```bash
docker compose up --build
```

## Tests

```bash
pytest -q
```

Tests are inside `test/` as requested by the challenge.

## Notes on Business Rules

- Date format is strict: `YYYY-MM-DD HH:mm:ss`
- Period ranges are inclusive for both `start` and `end`
- `q` overlap resolution: latest `start`; if tie, first listed period wins
- `p` overlaps are cumulative (sum of all matching extras)
- A transaction can contribute to multiple `k` periods
- NPS tax benefit is returned separately from investment growth

