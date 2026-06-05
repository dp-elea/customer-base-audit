# Spec: Lens 6 — The Product Dimension

## Purpose

Lenses 1–5 deliberately collapse the product axis to focus on customer
behavior. Lens 6 reintroduces it, asking: which product categories are
associated with the best (and worst) customer outcomes? Specifically:

- Which categories acquire the most valuable customers?
- Which categories are gateway items that lead to cross-category purchasing?
- Which categories retain customers vs. which are one-and-done?

This lens is optional — it requires the `category` column in the transactions
table. If the column is not configured, the pipeline skips this lens and notes
its absence in the summary report.

---

## Prerequisites

- `category_col` must be set in `audit_config.yaml` (not null).
- The category values should be clean and consistent. If the source data has
  hundreds of subcategories, consider mapping to a smaller set of top-level
  departments (10–20 categories max) via a lookup table. The spec assumes this
  mapping has already been applied.

---

## Analysis 6.1: Category Overview

Basic size and profitability of each category.

### SQL Query

```sql
SELECT
    t.{{ category_col }} AS category,
    COUNT(DISTINCT t.customer_id) AS unique_customers,
    COUNT(DISTINCT {{ transaction_id_col }}) AS total_orders,
    COUNT(*) AS total_line_items,
    ROUND(SUM(t.revenue), 2) AS total_revenue,
    ROUND(SUM({{ margin_col }}), 2) AS total_margin,
    ROUND(AVG(t.revenue), 2) AS avg_item_revenue,
    ROUND(SUM({{ margin_col }}) / NULLIF(SUM(t.revenue), 0) * 100, 1)
        AS margin_pct
FROM {{ transactions_table }} t
WHERE t.transaction_date BETWEEN '{{ analysis_start }}' AND '{{ analysis_end }}'
GROUP BY t.{{ category_col }}
ORDER BY total_revenue DESC;
```

### Chart: Category Revenue and Margin

- **Type:** Horizontal bar chart with two series (revenue and margin) or a
  bar chart with margin % overlaid as a line.
- **X-axis (bars):** Revenue per category.
- **Y-axis:** Category names (sorted by revenue descending).
- **Overlay line:** Margin % per category.
- **File:** `charts/lens6_category_overview.png`

---

## Analysis 6.2: First-Purchase Category ("Gateway Categories")

Which categories do customers buy from in their first-ever transaction? These
are the "gateway" or "acquisition" categories. A category that frequently
appears in first purchases has an outsized influence on initial impressions
and retention.

### SQL Query

```sql
WITH first_purchase_items AS (
    SELECT
        t.customer_id,
        t.{{ category_col }} AS category,
        t.revenue
    FROM {{ transactions_table }} t
    JOIN customer_first_purchase fp
        ON t.customer_id = fp.customer_id
        AND t.transaction_date = fp.first_purchase_date
    WHERE t.transaction_date BETWEEN '{{ analysis_start }}'
        AND '{{ analysis_end }}'
)
SELECT
    category,
    COUNT(DISTINCT customer_id) AS first_purchase_customers,
    ROUND(100.0 * COUNT(DISTINCT customer_id)
        / (SELECT COUNT(DISTINCT customer_id) FROM first_purchase_items), 1)
        AS pct_of_first_purchasers,
    ROUND(AVG(revenue), 2) AS avg_first_order_revenue
FROM first_purchase_items
GROUP BY category
ORDER BY first_purchase_customers DESC;
```

### Chart: First-Purchase Category Distribution

- **Type:** Bar chart.
- **X-axis:** Category.
- **Y-axis:** % of customers whose first purchase included this category.
- **Note:** Percentages may sum to more than 100% if first orders span
  multiple categories.
- **File:** `charts/lens6_gateway_categories.png`

---

## Analysis 6.3: Category and Retention

The critical question: do customers who enter through certain categories
retain better than others?

### SQL Query

```sql
WITH first_category AS (
    -- Assign each customer their primary first-purchase category
    -- (the category with the highest revenue in their first order)
    SELECT DISTINCT ON (t.customer_id)
        t.customer_id,
        t.{{ category_col }} AS entry_category
    FROM {{ transactions_table }} t
    JOIN customer_first_purchase fp
        ON t.customer_id = fp.customer_id
        AND t.transaction_date = fp.first_purchase_date
    ORDER BY t.customer_id, t.revenue DESC
),
customer_retention AS (
    SELECT
        fc.entry_category,
        cls.customer_id,
        cls.lifetime_orders,
        cls.lifetime_revenue,
        cls.num_active_periods,
        CASE WHEN cls.lifetime_orders > 1 THEN 1 ELSE 0 END AS is_repeat
    FROM first_category fc
    JOIN customer_lifetime_summary cls
        ON fc.customer_id = cls.customer_id
)
SELECT
    entry_category,
    COUNT(*) AS total_customers,
    ROUND(100.0 * SUM(is_repeat) / COUNT(*), 1) AS repeat_rate_pct,
    ROUND(AVG(lifetime_orders), 1) AS avg_lifetime_orders,
    ROUND(AVG(lifetime_revenue), 2) AS avg_lifetime_revenue,
    ROUND(AVG(num_active_periods), 1) AS avg_active_periods
FROM customer_retention
GROUP BY entry_category
ORDER BY avg_lifetime_revenue DESC;
```

**Dialect notes:**
- DuckDB: `DISTINCT ON` is supported.
- Snowflake: Use `QUALIFY ROW_NUMBER() OVER (PARTITION BY t.customer_id
  ORDER BY t.revenue DESC) = 1` instead.
- BigQuery: Same `ROW_NUMBER()` approach as Snowflake.

### Chart: Entry Category vs. Customer Lifetime Value

- **Type:** Scatter or bar chart.
- **X-axis:** Entry category.
- **Y-axis (primary):** Average lifetime revenue per customer.
- **Y-axis (secondary or color):** Repeat rate %.
- **Bubble size (if scatter):** Number of customers entering through that
  category.
- **File:** `charts/lens6_entry_category_value.png`

### Key Insight

Categories with high repeat rates and high lifetime value are the best
acquisition funnels — marketing spend to acquire customers through these
categories has the highest ROI. Categories with low repeat rates may be
impulse or deal-driven.

---

## Analysis 6.4: Cross-Category Purchasing Patterns

Which categories do customers expand into after their first purchase?

### SQL Query

```sql
WITH first_category AS (
    -- Same CTE as 6.3
    SELECT DISTINCT ON (t.customer_id)
        t.customer_id,
        t.{{ category_col }} AS entry_category
    FROM {{ transactions_table }} t
    JOIN customer_first_purchase fp
        ON t.customer_id = fp.customer_id
        AND t.transaction_date = fp.first_purchase_date
    ORDER BY t.customer_id, t.revenue DESC
),
subsequent_categories AS (
    SELECT
        fc.entry_category,
        t.{{ category_col }} AS subsequent_category,
        COUNT(DISTINCT t.customer_id) AS num_customers
    FROM {{ transactions_table }} t
    JOIN first_category fc ON t.customer_id = fc.customer_id
    JOIN customer_first_purchase fp ON t.customer_id = fp.customer_id
    WHERE t.transaction_date > fp.first_purchase_date
      AND t.{{ category_col }} != fc.entry_category
    GROUP BY fc.entry_category, t.{{ category_col }}
)
SELECT
    sc.entry_category,
    sc.subsequent_category,
    sc.num_customers,
    ROUND(100.0 * sc.num_customers / fc_size.total, 1)
        AS pct_of_entry_customers
FROM subsequent_categories sc
JOIN (
    SELECT entry_category, COUNT(*) AS total
    FROM first_category
    GROUP BY entry_category
) fc_size ON sc.entry_category = fc_size.entry_category
ORDER BY sc.entry_category, sc.num_customers DESC;
```

### Chart: Cross-Category Flow (Heatmap)

- **Type:** Heatmap (seaborn).
- **Rows:** Entry category ("came in through...").
- **Columns:** Subsequent category ("then also bought...").
- **Values:** % of entry-category customers who later purchased in the
  column category.
- **Color scale:** Sequential, higher = stronger cross-sell path.
- **File:** `charts/lens6_cross_category_heatmap.png`

### Alternative: Sankey or Chord Diagram

If the agent has access to `plotly` or a Sankey library, a flow diagram is
more intuitive than a heatmap. However, this is optional — the heatmap
provides the same information and is simpler to implement with matplotlib.

---

## Analysis 6.5: Category Contribution to Cohort Revenue

Combine the product and cohort dimensions: for each acquisition cohort, what
share of revenue comes from each category?

### SQL Query

```sql
SELECT
    fp.cohort_quarter,
    t.{{ category_col }} AS category,
    SUM(t.revenue) AS category_revenue,
    ROUND(100.0 * SUM(t.revenue)
        / SUM(SUM(t.revenue)) OVER (PARTITION BY fp.cohort_quarter), 1)
        AS pct_of_cohort_revenue
FROM {{ transactions_table }} t
JOIN customer_first_purchase fp ON t.customer_id = fp.customer_id
WHERE t.transaction_date BETWEEN '{{ analysis_start }}' AND '{{ analysis_end }}'
GROUP BY fp.cohort_quarter, t.{{ category_col }}
ORDER BY fp.cohort_quarter, category_revenue DESC;
```

### Chart: Stacked Category Mix by Cohort

- **Type:** Stacked bar chart (100% stacked).
- **X-axis:** Cohort quarter.
- **Y-axis:** % of revenue.
- **Stacks:** One per category.
- **Purpose:** Shows how the product mix shifts across cohorts. If newer
  cohorts are more concentrated in low-margin categories, that explains
  margin pressure seen in earlier lenses.
- **File:** `charts/lens6_category_mix_by_cohort.png`

---

## Analysis 6.6: Category Breadth and Customer Value

Do customers who buy from more categories spend more? This is the "basket
breadth" analysis.

### SQL Query

```sql
SELECT
    num_categories AS categories_purchased,
    COUNT(*) AS num_customers,
    ROUND(AVG(lifetime_revenue), 2) AS avg_lifetime_revenue,
    ROUND(AVG(lifetime_orders), 1) AS avg_lifetime_orders,
    ROUND(AVG(lifetime_revenue) / NULLIF(AVG(lifetime_orders), 0), 2)
        AS avg_aov
FROM (
    SELECT
        t.customer_id,
        COUNT(DISTINCT t.{{ category_col }}) AS num_categories,
        SUM(t.revenue) AS lifetime_revenue,
        COUNT(DISTINCT {{ transaction_id_col }}) AS lifetime_orders
    FROM {{ transactions_table }} t
    WHERE t.transaction_date BETWEEN '{{ analysis_start }}'
        AND '{{ analysis_end }}'
    GROUP BY t.customer_id
) sub
GROUP BY num_categories
ORDER BY num_categories;
```

### Chart: Category Breadth vs. Lifetime Value

- **Type:** Bar chart with line overlay.
- **X-axis:** Number of categories purchased (1, 2, 3, ...).
- **Y-axis (bars):** Number of customers.
- **Y-axis (line):** Average lifetime revenue.
- **File:** `charts/lens6_breadth_vs_value.png`

---

## Report Template: `output/06_product_dimension.md`

```markdown
# Lens 6: The Product Dimension

**Categories analyzed:** {{ num_categories }}
**Analysis period:** {{ analysis_start }} to {{ analysis_end }}

## Category Overview

{{ category_overview_table }}

![Category revenue and margin](charts/lens6_category_overview.png)

## Gateway Categories (First Purchase)

![First-purchase categories](charts/lens6_gateway_categories.png)

{{ gateway_narrative }}

## Entry Category and Customer Lifetime Value

![Entry category value](charts/lens6_entry_category_value.png)

{{ entry_category_table }}

{{ entry_value_narrative }}

## Cross-Category Purchasing

![Cross-category heatmap](charts/lens6_cross_category_heatmap.png)

{{ cross_category_narrative }}

## Category Mix by Cohort

![Category mix](charts/lens6_category_mix_by_cohort.png)

{{ category_mix_narrative }}

## Category Breadth and Value

![Breadth vs value](charts/lens6_breadth_vs_value.png)

{{ breadth_narrative }}
```

---

## Implementation Notes

### Category Naming

The spec uses generic category names. The pipeline should read whatever values
exist in the `category` column and use them as-is. No hardcoded category names
anywhere in the code — all chart labels and table headers derive from the data.

### Handling Many Categories

If the dataset has more than 15–20 categories, the charts become cluttered.
The pipeline should:

1. Sort categories by revenue.
2. Show the top N categories individually (default N=12).
3. Group the rest into an "Other" bucket.
4. Make N configurable via `audit_config.yaml`.

### DISTINCT ON Portability

The `DISTINCT ON` syntax in Analysis 6.3 is PostgreSQL/DuckDB-specific. For
Snowflake and BigQuery, replace with the `ROW_NUMBER()` window function
pattern. The spec provides both versions — the pipeline should select the
appropriate one based on the configured database engine.
