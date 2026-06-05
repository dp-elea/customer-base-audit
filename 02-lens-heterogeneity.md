# Spec: Lens 1 — How Different Are Your Customers?

## Purpose

Lens 1 answers the most fundamental question: how much variation exists across
customers in terms of purchasing behavior and value? The goal is to kill the
myth of the "average customer" by showing the full distribution of key metrics
and quantifying how concentrated value is among a small number of buyers.

This lens collapses the time and product dimensions of the Data Cube, looking
at each customer's behavior across the entire analysis window.

---

## Key Metrics

For each customer, computed from `customer_lifetime_summary`:

| Metric | Column | Description |
|--------|--------|-------------|
| Lifetime orders | `lifetime_orders` | Total distinct orders placed |
| Lifetime revenue | `lifetime_revenue` | Total spend |
| Lifetime margin | `lifetime_margin` | Total gross profit (or revenue if margin unavailable) |
| Average order value | `avg_order_value` | Mean revenue per order |
| Number of active periods | `num_active_periods` | How many periods the customer transacted in |
| Category breadth | `max_categories_purchased` | Number of distinct categories purchased (if available) |

---

## Analysis 1.1: Distribution Plots

For each of the following metrics, generate a histogram showing the distribution
across all customers:

1. **Lifetime orders** — expect a steep decay: most customers at 1 order,
   long tail to 20+.
2. **Lifetime revenue** — log-scale x-axis recommended; heavy right tail.
3. **Average order value** — typically more symmetric but still right-skewed.
4. **Number of active periods** — most customers active in only 1 period.

### Chart Specifications

- **Type:** Histogram with 30–50 bins (auto-scale to data range).
- **X-axis:** Metric value. Use log scale for revenue and AOV if the range
  spans more than 10×.
- **Y-axis:** Number of customers (count). Include percentage on secondary axis
  or annotate cumulative % line.
- **Annotations:** Mark the median and mean with vertical dashed lines. Label
  them with their values.
- **File names:**
  - `charts/lens1_dist_orders.png`
  - `charts/lens1_dist_revenue.png`
  - `charts/lens1_dist_aov.png`
  - `charts/lens1_dist_active_periods.png`

### Key Insight to Surface

The mean will be significantly higher than the median for orders and revenue.
Call out this gap explicitly in the report text — it's the core "your average
is misleading" message.

---

## Analysis 1.2: Decile Analysis

Rank all customers by lifetime revenue (descending) and divide into 10 equal
groups (deciles). For each decile, compute:

### SQL Query

```sql
WITH ranked AS (
    SELECT
        customer_id,
        lifetime_revenue,
        lifetime_margin,
        lifetime_orders,
        avg_order_value,
        num_active_periods,
        NTILE(10) OVER (ORDER BY lifetime_revenue DESC) AS revenue_decile
    FROM customer_lifetime_summary
)
SELECT
    revenue_decile,
    COUNT(*) AS num_customers,
    ROUND(SUM(lifetime_revenue), 2) AS total_revenue,
    ROUND(SUM(lifetime_margin), 2) AS total_margin,
    ROUND(AVG(lifetime_revenue), 2) AS avg_revenue,
    ROUND(AVG(lifetime_orders), 1) AS avg_orders,
    ROUND(AVG(avg_order_value), 2) AS avg_aov,
    ROUND(AVG(num_active_periods), 1) AS avg_active_periods,
    ROUND(MIN(lifetime_revenue), 2) AS min_revenue,
    ROUND(MAX(lifetime_revenue), 2) AS max_revenue
FROM ranked
GROUP BY revenue_decile
ORDER BY revenue_decile;
```

### Output Table (Markdown)

Render as a markdown table with a `% of Total Revenue` column computed in
Python:

```
| Decile | Customers | Total Revenue | % of Revenue | Avg Orders | Avg AOV | Avg Active Periods |
|--------|-----------|---------------|--------------|------------|---------|-------------------|
| 1 (Top)| 5,000     | $4,200,000    | 42.0%        | 12.3       | $68.20  | 8.1               |
| 2      | 5,000     | $1,800,000    | 18.0%        | 6.1        | $59.10  | 5.3               |
| ...    |           |               |              |            |         |                   |
| 10 (Bot)| 5,000    | $85,000       | 0.9%         | 1.0        | $17.00  | 1.0               |
```

### Chart: Revenue Concentration Curve

- **Type:** Bar chart with cumulative line overlay.
- **X-axis:** Decile (1 = top, 10 = bottom).
- **Y-axis (bars):** % of total revenue per decile.
- **Y-axis (line):** Cumulative % of revenue.
- **Annotation:** Label the point where cumulative revenue crosses 80% — this
  gives the "80/20" equivalent (e.g., "Top 30% of customers generate 82% of
  revenue").
- **File:** `charts/lens1_decile_revenue.png`

### Chart: Decile Profile Heatmap

- **Type:** Heatmap (seaborn `heatmap`).
- **Rows:** Deciles 1–10.
- **Columns:** Avg Orders, Avg AOV, Avg Active Periods, Avg Category Breadth
  (if available).
- **Values:** Normalized to decile 1 = 1.0 (index). This shows the relative
  profile of each decile.
- **File:** `charts/lens1_decile_heatmap.png`

---

## Analysis 1.3: Single vs. Multi-Buyer Split

A simple but powerful cut: separate customers who bought exactly once from
those who bought 2+ times.

### SQL Query

```sql
SELECT
    CASE WHEN lifetime_orders = 1 THEN 'Single buyer'
         ELSE 'Multi buyer' END AS buyer_type,
    COUNT(*) AS num_customers,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_customers,
    ROUND(SUM(lifetime_revenue), 2) AS total_revenue,
    ROUND(100.0 * SUM(lifetime_revenue)
        / SUM(SUM(lifetime_revenue)) OVER (), 1) AS pct_revenue,
    ROUND(AVG(lifetime_revenue), 2) AS avg_revenue,
    ROUND(AVG(avg_order_value), 2) AS avg_aov
FROM customer_lifetime_summary
GROUP BY
    CASE WHEN lifetime_orders = 1 THEN 'Single buyer'
         ELSE 'Multi buyer' END;
```

### Key Insight

In most non-contractual retail businesses, 50–70% of customers are single
buyers. But multi-buyers typically account for 70–85% of revenue. This is
the foundational argument for investing in retention over acquisition.

---

## Analysis 1.4: Multiplicative Decomposition (Cross-Sectional)

Decompose total revenue across all customers in the analysis window:

```
Total Revenue = N_customers × Avg_orders_per_customer × Avg_revenue_per_order
```

Compute in Python from `customer_lifetime_summary`:

```python
n_customers = len(df)
avg_orders = df['lifetime_orders'].mean()
avg_aov = (df['lifetime_revenue'] / df['lifetime_orders']).mean()
total_revenue = df['lifetime_revenue'].sum()

# Verify: n_customers * avg_orders * avg_aov ≈ total_revenue
# (Won't be exact due to averaging — use weighted calculation for precision)
```

Present as a simple callout box in the markdown report.

---

## Report Template: `output/01_heterogeneity.md`

```markdown
# Lens 1: How Different Are Your Customers?

**Analysis period:** {{ analysis_start }} to {{ analysis_end }}
**Total customers:** {{ n_customers | comma_format }}
**Total revenue:** {{ total_revenue | currency_format }}

## Summary

{{ narrative_summary }}

## Revenue Decomposition

| Component | Value |
|-----------|-------|
| Active customers | {{ n_customers }} |
| Avg orders per customer | {{ avg_orders }} |
| Avg revenue per order | {{ avg_aov }} |
| **Total revenue** | **{{ total_revenue }}** |

## Customer Distributions

### Orders per Customer
![Orders distribution](charts/lens1_dist_orders.png)

Median: {{ median_orders }} | Mean: {{ mean_orders }}

### Revenue per Customer
![Revenue distribution](charts/lens1_dist_revenue.png)

Median: {{ median_revenue }} | Mean: {{ mean_revenue }}

### Average Order Value
![AOV distribution](charts/lens1_dist_aov.png)

### Active Periods per Customer
![Active periods distribution](charts/lens1_dist_active_periods.png)

## Decile Analysis

![Revenue by decile](charts/lens1_decile_revenue.png)

{{ decile_table }}

**Key finding:** The top {{ top_pct }}% of customers account for
{{ top_revenue_pct }}% of total revenue.

![Decile profile heatmap](charts/lens1_decile_heatmap.png)

## Single vs. Multi-Buyer

{{ single_multi_table }}

{{ single_multi_narrative }}
```

### Narrative Generation

The Python module should generate brief narrative text for each section.
Keep it factual and specific — state what the numbers show, don't editorialize.
Examples:

- "The median customer placed 1 order for $33. The mean was 3.2 orders and
  $142, indicating substantial right-skew driven by high-value repeat buyers."
- "Single-purchase customers make up 58% of the customer base but contribute
  only 22% of total revenue."

---

## Implementation Notes

### Handling Large Datasets

The decile query uses `NTILE()` which is well-optimized in all target databases.
The distribution plots require pulling individual customer-level data into
Python — for datasets with millions of customers, consider:

1. Computing histogram bins in SQL (`WIDTH_BUCKET()` in DuckDB/Snowflake,
   or manual CASE statements in BigQuery).
2. Pulling only the bin counts, not raw values.
3. For the decile heatmap, only 10 rows of aggregated data are needed.

### Dialect Notes

- `NTILE(10)`: supported identically in DuckDB, Snowflake, and BigQuery.
- `SUM(...) OVER ()`: same syntax across all three.
- No dialect-specific functions needed for this lens.
