# Spec: Lens 2 — What Changed Since Last Period?

## Purpose

Lens 2 compares two consecutive time periods and decomposes the change in
revenue (or margin) into its component drivers. Instead of saying "revenue
grew 5%," this lens explains *why* — was it more customers, more orders per
customer, or higher spend per order?

This uses the multiplicative decomposition framework: any change in total
revenue is the product of changes in its three factors.

---

## Inputs

From `audit_config.yaml`:

- `current_period`: e.g., "2024-Q4"
- `prior_period`: e.g., "2024-Q3"
- `period_grain`: quarter | month | year

Both periods must exist in `customer_period_summary`.

---

## Analysis 2.1: Period-Level Aggregates

### SQL Query

```sql
SELECT
    period,
    COUNT(DISTINCT customer_id) AS active_customers,
    SUM(num_orders) AS total_orders,
    SUM(total_revenue) AS total_revenue,
    SUM(total_margin) AS total_margin,

    -- Derived ratios
    ROUND(SUM(num_orders) * 1.0
        / COUNT(DISTINCT customer_id), 2) AS orders_per_customer,
    ROUND(SUM(total_revenue)
        / NULLIF(SUM(num_orders), 0), 2) AS avg_order_value,
    ROUND(SUM(total_margin)
        / NULLIF(SUM(total_revenue), 0), 4) AS margin_rate

FROM customer_period_summary
WHERE period IN (
    DATE_TRUNC('{{ period_grain }}', '{{ current_period }}'::DATE),
    DATE_TRUNC('{{ period_grain }}', '{{ prior_period }}'::DATE)
)
GROUP BY period
ORDER BY period;
```

### Output Table

```
| Metric               | {{ prior_period }} | {{ current_period }} | Change   | % Change |
|----------------------|--------------------|-----------------------|----------|----------|
| Active customers     | 12,400             | 13,100                | +700     | +5.6%    |
| Total orders         | 18,600             | 20,200                | +1,600   | +8.6%    |
| Total revenue        | $1,240,000         | $1,380,000            | +$140,000| +11.3%   |
| Orders per customer  | 1.50               | 1.54                  | +0.04    | +2.8%    |
| Avg order value      | $66.67             | $68.32                | +$1.65   | +2.5%    |
| Margin rate           | 41.2%              | 40.8%                 | -0.4pp   | —        |
```

---

## Analysis 2.2: Multiplicative Decomposition

The core of Lens 2. Revenue change is decomposed as:

```
Revenue_t / Revenue_t-1 = (Customers_t / Customers_t-1)
                        × (OPC_t / OPC_t-1)
                        × (AOV_t / AOV_t-1)
```

And for margin:

```
Margin_t / Margin_t-1 = (Customers_t / Customers_t-1)
                      × (OPC_t / OPC_t-1)
                      × (AOV_t / AOV_t-1)
                      × (MarginRate_t / MarginRate_t-1)
```

### Python Computation

```python
def multiplicative_decomposition(current: dict, prior: dict) -> dict:
    """
    current/prior are dicts with keys:
    active_customers, total_orders, total_revenue, total_margin
    """
    cust_ratio = current['active_customers'] / prior['active_customers']
    opc_ratio = (current['total_orders'] / current['active_customers']) \
              / (prior['total_orders'] / prior['active_customers'])
    aov_ratio = (current['total_revenue'] / current['total_orders']) \
              / (prior['total_revenue'] / prior['total_orders'])

    # Verify: cust_ratio * opc_ratio * aov_ratio ≈ revenue_ratio
    revenue_ratio = current['total_revenue'] / prior['total_revenue']

    # Margin decomposition (if margin available)
    margin_rate_ratio = None
    if current.get('total_margin') and prior.get('total_margin'):
        mr_current = current['total_margin'] / current['total_revenue']
        mr_prior = prior['total_margin'] / prior['total_revenue']
        margin_rate_ratio = mr_current / mr_prior

    return {
        'revenue_ratio': revenue_ratio,
        'customer_ratio': cust_ratio,
        'frequency_ratio': opc_ratio,
        'aov_ratio': aov_ratio,
        'margin_rate_ratio': margin_rate_ratio,
        # Convert to percentage contributions
        'customer_pct': (cust_ratio - 1) * 100,
        'frequency_pct': (opc_ratio - 1) * 100,
        'aov_pct': (aov_ratio - 1) * 100,
    }
```

### Output Table

```
| Factor                    | Ratio  | Contribution to Revenue Change |
|---------------------------|--------|-------------------------------|
| Customer count            | 1.056  | +5.6%                         |
| Orders per customer       | 1.028  | +2.8%                         |
| Average order value       | 1.025  | +2.5%                         |
| **Combined (Revenue)**    | **1.113** | **+11.3%**                 |
| Margin rate               | 0.990  | -1.0%                         |
| **Combined (Margin)**     | **1.102** | **+10.2%**                 |
```

Note: The percentage contributions are approximate (they don't sum exactly to
the total change due to interaction effects in multiplicative decomposition).
This is expected and should be noted in the report.

---

## Analysis 2.3: Waterfall Chart

Visualize the decomposition as a waterfall chart showing how each factor
contributes to the revenue change.

### Chart Specification

- **Type:** Waterfall (horizontal bar chart, built manually in matplotlib
  since there's no native waterfall type).
- **Bars:**
  1. Prior period revenue (starting bar, gray)
  2. Customer effect = Prior Revenue × (customer_ratio - 1), colored green/red
  3. Frequency effect = Prior Revenue × customer_ratio × (frequency_ratio - 1)
  4. AOV effect = Prior Revenue × customer_ratio × frequency_ratio × (aov_ratio - 1)
  5. Current period revenue (ending bar, gray)
- **Colors:** Green for positive contributions, red for negative.
- **Labels:** Each bar labeled with both the dollar amount and percentage.
- **File:** `charts/lens2_waterfall_revenue.png`

If margin data is available, generate a second waterfall that includes the
margin rate factor:
- **File:** `charts/lens2_waterfall_margin.png`

---

## Analysis 2.4: Customer Flow (New / Retained / Lapsed)

Break the customer count change into three groups:

### SQL Query

```sql
WITH prior_customers AS (
    SELECT DISTINCT customer_id
    FROM customer_period_summary
    WHERE period = DATE_TRUNC('{{ period_grain }}', '{{ prior_period }}'::DATE)
),
current_customers AS (
    SELECT DISTINCT customer_id
    FROM customer_period_summary
    WHERE period = DATE_TRUNC('{{ period_grain }}', '{{ current_period }}'::DATE)
)
SELECT
    'Retained' AS segment,
    COUNT(*) AS num_customers
FROM prior_customers p
JOIN current_customers c ON p.customer_id = c.customer_id

UNION ALL

SELECT
    'New / Reactivated' AS segment,
    COUNT(*) AS num_customers
FROM current_customers c
LEFT JOIN prior_customers p ON c.customer_id = p.customer_id
WHERE p.customer_id IS NULL

UNION ALL

SELECT
    'Lapsed' AS segment,
    COUNT(*) AS num_customers
FROM prior_customers p
LEFT JOIN current_customers c ON p.customer_id = c.customer_id
WHERE c.customer_id IS NULL;
```

Further split "New / Reactivated" by checking `customer_first_purchase`:

```sql
-- Among current-period customers not in prior period:
SELECT
    CASE
        WHEN fp.first_purchase_date >= DATE_TRUNC('{{ period_grain }}',
            '{{ current_period }}'::DATE)
        THEN 'New (first-time)'
        ELSE 'Reactivated'
    END AS segment,
    COUNT(*) AS num_customers,
    SUM(cps.total_revenue) AS total_revenue,
    AVG(cps.total_revenue) AS avg_revenue
FROM customer_period_summary cps
JOIN customer_first_purchase fp ON cps.customer_id = fp.customer_id
LEFT JOIN (
    SELECT DISTINCT customer_id
    FROM customer_period_summary
    WHERE period = DATE_TRUNC('{{ period_grain }}', '{{ prior_period }}'::DATE)
) prior ON cps.customer_id = prior.customer_id
WHERE cps.period = DATE_TRUNC('{{ period_grain }}',
    '{{ current_period }}'::DATE)
  AND prior.customer_id IS NULL
GROUP BY 1;
```

### Output Table

```
| Segment         | Customers | Revenue     | Avg Revenue |
|-----------------|-----------|-------------|-------------|
| Retained        | 8,200     | $980,000    | $119.51     |
| New (first-time)| 3,100     | $210,000    | $67.74      |
| Reactivated     | 1,800     | $190,000    | $105.56     |
| Lapsed          | -4,200    | —           | —           |
| **Net change**  | **+700**  |             |             |
```

### Chart: Customer Flow Waterfall

- **Type:** Waterfall bar chart.
- **Bars:** Prior customers → +New → +Reactivated → -Lapsed → Current customers.
- **File:** `charts/lens2_customer_flow.png`

---

## Analysis 2.5: Retained Customer Behavior Change

Among customers who were active in BOTH periods, how did their behavior change?

### SQL Query

```sql
WITH both_periods AS (
    SELECT
        p.customer_id,
        p.num_orders AS prior_orders,
        p.total_revenue AS prior_revenue,
        p.avg_order_value AS prior_aov,
        c.num_orders AS current_orders,
        c.total_revenue AS current_revenue,
        c.avg_order_value AS current_aov
    FROM customer_period_summary p
    JOIN customer_period_summary c
        ON p.customer_id = c.customer_id
    WHERE p.period = DATE_TRUNC('{{ period_grain }}', '{{ prior_period }}'::DATE)
      AND c.period = DATE_TRUNC('{{ period_grain }}', '{{ current_period }}'::DATE)
)
SELECT
    COUNT(*) AS retained_customers,
    ROUND(AVG(current_revenue - prior_revenue), 2) AS avg_revenue_change,
    ROUND(AVG(current_orders - prior_orders), 2) AS avg_orders_change,
    ROUND(AVG(current_aov - prior_aov), 2) AS avg_aov_change,
    -- What fraction spent more vs. less?
    ROUND(100.0 * SUM(CASE WHEN current_revenue > prior_revenue
        THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_spent_more,
    ROUND(100.0 * SUM(CASE WHEN current_revenue < prior_revenue
        THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_spent_less,
    ROUND(100.0 * SUM(CASE WHEN current_revenue = prior_revenue
        THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_spent_same
FROM both_periods;
```

This is important because an increase in per-customer metrics could be driven
by mix shift (low spenders lapsed, so the average of remaining customers went
up) rather than genuine behavior change. Isolating retained customers removes
that composition effect.

---

## Report Template: `output/02_period_change.md`

```markdown
# Lens 2: What Changed Since Last Period?

**Comparing:** {{ prior_period }} → {{ current_period }}

## Period Summary

{{ period_comparison_table }}

## Revenue Decomposition

Revenue changed by **{{ revenue_change_pct }}%** ({{ revenue_change_abs }}).

{{ decomposition_table }}

![Revenue waterfall](charts/lens2_waterfall_revenue.png)

{{ decomposition_narrative }}

## Customer Flow

{{ customer_flow_table }}

![Customer flow](charts/lens2_customer_flow.png)

{{ customer_flow_narrative }}

## Retained Customer Behavior

Among the {{ retained_count }} customers active in both periods:

{{ retained_behavior_table }}

{{ retained_narrative }}
```

---

## Implementation Notes

### Choosing Comparison Periods

The config specifies `current_period` and `prior_period`. The pipeline should
validate that both periods exist in the data. If the user sets `period_grain:
quarter`, the period values should parse to quarter boundaries. Support formats:

- Quarter: "2024-Q4" → DATE_TRUNC('quarter', '2024-10-01')
- Month: "2024-12" → DATE_TRUNC('month', '2024-12-01')
- Year: "2024" → DATE_TRUNC('year', '2024-01-01')

Write a utility function `parse_period(period_str, grain) -> date` in `src/utils.py`.

### Waterfall Chart Implementation

Matplotlib has no built-in waterfall chart. Implement using `plt.bar()` with
computed bottom positions:

```python
def waterfall_chart(labels, values, start_value, end_value, filepath):
    """
    labels: ['Customer effect', 'Frequency effect', 'AOV effect']
    values: [+56000, +28000, +25000]  (dollar contributions)
    start_value: prior period revenue
    end_value: current period revenue
    """
    # Build cumulative positions for stacking
    # First bar: start_value (full height, gray)
    # Middle bars: floating, green if positive, red if negative
    # Last bar: end_value (full height, gray)
    pass
```

### Year-over-Year Option

Some users will want to compare the same quarter across years (Q4 2024 vs
Q4 2023) rather than consecutive quarters. The config supports this — just set
`prior_period: "2023-Q4"` and `current_period: "2024-Q4"`. The SQL and Python
are identical; only the narrative framing changes. The report should
auto-detect whether the comparison is sequential or year-over-year and adjust
labels accordingly.
