# Customer-Base Audit Pipeline

An automated implementation of the Customer-Base Audit framework from
*The Customer-Base Audit: The First Step on the Journey to Customer Centricity*
by Peter Fader, Bruce G.S. Hardie, and Michael Ross (Wharton School Press, 2022).

This pipeline reads transaction-level data from a SQL database (DuckDB for local
development; Snowflake or BigQuery for production), runs five analytical "lenses"
against the customer base, and produces a set of markdown reports with embedded
charts as static PNG images.

---

## What Is a Customer-Base Audit?

A customer-base audit is a systematic review of customers' buying behavior using
transaction data. It answers five questions — each corresponding to a "lens":

| Lens | Question | Key Output |
|------|----------|------------|
| 1 — Heterogeneity | How different are our customers? | Distributions of orders, revenue, margin per customer; decile analysis |
| 2 — Period Change | What changed since last period? | Multiplicative decomposition of revenue change; waterfall of drivers |
| 3 — Cohort Evolution | How does cohort behavior evolve over time? | Retention curves, spend evolution, repeat-rate trajectories per cohort |
| 4 — Cohort Comparison | How do cohorts compare to each other? | Cross-cohort benchmarks on the same metrics at the same tenure |
| 5 — Customer Health (C3) | How healthy is the overall customer base? | Customer Cohort Charts stacking cohort activity over calendar time |

A sixth module reintroduces the **product dimension** — which categories acquire,
retain, and cross-sell the best customers.

---

## Architecture

```
┌─────────────┐      ┌──────────────┐      ┌──────────────┐      ┌────────────┐
│  Data Source │─────▶│  SQL Queries  │─────▶│ Python Logic │─────▶│  Markdown  │
│  (DB / CSV)  │      │  (per lens)   │      │ (transforms, │      │  + PNG     │
└─────────────┘      └──────────────┘      │  charts)     │      │  reports   │
                                            └──────────────┘      └────────────┘
```

### Components

1. **`config/audit_config.yaml`** — All parameters: DB connection, date ranges,
   cohort granularity, active-customer definition, output paths.

2. **`src/data_generator.py`** — Synthetic data generator for testing. Produces
   a realistic non-contractual retail dataset and loads it into DuckDB.

3. **`src/db.py`** — Thin database abstraction. Connects to DuckDB locally or
   Snowflake/BigQuery in production. Exposes `run_query(sql) -> DataFrame`.

4. **`src/lenses/`** — One module per lens (`lens_1_heterogeneity.py`, etc.).
   Each module:
   - Contains the SQL queries as strings (parameterized by config values).
   - Runs them via `db.run_query()`.
   - Performs any Python-side transforms (percentile bucketing, decompositions).
   - Generates charts via matplotlib/seaborn → PNG files.
   - Renders a markdown report from a template.

5. **`src/report.py`** — Orchestrator. Runs all lenses in sequence, collects
   outputs, writes the final set of markdown files + charts to `output/`.

6. **`output/`** — Generated reports land here:
   ```
   output/
   ├── 00_summary.md
   ├── 01_heterogeneity.md
   ├── 02_period_change.md
   ├── 03_cohort_evolution.md
   ├── 04_cohort_comparison.md
   ├── 05_customer_health.md
   ├── 06_product_dimension.md
   └── charts/
       ├── lens1_revenue_distribution.png
       ├── lens1_decile_table.png
       ├── ...
   ```

---

## Tech Stack

| Layer | Tool | Notes |
|-------|------|-------|
| Database (dev) | DuckDB | Local, zero-config, reads parquet/CSV directly |
| Database (prod) | Snowflake or BigQuery | SQL is written in portable subset; dialect-specific notes in each lens spec |
| Language | Python 3.10+ | |
| Data manipulation | pandas | For post-query transforms |
| Charting | matplotlib + seaborn | Static PNGs embedded in markdown |
| Config | PyYAML | Reads `audit_config.yaml` |
| CLI | argparse or click | `python -m cba --config config/audit_config.yaml` |

---

## Usage

```bash
# 1. Generate synthetic test data (DuckDB)
python -m cba.data_generator --config config/audit_config.yaml

# 2. Run the full audit
python -m cba --config config/audit_config.yaml

# 3. Run a single lens
python -m cba --config config/audit_config.yaml --lens 1

# 4. Output lands in output/ by default (configurable)
```

---

## Configuration

See `config/audit_config.yaml` for the full schema. Key parameters:

```yaml
database:
  engine: duckdb                    # duckdb | snowflake | bigquery
  path: data/retail.duckdb          # DuckDB file path (dev only)
  # snowflake_account: ...          # Production connection details
  # bigquery_project: ...

schema:
  transactions_table: transactions
  customer_id_col: customer_id
  transaction_date_col: transaction_date
  revenue_col: revenue
  margin_col: margin                # Optional; revenue used if absent
  product_category_col: category    # Optional; enables Lens 6
  quantity_col: quantity            # Optional

time:
  analysis_start: "2019-01-01"
  analysis_end: "2024-12-31"
  period_grain: quarter             # quarter | month | year
  cohort_grain: quarter             # How to bucket acquisition cohorts
  current_period: "2024-Q4"
  prior_period: "2024-Q3"

active_customer:
  # In non-contractual settings, "active" = transacted within this window.
  recency_window_days: 365
  # Alternative: recency_window_periods: 4 (4 quarters)

output:
  dir: output
  chart_format: png
  chart_dpi: 150
```

---

## Spec Documents

Detailed implementation specs for each component live in `specs/`:

| File | Covers |
|------|--------|
| `specs/00-data-model.md` | Input schema, the Data Cube concept, derived tables |
| `specs/01-data-generator.md` | Synthetic data generator requirements |
| `specs/02-lens-heterogeneity.md` | Lens 1 — customer distribution analysis |
| `specs/03-lens-period-change.md` | Lens 2 — period-over-period decomposition |
| `specs/04-lens-cohort-evolution.md` | Lens 3 — within-cohort lifecycle tracking |
| `specs/05-lens-cohort-comparison.md` | Lens 4 — cross-cohort benchmarking |
| `specs/06-lens-health-c3.md` | Lens 5 — Customer Cohort Charts |
| `specs/07-product-dimension.md` | Product-level analysis |
| `specs/08-output-format.md` | Markdown templates and chart standards |

---

## Design Principles

1. **SQL-first.** Heavy aggregation happens in the database. Python handles
   distribution math, decomposition algebra, and chart rendering — not row-level
   joins on millions of transactions.

2. **Configurable, not hardcoded.** Every threshold (recency window, cohort grain,
   period boundaries) comes from `audit_config.yaml`.

3. **Idempotent.** Running the pipeline twice with the same config produces
   identical output. No side effects beyond writing to `output/`.

4. **Lens independence.** Each lens can run standalone. They share the same
   base queries (customer-level summary, cohort assignments) but don't depend
   on each other's output.

5. **Portable SQL.** Queries use ANSI SQL where possible. Dialect-specific
   functions (e.g., `DATE_TRUNC`, `QUARTER()`) are noted with Snowflake/BigQuery
   alternatives in comments.
