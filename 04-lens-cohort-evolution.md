# Spec: Lens 3 — How Does Customer Cohort Behavior Evolve?

## Purpose

Lens 3 tracks how a single acquisition cohort's behavior changes as customers
age. It answers: do customers buy more or less frequently over time? Does their
spend per order increase or decrease? How quickly does a cohort's active
customer count decay?

This is the lens that reveals lifecycle patterns — the natural rhythm of
retention and spend evolution in a non-contractual setting.

---

## Key Concepts

### Cohort

A group of customers who made their first purchase in the same time window.
The `cohort_grain` config parameter controls granularity (quarter, month, or
year). Sourced from `customer_first_purchase.cohort_quarter` (or cohort_year).

### Tenure

The number of periods elapsed since a cohort's acquisition period. Tenure 0
is the acquisition period itself. Tenure 1 is the next period, and so on.
Sourced from `period_cohort_summary.tenure_periods`.

### Active Rate (Retention)

The percentage of a cohort's original members who transact in a given tenure
period. This is NOT survival-curve retention (which would require them to be
active in every intervening period). A customer who skips tenure 1 but buys
again at tenure 3 counts as active at tenure 3.

```
active_rate(cohort, tenure) = active_customers(cohort, tenure)
                             / cohort_size(cohort)
```

---

## Analysis 3.1: Retention Curves

For each cohort, plot the active rate at each tenure period.

### SQL Query

```sql
SELECT
    pcs.cohort_quarter,
    pcs.tenure_periods,
    pcs.active_customers,
    cs.num_customers_acquired,
    ROUND(100.0 * pcs.active_customers / cs.num_customers_acquired, 1)
        AS active_rate_pct
FROM period_cohort_summary pcs
JOIN cohort_size cs ON pcs.cohort_quarter = cs.cohort_quarter
ORDER BY pcs.cohort_quarter, pcs.tenure_periods;
```

### Chart: Retention Curves (Multi-Line)

- **Type:** Line chart with one line per cohort.
- **X-axis:** Tenure (periods since acquisition). Label as "Quarters since
  first purchase" (or months/years per config).
- **Y-axis:** Active rate (% of original cohort).
- **Lines:** One per cohort. Use a sequential color palette (older cohorts
  lighter, newer cohorts darker) so the chart remains readable with many
  cohorts.
- **Tenure 0:** Always 100% by definition — include it as the starting point.
  Note that in practice, tenure 0 is close to but not exactly 100% because
  some customers' first purchase falls outside the cohort's calendar period
  boundary. If this happens, normalize tenure 0 to 100%.
- **Limit:** Show at most 12–16 cohorts to keep the chart readable. If more
  cohorts exist, show the most recent 12 and provide a full data table.
- **File:** `charts/lens3_retention_curves.png`

### Chart: Retention Heatmap

An alternative view: cohorts on rows, tenure on columns, cells colored by
active rate.

- **Type:** Heatmap (seaborn).
- **Rows:** Cohort (earliest at top).
- **Columns:** Tenure periods (0, 1, 2, ...).
- **Cell values:** Active rate % (annotated in each cell).
- **Color scale:** Sequential (dark = high retention, light = low).
- **File:** `charts/lens3_retention_heatmap.png`

### Key Patterns to Flag

The report should note:

1. **The "tenure 1 cliff"** — the drop from tenure 0 to tenure 1 is typically
   the steepest. Call out the average first-period retention rate.
2. **Stabilization** — do retention curves flatten out at later tenures? If so,
   at what level? This suggests a "core" of loyal customers.
3. **Variability across cohorts** — are some cohorts retaining dramatically
   better or worse? (This is a preview of Lens 4.)

---

## Analysis 3.2: Revenue Per Customer Evolution

Track how the average revenue per active customer changes across tenure for
each cohort.

### SQL Query

Uses `period_cohort_summary.avg_revenue_per_customer` directly.

```sql
SELECT
    cohort_quarter,
    tenure_periods,
    ROUND(avg_revenue_per_customer, 2) AS avg_revenue_per_active_customer,
    ROUND(avg_orders_per_customer, 2) AS avg_orders_per_active_customer,
    ROUND(avg_order_value, 2) AS avg_order_value
FROM period_cohort_summary
ORDER BY cohort_quarter, tenure_periods;
```

### Charts

Three line charts, same structure as the retention curves but different y-axis:

1. **Revenue per active customer by tenure**
   - Y-axis: Average revenue per active customer in that period.
   - File: `charts/lens3_revenue_per_customer.png`

2. **Orders per active customer by tenure**
   - Y-axis: Average number of orders per active customer.
   - File: `charts/lens3_orders_per_customer.png`

3. **Average order value by tenure**
   - Y-axis: AOV.
   - File: `charts/lens3_aov_by_tenure.png`

### Key Patterns to Flag

1. **Increasing spend among survivors** — it's common for revenue per *active*
   customer to increase with tenure, because low-value customers lapse and
   the surviving pool skews toward heavier buyers. The report should note this
   and explicitly caution that it does NOT mean individual customers are
   spending more over time. It's a composition effect.

2. **AOV trends** — does AOV increase with tenure (customers trading up to
   higher-value items) or stay flat? Genuine AOV growth is a positive signal.

3. **Order frequency trends** — do repeat buyers increase their frequency over
   time, or does it plateau?

---

## Analysis 3.3: Cohort Revenue Contribution Over Tenure

Track the total revenue generated by each cohort at each tenure period, which
combines retention and per-customer spend.

### SQL Query

```sql
SELECT
    cohort_quarter,
    tenure_periods,
    cohort_revenue,
    cohort_orders,
    active_customers
FROM period_cohort_summary
ORDER BY cohort_quarter, tenure_periods;
```

### Chart: Cohort Revenue Decay

- **Type:** Line chart, one line per cohort.
- **X-axis:** Tenure periods.
- **Y-axis:** Total cohort revenue in that period.
- **Alternative Y-axis:** Index to tenure 0 = 100 for easier cross-cohort
  comparison regardless of cohort size.
- **File:** `charts/lens3_cohort_revenue_decay.png`

This chart shows the combined effect of retention decay and per-customer spend
evolution. It answers: "How quickly does the revenue stream from a new cohort
diminish?"

---

## Analysis 3.4: Repeat Purchase Timing

For each cohort, compute the time-to-second-purchase distribution.

### SQL Query

```sql
WITH second_purchase AS (
    SELECT
        t.customer_id,
        fp.cohort_quarter,
        MIN(t.transaction_date) AS second_purchase_date,
        fp.first_purchase_date,
        DATEDIFF('day', fp.first_purchase_date,
            MIN(t.transaction_date)) AS days_to_second
    FROM {{ transactions_table }} t
    JOIN customer_first_purchase fp
        ON t.customer_id = fp.customer_id
    WHERE t.transaction_date > fp.first_purchase_date
    GROUP BY t.customer_id, fp.cohort_quarter, fp.first_purchase_date
)
SELECT
    cohort_quarter,
    COUNT(*) AS repeat_buyers,
    ROUND(AVG(days_to_second), 0) AS avg_days_to_second,
    PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY days_to_second)
        AS p25_days,
    PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY days_to_second)
        AS median_days,
    PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY days_to_second)
        AS p75_days
FROM second_purchase
GROUP BY cohort_quarter
ORDER BY cohort_quarter;
```

**Dialect notes:**
- DuckDB/Snowflake: `PERCENTILE_CONT` syntax as shown.
- BigQuery: `APPROX_QUANTILES(days_to_second, 100)[OFFSET(50)]` for median,
  or use `PERCENTILE_CONT(days_to_second, 0.5) OVER ()` with a subquery.

### Chart: Time-to-Second-Purchase Distribution

- **Type:** Histogram for an example cohort (the most recent mature cohort),
  plus a summary table across all cohorts.
- **X-axis:** Days since first purchase (0–365, binned in 30-day intervals).
- **Y-axis:** Number of customers who made their second purchase in that bin.
- **File:** `charts/lens3_time_to_second_purchase.png`

---

## Report Template: `output/03_cohort_evolution.md`

```markdown
# Lens 3: How Does Customer Cohort Behavior Evolve?

**Cohort grain:** {{ cohort_grain }}
**Analysis period:** {{ analysis_start }} to {{ analysis_end }}
**Number of cohorts:** {{ num_cohorts }}

## Retention Curves

![Retention curves](charts/lens3_retention_curves.png)

{{ retention_narrative }}

### Retention Table

{{ retention_heatmap_table }}

![Retention heatmap](charts/lens3_retention_heatmap.png)

## Revenue Per Active Customer

![Revenue per customer by tenure](charts/lens3_revenue_per_customer.png)

{{ revenue_per_customer_narrative }}

## Order Frequency by Tenure

![Orders per customer](charts/lens3_orders_per_customer.png)

## Average Order Value by Tenure

![AOV by tenure](charts/lens3_aov_by_tenure.png)

{{ aov_narrative }}

## Cohort Revenue Over Time

![Cohort revenue decay](charts/lens3_cohort_revenue_decay.png)

{{ cohort_revenue_narrative }}

## Time to Second Purchase

![Time to second purchase](charts/lens3_time_to_second_purchase.png)

{{ repeat_timing_table }}

{{ repeat_timing_narrative }}
```

---

## Implementation Notes

### Cohort Truncation

Only include cohorts that have had enough time to develop meaningful tenure
data. A cohort acquired in the most recent period will only have tenure 0
data, which isn't useful for evolution analysis. Apply a minimum tenure filter:

```python
min_tenure_periods = 2  # At least 2 periods of history required
max_tenure_at_end = (analysis_end - cohort_start) / period_length
# Exclude cohorts where max_tenure_at_end < min_tenure_periods
```

### Normalizing Tenure 0

Some customers may be assigned to a cohort quarter but make their actual first
purchase late in that quarter. Their "tenure 0" period is effectively shorter
than a full quarter. For retention calculations, this is fine (tenure 0 is
100% by definition). For revenue and order metrics at tenure 0, note in the
report that tenure 0 values may be understated for some cohorts because not
all customers had the full period.

### Chart Readability with Many Cohorts

If there are more than 12 quarterly cohorts (3+ years of data), the line
charts become cluttered. Solutions:

1. Show only every other cohort or group by year.
2. Use the heatmap as the primary view and line charts for selected cohorts.
3. Add a "selected cohorts" parameter to the config.

Default behavior: show all cohorts in the heatmap, show the 8 most recent
complete cohorts in line charts.
