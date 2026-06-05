# Spec: Data Model

## Overview

This document defines the input schema the pipeline expects, the "Data Cube"
concept from Fader/Hardie/Ross, and the derived tables that the pipeline
materializes before running any lens.

---

## 1. Input Schema: The Transactions Table

The pipeline requires a single source-of-truth table containing one row per
line item (or one row per transaction, depending on granularity). All other
tables are derived from it.

### Required Columns

| Column | Type | Description |
|--------|------|-------------|
| `customer_id` | STRING or INT | Unique, stable customer identifier |
| `transaction_date` | DATE or TIMESTAMP | When the transaction occurred |
| `revenue` | NUMERIC | Net revenue for this line item / transaction |

### Optional Columns (enable additional analyses)

| Column | Type | Description | Used By |
|--------|------|-------------|---------|
| `transaction_id` | STRING or INT | Groups line items into a single order | Lens 1, 2 (order-level aggregation) |
| `margin` | NUMERIC | Gross margin / profit for this line item | All lenses (falls back to revenue if absent) |
| `quantity` | INT | Units purchased | Lens 1 |
| `category` | STRING | Product category or department | Lens 6 (product dimension) |
| `sku` | STRING | Product-level identifier | Lens 6 (optional drill-down) |
| `channel` | STRING | Acquisition or purchase channel | Lens 3, 4 (optional segmentation) |

### Column Name Mapping

The actual column names in the source table may differ. The mapping is defined
in `audit_config.yaml` under `schema:`. The pipeline reads these config values
and injects them into SQL templates. No column names are hardcoded in queries.

### Data Quality Requirements

The pipeline should perform the following checks at startup and fail fast with
a clear error message if any are violated:

1. **No NULL customer IDs.** Rows with NULL `customer_id` are dropped with a
   warning logged (count of dropped rows).
2. **No NULL transaction dates.** Same treatment.
3. **Revenue is numeric and non-NULL.** Rows with NULL revenue are dropped with
   a warning.
4. **Date range sanity.** At least one transaction must fall within the
   configured `analysis_start` / `analysis_end` window.
5. **Customer count sanity.** Warn (don't fail) if fewer than 100 unique
   customers exist — results will be statistically noisy.

---

## 2. The Data Cube

Fader/Hardie/Ross describe customer transaction data as a three-dimensional
cube with axes:

```
        ┌───────────────────────┐
       /│                       /│
      / │       PRODUCT        / │
     /  │     (category,      /  │
    /   │      SKU)          /   │
   ┌───────────────────────┐    │
   │    │                   │    │
   │    │                   │    │   TIME
   │    │                   │    │   (period,
   │    │                   │    │    quarter,
   │    │                   │    │    year)
   │    └───────────────────│────┘
   │   /                    │   /
   │  /      CUSTOMER       │  /
   │ /    (customer_id,     │ /
   │/      cohort)          │/
   └───────────────────────┘
```

Each cell in the cube represents: "What did customer C buy in product category P
during time period T?"

The five lenses slice this cube in different ways:

- **Lens 1** collapses time and product → distribution across customers.
- **Lens 2** collapses product and customer → change across two time periods.
- **Lens 3** groups customers by cohort → evolution over tenure within a cohort.
- **Lens 4** compares across cohorts at the same tenure point.
- **Lens 5** stacks cohorts over calendar time → the C3 chart.
- **Lens 6** reintroduces the product axis.

---

## 3. Derived Tables

Before any lens runs, the pipeline materializes the following derived tables
(as DuckDB tables, or as CTEs/temp tables in Snowflake/BigQuery). These are
shared across lenses.

### 3.1 `customer_first_purchase`

One row per customer. Establishes acquisition date and cohort membership.

```sql
CREATE TABLE customer_first_purchase AS
SELECT
    customer_id,
    MIN(transaction_date) AS first_purchase_date,
    -- Cohort assignment based on configured grain (quarter shown here)
    DATE_TRUNC('quarter', MIN(transaction_date)) AS cohort_quarter,
    EXTRACT(YEAR FROM MIN(transaction_date)) AS cohort_year
FROM {{ transactions_table }}
WHERE transaction_date BETWEEN '{{ analysis_start }}' AND '{{ analysis_end }}'
GROUP BY customer_id;
```

**Dialect notes:**
- DuckDB: `DATE_TRUNC('quarter', date)` works natively.
- Snowflake: identical syntax.
- BigQuery: `DATE_TRUNC(date, QUARTER)` — argument order is reversed.

### 3.2 `customer_period_summary`

One row per customer per period. The workhorse table for most lenses.

```sql
CREATE TABLE customer_period_summary AS
SELECT
    t.customer_id,
    DATE_TRUNC('{{ period_grain }}', t.transaction_date) AS period,
    fp.cohort_quarter,
    fp.cohort_year,

    -- Order-level metrics (if transaction_id available)
    COUNT(DISTINCT {{ transaction_id_col | default('NULL') }})
        AS num_orders,

    -- Transaction-level metrics
    COUNT(*) AS num_transactions,
    SUM(t.revenue) AS total_revenue,
    SUM({{ margin_col | default('t.revenue') }}) AS total_margin,
    SUM({{ quantity_col | default('1') }}) AS total_units,

    -- Derived metrics
    SUM(t.revenue) / NULLIF(
        COUNT(DISTINCT {{ transaction_id_col | default('NULL') }}), 0
    ) AS avg_order_value,

    -- Category breadth (if category column exists)
    COUNT(DISTINCT {{ category_col | default('NULL') }})
        AS num_categories_purchased

FROM {{ transactions_table }} t
JOIN customer_first_purchase fp
    ON t.customer_id = fp.customer_id
WHERE t.transaction_date BETWEEN '{{ analysis_start }}' AND '{{ analysis_end }}'
GROUP BY
    t.customer_id,
    DATE_TRUNC('{{ period_grain }}', t.transaction_date),
    fp.cohort_quarter,
    fp.cohort_year;
```

### 3.3 `customer_lifetime_summary`

One row per customer across the full analysis window. Used by Lens 1 for
cross-customer distributions.

```sql
CREATE TABLE customer_lifetime_summary AS
SELECT
    customer_id,
    cohort_quarter,
    cohort_year,
    COUNT(DISTINCT period) AS num_active_periods,
    SUM(num_orders) AS lifetime_orders,
    SUM(num_transactions) AS lifetime_transactions,
    SUM(total_revenue) AS lifetime_revenue,
    SUM(total_margin) AS lifetime_margin,
    SUM(total_units) AS lifetime_units,
    MAX(period) AS last_active_period,
    AVG(avg_order_value) AS avg_order_value,
    MAX(num_categories_purchased) AS max_categories_purchased
FROM customer_period_summary
GROUP BY customer_id, cohort_quarter, cohort_year;
```

### 3.4 `period_cohort_summary`

One row per cohort per period. Aggregates across customers within a cohort for
a given period. Used by Lenses 3–5.

```sql
CREATE TABLE period_cohort_summary AS
SELECT
    cohort_quarter,
    period,

    -- How many periods since cohort acquisition
    -- (tenure — implementation depends on period_grain)
    DATEDIFF('quarter', cohort_quarter, period) AS tenure_periods,

    COUNT(DISTINCT customer_id) AS active_customers,
    SUM(total_revenue) AS cohort_revenue,
    SUM(total_margin) AS cohort_margin,
    SUM(num_orders) AS cohort_orders,
    AVG(total_revenue) AS avg_revenue_per_customer,
    AVG(num_orders) AS avg_orders_per_customer,
    AVG(avg_order_value) AS avg_order_value

FROM customer_period_summary
GROUP BY cohort_quarter, period,
         DATEDIFF('quarter', cohort_quarter, period);
```

**Dialect notes:**
- DuckDB: `DATEDIFF('quarter', start, end)` works.
- Snowflake: `DATEDIFF(quarter, start, end)` — no quotes around `quarter`.
- BigQuery: `DATE_DIFF(end, start, QUARTER)` — different function name and
  argument order.

### 3.5 `cohort_size`

One row per cohort. The denominator for retention calculations.

```sql
CREATE TABLE cohort_size AS
SELECT
    cohort_quarter,
    COUNT(DISTINCT customer_id) AS num_customers_acquired
FROM customer_first_purchase
GROUP BY cohort_quarter;
```

---

## 4. The Multiplicative Decomposition

This is not a table but an algebraic framework used in Lenses 1 and 2. Total
revenue in any period can be decomposed as:

```
Revenue = Customers × (Orders / Customer) × (Revenue / Order)
```

Or, with margin:

```
Profit = Customers × (Orders / Customer) × (Revenue / Order) × Margin%
```

When comparing two periods, the *change* in revenue can be attributed to changes
in each factor. This is done multiplicatively:

```
Revenue_t / Revenue_t-1 = (Customers_t / Customers_t-1)
                        × (OPC_t / OPC_t-1)
                        × (AOV_t / AOV_t-1)
```

Where:
- `Customers` = number of unique active customers in the period
- `OPC` = orders per customer (frequency)
- `AOV` = average order value (spend per order)

The Python layer computes this decomposition from `customer_period_summary`
aggregated to the period level. The SQL provides the raw aggregates; Python does
the ratio math and produces waterfall charts.

---

## 5. Active Customer Definition

In a non-contractual (retail/e-commerce) setting, there is no explicit churn
event. A customer is considered **active in period P** if they made at least
one transaction during period P. This is implicit in `customer_period_summary`:
if a customer has a row for a period, they were active.

For the "currently active" classification (used in summary stats), a customer
is active if their most recent transaction is within `recency_window_days` of
`analysis_end`:

```sql
SELECT
    customer_id,
    CASE
        WHEN DATEDIFF('day', last_active_period, '{{ analysis_end }}')
             <= {{ recency_window_days }}
        THEN 'active'
        ELSE 'lapsed'
    END AS customer_status
FROM customer_lifetime_summary;
```

The `recency_window_days` parameter defaults to 365 and is configurable. This is
deliberately simple — the book notes that more sophisticated probabilistic models
(BG/NBD, Pareto/NBD) can be layered on later, but the audit intentionally uses
observable behavior rather than model-based estimates.

---

## 6. Implementation Notes

### SQL Templating

All SQL queries use Jinja-style `{{ variable }}` placeholders. The `db.py`
module replaces these with values from `audit_config.yaml` before execution.
Use a lightweight template engine (Python's `str.format()` or `jinja2`).

Do NOT use string concatenation for user-supplied values that could be
injection vectors. Config values (column names, table names, dates) are
controlled by the config file, not by end-user input, so simple string
substitution is acceptable here.

### Table Materialization Strategy

- **DuckDB (dev):** Create actual tables in the DuckDB file. They're fast to
  rebuild and easy to inspect.
- **Snowflake/BigQuery (prod):** Use `CREATE TEMP TABLE` or CTEs depending on
  the size of the data. For large datasets (>10M transactions), temp tables
  are preferred to avoid repeated CTE evaluation.

### Null Handling in Optional Columns

When an optional column (e.g., `margin`, `category`) is not present in the
source data, the config value will be empty or set to a sentinel like `"_none"`.
The SQL template should substitute a safe default:

- Missing `margin` → use `revenue` (assumes 100% margin — clearly flagged in
  the report as "margin data not available; using revenue as proxy").
- Missing `category` → Lens 6 is skipped with a note in the summary report.
- Missing `transaction_id` → `num_orders` equals `num_transactions` (each row
  treated as a separate order).
