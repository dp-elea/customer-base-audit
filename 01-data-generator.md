# Spec: Synthetic Data Generator

## Overview

`src/data_generator.py` generates a realistic non-contractual retail dataset
and loads it into a DuckDB database. The generated data should exhibit the
statistical patterns that the five lenses are designed to detect — heterogeneity,
seasonality, cohort-level retention decay, and cross-cohort quality variation.

This is a development/testing tool. It is NOT part of the production pipeline.

---

## Usage

```bash
python -m cba.data_generator --config config/audit_config.yaml

# Override defaults:
python -m cba.data_generator \
    --config config/audit_config.yaml \
    --num-customers 50000 \
    --start-date 2019-01-01 \
    --end-date 2024-12-31 \
    --seed 42
```

**Output:** A DuckDB file at the path specified in `audit_config.yaml`
(`database.path`), containing a single `transactions` table matching the
schema defined in `specs/00-data-model.md`.

---

## Requirements

### R1: Realistic Customer Heterogeneity

Customer behavior must NOT be normally distributed. Real retail data has a
heavy right tail — a small fraction of customers drives most of the revenue.

**Implementation:**

- **Purchase frequency** follows a Gamma-Poisson (negative binomial) mixture.
  Each customer has a latent purchase rate λ drawn from a Gamma distribution:
  ```
  λ_i ~ Gamma(shape=0.5, scale=2.0)
  ```
  Then the number of purchases in a period is:
  ```
  purchases_i ~ Poisson(λ_i × period_length_days / 365)
  ```
  This produces the classic "long tail" where most customers buy 1–2 times
  and a few buy 20+ times.

- **Average order value (AOV)** follows a log-normal distribution:
  ```
  log(AOV_i) ~ Normal(mean=3.5, std=0.8)
  ```
  This gives a median AOV around $33 with a right tail up to $200+.

- **Per-transaction revenue** varies around the customer's AOV:
  ```
  revenue_ij ~ LogNormal(log(AOV_i), 0.3)
  ```

### R2: Cohort-Level Acquisition Patterns

New customers should be acquired over time with realistic variation:

- **Base acquisition rate** of ~500 new customers per quarter.
- **Growth trend**: slight upward trend (2–5% per quarter) to simulate a
  growing business.
- **Seasonal spikes**: Q4 acquisitions should be 30–50% higher (holiday season).
- **One acquisition quality shift**: starting in a configurable year (default:
  2022), new cohorts should have a 15–20% lower average purchase rate. This
  simulates a common real-world pattern (e.g., a shift to paid acquisition
  channels that bring lower-quality customers). Lenses 3 and 4 should detect
  this.

### R3: Retention / Repeat Purchase Decay

In non-contractual settings, customers don't explicitly churn — they just
stop buying. The generator should model this as:

- After each purchase, a customer has a probability `p_alive` of remaining
  "alive" (i.e., eligible to purchase again). This probability varies by
  customer and is drawn from:
  ```
  p_alive_i ~ Beta(alpha=1.5, beta=0.8)
  ```
  This gives most customers a high survival probability per purchase, but
  a meaningful fraction will drop off quickly.

- **Tenure decay**: The inter-purchase interval grows over time. A customer's
  expected gap between purchases is:
  ```
  gap_i = base_gap_i × (1 + 0.05 × purchase_number)
  ```
  where `base_gap_i = 365 / (λ_i × frequency_scale)`.

- The combination of per-purchase dropout and lengthening gaps produces the
  retention curves that Lens 3 is designed to visualize.

### R4: Product Categories

Generate 6–10 product categories with the following structure:

| Category | Share of Transactions | AOV Multiplier | Notes |
|----------|----------------------|----------------|-------|
| Core A | 30% | 1.0× | Staple category, high repeat |
| Core B | 20% | 1.2× | Second staple |
| Accessory | 15% | 0.4× | Low-AOV add-on |
| Premium | 8% | 3.0× | High-AOV, low frequency |
| Seasonal | 10% | 0.8× | Q4-heavy (50% of its volume in Q4) |
| New (2022+) | 5% | 1.5× | Only appears after 2022; tests product launch detection |
| Clearance | 7% | 0.3× | Low margin (10% vs 40% avg) |
| Gift | 5% | 1.8× | Q4-heavy, often first purchase category |

- Each transaction is assigned a category based on weighted random selection.
- A customer's first purchase has a higher probability of being in "Core A",
  "Gift", or "Seasonal" (acquisition categories).
- Subsequent purchases shift toward "Accessory" and "Core B" (cross-sell).

### R5: Margin Data

Generate margin as a function of category:

| Category | Margin % of Revenue |
|----------|-------------------|
| Core A | 40% |
| Core B | 45% |
| Accessory | 55% |
| Premium | 50% |
| Seasonal | 35% |
| New | 60% |
| Clearance | 10% |
| Gift | 42% |

Add per-transaction noise: `margin_ij = revenue_ij × margin_pct × U(0.85, 1.15)`

### R6: Seasonality

- Q4 volume should be ~40% higher than average.
- Q1 should be ~15% lower (post-holiday dip).
- Q2 and Q3 are approximately average.
- Implement as a multiplier on daily purchase probability.

### R7: Transaction IDs and Multi-Item Orders

- 70% of transactions are single-item orders.
- 25% are 2–3 item orders.
- 5% are 4+ item orders (up to 8).
- Each item in a multi-item order gets its own row in the transactions table,
  sharing the same `transaction_id`.
- Items within an order can span different categories.

---

## Output Schema

The generated table must exactly match this schema:

```sql
CREATE TABLE transactions (
    transaction_id  VARCHAR,   -- e.g., 'TXN-00000001'
    customer_id     VARCHAR,   -- e.g., 'CUST-00001'
    transaction_date DATE,
    category        VARCHAR,   -- e.g., 'Core A', 'Premium'
    sku             VARCHAR,   -- e.g., 'SKU-0042'
    quantity        INTEGER,
    revenue         DECIMAL(10,2),
    margin          DECIMAL(10,2)
);
```

### SKU Generation

- Generate 200–500 SKUs distributed across categories.
- Each category has 20–80 SKUs.
- SKU popularity within a category follows a Zipf distribution (a few SKUs
  dominate, most are rarely purchased).

---

## Validation Checks

After generation, the script should print summary statistics and sanity checks:

```
=== Synthetic Data Summary ===
Date range:           2019-01-01 to 2024-12-31
Total transactions:   ~1.2M rows
Total orders:         ~850K
Unique customers:     ~50,000
Unique SKUs:          ~350

Revenue distribution:
  Top 10% of customers: ~55-65% of revenue  (target: heavy right tail)
  Top 1% of customers:  ~15-25% of revenue

Cohort sizes (quarterly):
  2019-Q1: ~450   ... 2024-Q4: ~750  (should show growth + Q4 spikes)

Repeat purchase rate:
  Overall: ~35-45% of customers make 2+ purchases
  12-month retention: ~20-30% of a cohort active in year 2

Categories:
  Core A: ~30% of transactions
  ...

Margin:
  Overall margin %: ~38-42%
  Clearance margin %: ~8-12%
```

If any metric falls outside its expected range, print a warning but don't fail
(the ranges are approximate).

---

## Implementation Notes

### Random Seed

All random number generation must use a configurable seed (default: 42) for
reproducibility. Use `numpy.random.Generator` (not the legacy `np.random`
global state).

### Performance

For 50K customers over 6 years, expect ~1–2M transaction rows. The generator
should complete in under 60 seconds. Use vectorized NumPy operations where
possible rather than Python loops over individual customers.

**Recommended approach:**

1. Generate all customer-level parameters (λ, AOV, p_alive, cohort) as arrays.
2. For each customer, generate purchase dates using a while-loop over
   inter-purchase gaps (this is inherently sequential per customer but can be
   parallelized with `multiprocessing` if needed).
3. Once all purchase dates are generated, assign categories, SKUs, quantities,
   and revenues in vectorized batch operations.
4. Write to DuckDB using `duckdb.from_df()` or `INSERT INTO ... SELECT FROM df`.

### Dependencies

- `numpy` (random generation)
- `pandas` (DataFrame assembly)
- `duckdb` (write to database)

No additional packages should be required.

---

## CLI Interface

```
usage: python -m cba.data_generator [-h] --config CONFIG
                                     [--num-customers N]
                                     [--start-date YYYY-MM-DD]
                                     [--end-date YYYY-MM-DD]
                                     [--seed SEED]

Options:
  --config CONFIG       Path to audit_config.yaml (required)
  --num-customers N     Number of unique customers (default: 50000)
  --start-date DATE     First possible transaction date (default: from config)
  --end-date DATE       Last possible transaction date (default: from config)
  --seed SEED           Random seed (default: 42)
```

The generator reads `database.path` from the config to know where to write the
DuckDB file. It creates the file if it doesn't exist and drops/recreates the
`transactions` table if it does.
