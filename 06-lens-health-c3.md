# Spec: Lens 5 — How Healthy Is Our Customer Base?

## Purpose

Lens 5 integrates insights from all previous lenses into a single holistic
view of customer-base health using **Customer Cohort Charts (C3)**. Where
Lenses 3 and 4 track cohorts by tenure, C3 maps cohorts onto calendar time,
showing how the business's total active customer count (and revenue) is
composed of contributions from each acquisition cohort.

This is the most strategically important lens — it shows whether the business
is sustainably growing by retaining old cohorts while adding new ones, or
whether it's on a "treadmill" of replacing churned customers with expensive
new acquisition.

---

## Analysis 5.1: The C3 Chart — Active Customers

The signature visualization of the Customer-Base Audit. A stacked area (or
stacked bar) chart where:

- **X-axis:** Calendar period (quarter/month/year).
- **Y-axis:** Total active customers.
- **Stacks:** Each layer represents one acquisition cohort's active customers
  in that calendar period.
- The oldest cohort is at the bottom, newest at the top.

### SQL Query

```sql
SELECT
    pcs.period,
    pcs.cohort_quarter,
    pcs.active_customers,
    cs.num_customers_acquired AS original_cohort_size,
    ROUND(100.0 * pcs.active_customers / cs.num_customers_acquired, 1)
        AS cohort_retention_pct
FROM period_cohort_summary pcs
JOIN cohort_size cs ON pcs.cohort_quarter = cs.cohort_quarter
ORDER BY pcs.period, pcs.cohort_quarter;
```

### Python Pivot

```python
# Pivot for stacked chart: rows = periods, columns = cohorts, values = active_customers
pivot = df.pivot_table(
    index='period',
    columns='cohort_quarter',
    values='active_customers',
    fill_value=0
)
# Sort columns chronologically (oldest cohort first for bottom-up stacking)
pivot = pivot[sorted(pivot.columns)]
```

### Chart Specification

- **Type:** Stacked area chart (preferred) or stacked bar chart.
- **X-axis:** Calendar period.
- **Y-axis:** Active customer count.
- **Color palette:** Sequential or diverging — older cohorts in cooler/lighter
  colors, newer cohorts in warmer/darker colors. Each cohort gets a distinct
  shade.
- **Legend:** Show cohort labels. If too many cohorts (>12), group older cohorts
  or use a truncated legend with "Others (pre-2020)" as the bottom layer.
- **Annotations:** Label total active customers at each period along the top
  edge of the chart.
- **File:** `charts/lens5_c3_customers.png`

### Key Patterns to Flag

1. **Healthy growth:** Each new cohort adds a layer on top, while older layers
   thin gradually but remain visible. The total grows steadily.

2. **Treadmill:** Older cohort layers shrink rapidly. Total customer count
   stays flat or grows only because new cohorts keep backfilling. The business
   is acquiring to replace, not to grow.

3. **Acceleration:** If newer cohort layers are thicker than older ones at the
   same calendar point, acquisition is ramping up. Check Lens 4 to see if
   quality is holding.

4. **Deceleration:** Newer layers are thinner at the top. Acquisition is
   slowing. If older layers are also thinning, the base is shrinking.

---

## Analysis 5.2: The C3 Chart — Revenue

Same structure as 5.1, but stacking revenue instead of customer counts.

### SQL Query

```sql
SELECT
    period,
    cohort_quarter,
    cohort_revenue,
    cohort_orders,
    active_customers
FROM period_cohort_summary
ORDER BY period, cohort_quarter;
```

### Chart Specification

- Same layout as the customer C3.
- **Y-axis:** Revenue (in currency).
- **File:** `charts/lens5_c3_revenue.png`

### Key Insight

Compare the customer C3 and revenue C3 side by side. If older cohort layers
contribute a disproportionately larger share of revenue than of customers,
it confirms the Lens 1 finding that long-tenured customers are more valuable
per head. This is the retained-customer premium.

---

## Analysis 5.3: Cohort Share Table

A numeric companion to the C3 charts. For each calendar period, show what
percentage of total active customers (and revenue) comes from each cohort.

### SQL Query

```sql
SELECT
    period,
    cohort_quarter,
    active_customers,
    cohort_revenue,
    ROUND(100.0 * active_customers
        / SUM(active_customers) OVER (PARTITION BY period), 1)
        AS pct_of_customers,
    ROUND(100.0 * cohort_revenue
        / SUM(cohort_revenue) OVER (PARTITION BY period), 1)
        AS pct_of_revenue
FROM period_cohort_summary
ORDER BY period, cohort_quarter;
```

### Output Table

Pivoted with periods as columns and cohorts as rows (or the reverse, whichever
is more readable given the number of periods/cohorts). Include a "Total" row.

---

## Analysis 5.4: Health Indicators Summary

Synthesize the C3 data into a small set of headline health metrics.

### Metrics to Compute

| Metric | Definition | Healthy Range |
|--------|-----------|--------------|
| **New customer share** | % of current-period active customers from the current-period cohort | 20–40% (higher = over-reliant on acquisition) |
| **Mature cohort share** | % of current-period active customers from cohorts 2+ years old | 15–30% (higher = strong retention base) |
| **Revenue dependency ratio** | Revenue from cohorts acquired in last 12 months / Total revenue | < 50% ideally; > 70% is a warning |
| **Net customer growth** | (Active customers in current period - Active in prior period) / Active in prior period | Positive = growing |
| **Acquisition efficiency trend** | Cohort size trend (are we acquiring more or fewer customers per period?) | Stable or growing |
| **Retention health** | Average T4 retention across last 4 cohorts vs. first 4 cohorts | Stable or improving |

### Python Computation

```python
def compute_health_indicators(period_cohort_df, cohort_size_df, config):
    current = config['current_period']
    current_data = period_cohort_df[period_cohort_df['period'] == current]

    total_customers = current_data['active_customers'].sum()
    total_revenue = current_data['cohort_revenue'].sum()

    # New customer share
    current_cohort = current_data[
        current_data['cohort_quarter'] == current
    ]
    new_share = current_cohort['active_customers'].sum() / total_customers

    # Mature cohort share (2+ years old)
    mature_cutoff = current - pd.DateOffset(years=2)
    mature = current_data[current_data['cohort_quarter'] <= mature_cutoff]
    mature_share = mature['active_customers'].sum() / total_customers

    # Revenue dependency
    recent_cutoff = current - pd.DateOffset(years=1)
    recent_revenue = current_data[
        current_data['cohort_quarter'] > recent_cutoff
    ]['cohort_revenue'].sum()
    dependency = recent_revenue / total_revenue

    return {
        'new_customer_share': new_share,
        'mature_cohort_share': mature_share,
        'revenue_dependency_ratio': dependency,
        # ... etc
    }
```

### Output: Health Scorecard

```
| Indicator                  | Value  | Assessment |
|----------------------------|--------|------------|
| New customer share         | 34%    | Normal     |
| Mature cohort share        | 22%    | Healthy    |
| Revenue dependency (< 1yr) | 48%    | Normal     |
| Net customer growth        | +5.6%  | Growing    |
| T4 retention trend         | -3.2pp | Declining  |
```

The "Assessment" column uses simple threshold logic:

```python
def assess(metric, value):
    thresholds = {
        'new_customer_share': [(0.4, 'High'), (0.2, 'Normal'), (0, 'Low')],
        'mature_cohort_share': [(0.25, 'Strong'), (0.1, 'Normal'), (0, 'Weak')],
        'revenue_dependency_ratio': [(0.7, 'Warning'), (0.5, 'Normal'),
                                     (0, 'Healthy')],
        # ...
    }
    for threshold, label in thresholds[metric]:
        if value >= threshold:
            return label
```

---

## Analysis 5.5: Trailing Cohort Summary

For the executive summary, produce a compact table showing each cohort's
lifecycle in one row.

### SQL Query

```sql
SELECT
    cs.cohort_quarter,
    cs.num_customers_acquired,

    -- Tenure 0 metrics
    t0.avg_revenue_per_customer AS t0_avg_revenue,
    t0.avg_order_value AS t0_aov,

    -- Retention at key tenure points
    ROUND(100.0 * t1.active_customers / cs.num_customers_acquired, 1)
        AS t1_retention,
    ROUND(100.0 * t4.active_customers / cs.num_customers_acquired, 1)
        AS t4_retention,

    -- Cumulative revenue per acquired customer
    cum.cumulative_rev_per_acquired

FROM cohort_size cs
LEFT JOIN period_cohort_summary t0
    ON cs.cohort_quarter = t0.cohort_quarter AND t0.tenure_periods = 0
LEFT JOIN period_cohort_summary t1
    ON cs.cohort_quarter = t1.cohort_quarter AND t1.tenure_periods = 1
LEFT JOIN period_cohort_summary t4
    ON cs.cohort_quarter = t4.cohort_quarter AND t4.tenure_periods = 4
LEFT JOIN (
    SELECT
        cohort_quarter,
        ROUND(SUM(cohort_revenue) / MAX(cs2.num_customers_acquired), 2)
            AS cumulative_rev_per_acquired
    FROM period_cohort_summary pcs2
    JOIN cohort_size cs2 ON pcs2.cohort_quarter = cs2.cohort_quarter
    GROUP BY pcs2.cohort_quarter, cs2.num_customers_acquired
) cum ON cs.cohort_quarter = cum.cohort_quarter
ORDER BY cs.cohort_quarter;
```

---

## Report Template: `output/05_customer_health.md`

```markdown
# Lens 5: How Healthy Is Our Customer Base?

**Analysis period:** {{ analysis_start }} to {{ analysis_end }}

## Health Scorecard

{{ health_scorecard_table }}

{{ health_narrative }}

## Customer Cohort Chart (C3) — Active Customers

![C3 Customers](charts/lens5_c3_customers.png)

{{ c3_customers_narrative }}

## Customer Cohort Chart (C3) — Revenue

![C3 Revenue](charts/lens5_c3_revenue.png)

{{ c3_revenue_narrative }}

## Cohort Share Over Time

{{ cohort_share_table }}

## Cohort Lifecycle Summary

{{ trailing_cohort_table }}

{{ trailing_cohort_narrative }}
```

---

## Implementation Notes

### Stacked Area Chart in Matplotlib

```python
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(14, 7))

periods = pivot.index
cohort_labels = pivot.columns
values = [pivot[col].values for col in cohort_labels]

ax.stackplot(periods, *values, labels=cohort_labels, alpha=0.85)
ax.set_xlabel('Period')
ax.set_ylabel('Active Customers')
ax.legend(loc='upper left', fontsize=8, ncol=2)
plt.xticks(rotation=45)
plt.tight_layout()
plt.savefig('charts/lens5_c3_customers.png', dpi=config['chart_dpi'])
```

For large numbers of cohorts (>12), consider grouping the oldest cohorts into
an "Other (pre-YYYY)" bucket to keep the chart readable.

### Color Palette for Cohorts

Use `matplotlib.cm.get_cmap('tab20')` or a custom sequential palette. The key
requirement is that adjacent cohorts are visually distinguishable. For
quarterly data over 6 years (24 cohorts), `tab20` plus `tab20b` provides
enough distinct colors.

### Side-by-Side C3 Display

The customer C3 and revenue C3 are most powerful when viewed together. In the
markdown report, place them sequentially. If the output were HTML, they'd be
side by side — but for markdown with embedded PNGs, stacking vertically is the
only reliable option.

Consider generating a combined figure with two subplots:

```python
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 12), sharex=True)
# ax1: customer C3
# ax2: revenue C3
```

File: `charts/lens5_c3_combined.png`
