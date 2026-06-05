# Spec: Lens 4 — Comparing and Contrasting Cohort Performance

## Purpose

Lens 3 tracks one cohort over time. Lens 4 flips the perspective: it compares
multiple cohorts at the *same tenure point*. This answers whether the quality
of newly acquired customers is improving or deteriorating — a question that
period-level metrics (Lens 2) can't answer because they mix cohort effects
with lifecycle effects.

If a business shifted its acquisition strategy (e.g., ramped up paid channels,
expanded into new markets, ran aggressive discount campaigns), Lens 4 will
reveal whether those changes brought in better or worse customers.

---

## Key Concept: Same-Tenure Comparison

Comparing 2020-Q1 cohort at tenure 4 vs. 2021-Q1 cohort at tenure 4 is a
fair comparison — both groups have had the same amount of time to develop.
Comparing 2020-Q1 at tenure 4 vs. 2023-Q1 at tenure 1 is NOT fair (the newer
cohort hasn't had time to develop).

All analyses in this lens align cohorts by tenure, not by calendar period.

---

## Analysis 4.1: Cross-Cohort Retention Benchmark

For a fixed set of tenure points, compare retention rates across cohorts.

### SQL Query

```sql
SELECT
    pcs.cohort_quarter,
    cs.num_customers_acquired AS cohort_size,
    pcs.tenure_periods,
    pcs.active_customers,
    ROUND(100.0 * pcs.active_customers / cs.num_customers_acquired, 1)
        AS active_rate_pct
FROM period_cohort_summary pcs
JOIN cohort_size cs ON pcs.cohort_quarter = cs.cohort_quarter
WHERE pcs.tenure_periods IN (1, 2, 4, 8)  -- Key tenure checkpoints
ORDER BY pcs.tenure_periods, pcs.cohort_quarter;
```

### Output Table

Pivot so that rows are cohorts and columns are tenure checkpoints:

```
| Cohort   | Size  | T1 Retention | T2 Retention | T4 Retention | T8 Retention |
|----------|-------|-------------|-------------|-------------|-------------|
| 2019-Q1  | 450   | 32.2%       | 24.1%       | 18.5%       | 14.2%       |
| 2019-Q2  | 420   | 33.8%       | 25.0%       | 19.1%       | 14.8%       |
| ...      |       |             |             |             |             |
| 2022-Q1  | 580   | 26.1%       | 18.3%       | 12.7%       | —           |
| 2022-Q2  | 550   | 24.5%       | 17.0%       | 11.9%       | —           |
| ...      |       |             |             |             |             |
```

Cells with "—" indicate the cohort hasn't reached that tenure yet.

### Chart: Retention at Fixed Tenure Over Time

- **Type:** Line chart with one line per tenure checkpoint.
- **X-axis:** Cohort acquisition quarter (chronological).
- **Y-axis:** Active rate % at that tenure.
- **Lines:** T1, T2, T4, T8 (each a different line).
- **Purpose:** Shows whether retention at each checkpoint is trending up or
  down across successive cohorts.
- **File:** `charts/lens4_retention_trend.png`

### Chart: Cohort Size Over Time

- **Type:** Bar chart.
- **X-axis:** Cohort quarter.
- **Y-axis:** Number of customers acquired.
- **Purpose:** Context for interpretation — a drop in retention quality
  concurrent with a spike in cohort size often indicates lower-quality
  acquisition channels.
- **File:** `charts/lens4_cohort_sizes.png`

---

## Analysis 4.2: Cross-Cohort Revenue Benchmark

Same structure as 4.1, but comparing revenue metrics at the same tenure.

### SQL Query

```sql
SELECT
    pcs.cohort_quarter,
    pcs.tenure_periods,
    ROUND(avg_revenue_per_customer, 2) AS avg_revenue,
    ROUND(avg_orders_per_customer, 2) AS avg_orders,
    ROUND(avg_order_value, 2) AS avg_aov,
    ROUND(cohort_revenue / cs.num_customers_acquired, 2)
        AS revenue_per_acquired_customer
FROM period_cohort_summary pcs
JOIN cohort_size cs ON pcs.cohort_quarter = cs.cohort_quarter
WHERE pcs.tenure_periods IN (0, 1, 2, 4)
ORDER BY pcs.tenure_periods, pcs.cohort_quarter;
```

### Key Metric: Revenue Per Acquired Customer

`avg_revenue_per_customer` only counts active customers in the denominator.
`revenue_per_acquired_customer` uses the full original cohort size as the
denominator, combining retention and spend into a single "cohort value"
metric. This is the most holistic comparison:

```
Revenue per acquired customer = Cohort revenue at tenure T
                              / Original cohort size
```

### Charts

1. **Revenue per acquired customer by cohort at fixed tenures**
   - Same layout as the retention trend chart.
   - Y-axis: Revenue per acquired customer ($).
   - Lines: T0, T1, T2, T4.
   - File: `charts/lens4_revenue_per_acquired.png`

2. **AOV by cohort at fixed tenures**
   - Y-axis: Average order value ($).
   - File: `charts/lens4_aov_trend.png`

3. **Orders per active customer by cohort at fixed tenures**
   - Y-axis: Avg orders per active customer.
   - File: `charts/lens4_frequency_trend.png`

---

## Analysis 4.3: Multiplicative Decomposition Across Cohorts

Apply the decomposition from Lens 2 to explain cross-cohort differences.

For each cohort at a fixed tenure (e.g., tenure 1), decompose the revenue per
acquired customer:

```
Revenue per acquired   = Active rate
customer (tenure T)      × Orders per active customer
                         × Revenue per order
```

### Python Computation

```python
def cohort_decomposition(cohort_data: pd.DataFrame, tenure: int) -> pd.DataFrame:
    """
    cohort_data has columns: cohort_quarter, tenure_periods,
        active_rate, avg_orders_per_customer, avg_order_value,
        revenue_per_acquired_customer
    """
    t = cohort_data[cohort_data['tenure_periods'] == tenure].copy()

    # Index each factor to the first cohort (or a chosen baseline)
    baseline = t.iloc[0]
    t['retention_index'] = t['active_rate'] / baseline['active_rate']
    t['frequency_index'] = (t['avg_orders_per_customer']
                            / baseline['avg_orders_per_customer'])
    t['aov_index'] = t['avg_order_value'] / baseline['avg_order_value']
    t['value_index'] = (t['revenue_per_acquired_customer']
                        / baseline['revenue_per_acquired_customer'])
    return t
```

### Chart: Indexed Decomposition

- **Type:** Multi-line chart.
- **X-axis:** Cohort quarter.
- **Y-axis:** Index (baseline cohort = 1.0).
- **Lines:** Retention index, Frequency index, AOV index, Combined value index.
- **Purpose:** Shows which factor is driving cohort quality changes. If the
  value index is declining but AOV is flat, the problem is retention or
  frequency, not pricing.
- **File:** `charts/lens4_cohort_decomposition.png`

---

## Analysis 4.4: Cumulative Cohort Value

Track cumulative revenue per acquired customer across tenure for each cohort.
This shows the "payback curve" — how quickly each cohort generates value.

### SQL Query

```sql
SELECT
    pcs.cohort_quarter,
    pcs.tenure_periods,
    SUM(pcs.cohort_revenue) OVER (
        PARTITION BY pcs.cohort_quarter
        ORDER BY pcs.tenure_periods
    ) AS cumulative_revenue,
    SUM(pcs.cohort_revenue) OVER (
        PARTITION BY pcs.cohort_quarter
        ORDER BY pcs.tenure_periods
    ) / cs.num_customers_acquired AS cumulative_revenue_per_acquired
FROM period_cohort_summary pcs
JOIN cohort_size cs ON pcs.cohort_quarter = cs.cohort_quarter
ORDER BY pcs.cohort_quarter, pcs.tenure_periods;
```

### Chart: Cumulative Value Curves

- **Type:** Line chart, one line per cohort.
- **X-axis:** Tenure periods.
- **Y-axis:** Cumulative revenue per acquired customer ($).
- **Purpose:** Are recent cohorts accumulating value faster or slower than
  older cohorts at the same age?
- **File:** `charts/lens4_cumulative_value.png`

---

## Report Template: `output/04_cohort_comparison.md`

```markdown
# Lens 4: Comparing and Contrasting Cohort Performance

**Cohort grain:** {{ cohort_grain }}
**Number of cohorts compared:** {{ num_cohorts }}
**Tenure checkpoints:** {{ tenure_checkpoints }}

## Cohort Sizes

![Cohort sizes](charts/lens4_cohort_sizes.png)

{{ cohort_size_narrative }}

## Retention Comparison

{{ retention_pivot_table }}

![Retention trend](charts/lens4_retention_trend.png)

{{ retention_trend_narrative }}

## Revenue Per Acquired Customer

![Revenue per acquired customer](charts/lens4_revenue_per_acquired.png)

{{ revenue_trend_narrative }}

## Decomposition of Cohort Quality

![Decomposition](charts/lens4_cohort_decomposition.png)

{{ decomposition_narrative }}

## Cumulative Cohort Value

![Cumulative value](charts/lens4_cumulative_value.png)

{{ cumulative_narrative }}

## AOV and Frequency Trends

![AOV trend](charts/lens4_aov_trend.png)

![Frequency trend](charts/lens4_frequency_trend.png)

{{ aov_frequency_narrative }}
```

---

## Implementation Notes

### Tenure Checkpoint Selection

The default checkpoints (T1, T2, T4, T8) work for quarterly grain. Adjust
for other grains:

| Grain | Suggested Checkpoints | Meaning |
|-------|----------------------|---------|
| Quarter | 1, 2, 4, 8 | 3mo, 6mo, 1yr, 2yr post-acquisition |
| Month | 1, 3, 6, 12, 24 | Same real-world intervals |
| Year | 1, 2, 3, 5 | 1yr, 2yr, 3yr, 5yr post-acquisition |

Make these configurable in `audit_config.yaml` (add `tenure_checkpoints` list
under `time:`). Fall back to the defaults above if not specified.

### Handling Incomplete Cohorts

Newer cohorts won't have data at later tenure points. The pipeline should:

1. Fill missing tenure points with `NULL` (not zero — zero implies the cohort
   was active but had no customers, which is different from "we don't know yet").
2. In charts, end the line at the last available tenure.
3. In tables, show "—" for unavailable cells.

### Statistical Caution

Small cohorts produce noisy metrics. If a cohort has fewer than 50 customers,
flag it in the report with an asterisk and a note about sample size limitations.
