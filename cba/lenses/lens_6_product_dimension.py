"""
Lens 6: Product Dimension Analysis

This lens analyzes customer behavior and business performance at the product category level.
It reveals which categories drive acquisition, retention, and cross-sell.
"""

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path
from ..utils import format_period


class ProductDimensionLens:
    """
    Product dimension analysis.

    This lens segments the business by product category to understand:
    - Which categories drive new customer acquisition
    - Which categories drive repeat purchases and retention
    - Cross-sell patterns between categories
    - Category-level revenue trends
    """

    def __init__(self, db, config, output_dir='output'):
        self.db = db
        self.config = config
        self.output_dir = Path(output_dir)
        self.charts_dir = self.output_dir / 'charts'
        self.charts_dir.mkdir(parents=True, exist_ok=True)

        self.period_grain = config.get('time.period_grain', 'quarter')
        self.current_period = config.get('time.current_period')
        self.prior_period = config.get('time.prior_period')

    def run(self):
        """Execute the complete Product Dimension analysis."""
        print("=== Lens 6: Product Dimension ===")

        # Load category-level data
        print("Loading category performance data...")
        category_overall = self._load_category_performance()
        category_by_period = self._load_category_by_period()
        first_purchase_categories = self._load_first_purchase_categories()
        category_customer_overlap = self._load_category_customer_overlap()

        # Create visualizations
        print("Creating category performance charts...")
        self._create_category_revenue_chart(category_overall)
        self._create_category_trends_chart(category_by_period)
        self._create_first_purchase_category_chart(first_purchase_categories)

        print("Analyzing cross-sell patterns...")
        self._create_category_overlap_heatmap(category_customer_overlap)
        self._create_category_buyer_distribution(category_overall)

        # Generate report
        print("Generating report...")
        self._generate_report(
            category_overall,
            category_by_period,
            first_purchase_categories,
            category_customer_overlap
        )

        print(f"Report saved to: {self.output_dir}/06_product_dimension.md")
        print("✓ Lens 6 complete\n")

        return {
            'category_overall': category_overall,
            'category_by_period': category_by_period,
            'first_purchase_categories': first_purchase_categories
        }

    def _load_category_performance(self):
        """Load overall category performance metrics."""
        sql = """
        SELECT
            category,
            COUNT(DISTINCT customer_id) as unique_customers,
            COUNT(DISTINCT transaction_id) as total_orders,
            SUM(revenue) as total_revenue,
            SUM(margin) as total_margin,
            ROUND(AVG(revenue), 2) as avg_order_value,
            ROUND(SUM(revenue) * 1.0 / COUNT(DISTINCT customer_id), 2) as revenue_per_customer,
            ROUND(COUNT(DISTINCT transaction_id) * 1.0 / COUNT(DISTINCT customer_id), 2) as orders_per_customer
        FROM transactions
        GROUP BY category
        ORDER BY total_revenue DESC
        """
        return self.db.run_query(sql)

    def _load_category_by_period(self):
        """Load category performance by period."""
        sql = f"""
        SELECT
            DATE_TRUNC('{self.period_grain}', transaction_date) as period,
            category,
            COUNT(DISTINCT customer_id) as active_customers,
            COUNT(DISTINCT transaction_id) as total_orders,
            SUM(revenue) as total_revenue,
            ROUND(AVG(revenue), 2) as avg_order_value
        FROM transactions
        GROUP BY DATE_TRUNC('{self.period_grain}', transaction_date), category
        ORDER BY period, category
        """
        df = self.db.run_query(sql)
        df['period_dt'] = pd.to_datetime(df['period'])
        return df

    def _load_first_purchase_categories(self):
        """Identify which categories customers first purchase from."""
        sql = """
        WITH first_transactions AS (
            SELECT
                t.customer_id,
                t.category,
                t.transaction_date,
                ROW_NUMBER() OVER (PARTITION BY t.customer_id ORDER BY t.transaction_date, t.transaction_id) as rn
            FROM transactions t
        )
        SELECT
            category,
            COUNT(*) as first_purchase_count,
            ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) as pct_of_first_purchases
        FROM first_transactions
        WHERE rn = 1
        GROUP BY category
        ORDER BY first_purchase_count DESC
        """
        return self.db.run_query(sql)

    def _load_category_customer_overlap(self):
        """Calculate customer overlap between categories (for cross-sell analysis)."""
        sql = """
        SELECT
            a.category as category_a,
            b.category as category_b,
            COUNT(DISTINCT a.customer_id) as shared_customers
        FROM (SELECT DISTINCT customer_id, category FROM transactions) a
        JOIN (SELECT DISTINCT customer_id, category FROM transactions) b
            ON a.customer_id = b.customer_id
        GROUP BY a.category, b.category
        ORDER BY a.category, b.category
        """
        return self.db.run_query(sql)

    def _create_category_revenue_chart(self, df):
        """Create bar chart showing revenue by category."""
        fig, ax = plt.subplots(figsize=(10, 6))

        # Sort by revenue
        df_sorted = df.sort_values('total_revenue', ascending=True)

        colors = sns.color_palette('viridis', n_colors=len(df_sorted))
        ax.barh(df_sorted['category'], df_sorted['total_revenue'], color=colors)

        ax.set_title('Total Revenue by Category', fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Total Revenue ($)', fontsize=11)
        ax.set_ylabel('Category', fontsize=11)

        # Format x-axis
        ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x/1000:.0f}K' if x >= 1000 else f'${x:.0f}'))

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens6_category_revenue.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_category_trends_chart(self, df):
        """Create line chart showing category revenue trends over time."""
        # Pivot to get categories as columns
        pivot = df.pivot(index='period_dt', columns='category', values='total_revenue')
        pivot = pivot.fillna(0)

        fig, ax = plt.subplots(figsize=(12, 7))

        # Plot each category
        for col in pivot.columns:
            ax.plot(pivot.index, pivot[col], marker='o', label=col, linewidth=2)

        ax.set_title('Revenue Trends by Category', fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Period', fontsize=11)
        ax.set_ylabel('Revenue ($)', fontsize=11)

        # Format y-axis
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x/1000:.0f}K' if x >= 1000 else f'${x:.0f}'))

        ax.legend(title='Category', bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=9)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens6_category_trends.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_first_purchase_category_chart(self, df):
        """Create pie chart showing which categories drive acquisition."""
        fig, ax = plt.subplots(figsize=(10, 8))

        colors = sns.color_palette('Set3', n_colors=len(df))
        wedges, texts, autotexts = ax.pie(
            df['first_purchase_count'],
            labels=df['category'],
            autopct='%1.1f%%',
            colors=colors,
            startangle=90
        )

        # Make percentage text more readable
        for autotext in autotexts:
            autotext.set_color('black')
            autotext.set_fontsize(10)
            autotext.set_fontweight('bold')

        ax.set_title('First Purchase by Category\n(Which categories acquire new customers?)',
                    fontsize=14, fontweight='bold', pad=20)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens6_first_purchase_category.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_category_overlap_heatmap(self, df):
        """Create heatmap showing customer overlap between categories."""
        # Pivot to create matrix
        pivot = df.pivot(index='category_a', columns='category_b', values='shared_customers')
        pivot = pivot.fillna(0)

        fig, ax = plt.subplots(figsize=(10, 8))

        # Create heatmap
        sns.heatmap(pivot, annot=True, fmt='.0f', cmap='YlOrRd', ax=ax,
                   cbar_kws={'label': 'Shared Customers'})

        ax.set_title('Customer Overlap Between Categories\n(Cross-sell Analysis)',
                    fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Category B', fontsize=11)
        ax.set_ylabel('Category A', fontsize=11)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens6_category_overlap.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_category_buyer_distribution(self, df):
        """Create chart showing customer and order distribution across categories."""
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))

        df_sorted = df.sort_values('unique_customers', ascending=True)

        # Customers by category
        colors1 = sns.color_palette('Blues_d', n_colors=len(df_sorted))
        ax1.barh(df_sorted['category'], df_sorted['unique_customers'], color=colors1)
        ax1.set_title('Unique Customers by Category', fontsize=12, fontweight='bold')
        ax1.set_xlabel('Unique Customers', fontsize=10)
        ax1.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{x:,.0f}'))

        # Orders by category
        df_sorted2 = df.sort_values('total_orders', ascending=True)
        colors2 = sns.color_palette('Greens_d', n_colors=len(df_sorted2))
        ax2.barh(df_sorted2['category'], df_sorted2['total_orders'], color=colors2)
        ax2.set_title('Total Orders by Category', fontsize=12, fontweight='bold')
        ax2.set_xlabel('Total Orders', fontsize=10)
        ax2.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{x:,.0f}'))

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens6_category_distribution.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _generate_report(self, category_overall, category_by_period, first_purchase, overlap):
        """Generate markdown report for Lens 6."""

        # Calculate some summary stats
        total_revenue = category_overall['total_revenue'].sum()
        top_category = category_overall.iloc[0]['category']
        top_category_pct = 100 * category_overall.iloc[0]['total_revenue'] / total_revenue

        # Calculate cross-sell metric
        # For each category pair (A != B), what % of A buyers also buy B?
        overlap_pct = overlap[overlap['category_a'] != overlap['category_b']].copy()

        report = f"""# Lens 6: Product Dimension Analysis

**Cohort grain:** {self.period_grain}
**Current period:** {self.current_period}
**Number of categories:** {len(category_overall)}

## Summary

This lens analyzes customer behavior and business performance by product category. It reveals which
categories drive acquisition, which drive retention and repeat purchases, and how customers cross-sell
between categories.

## Overall Category Performance

![Category revenue](charts/lens6_category_revenue.png)

### Category Performance Summary

| Category | Customers | Orders | Revenue | Revenue/Customer | Orders/Customer | AOV |
|----------|-----------|--------|---------|-----------------|----------------|-----|
"""

        for _, row in category_overall.iterrows():
            report += f"| {row['category']} | {row['unique_customers']:,.0f} | {row['total_orders']:,.0f} | ${row['total_revenue']:,.0f} | ${row['revenue_per_customer']:,.2f} | {row['orders_per_customer']:.2f} | ${row['avg_order_value']:.2f} |\n"

        report += f"""
**Key insight:** {top_category} is the leading category, generating {top_category_pct:.1f}% of total revenue.

## Category Revenue Trends

![Category trends](charts/lens6_category_trends.png)

This chart shows how each category's revenue has evolved over time. Look for:
- **Growth categories:** Consistently increasing revenue
- **Declining categories:** May need intervention or are naturally seasonal
- **Seasonal patterns:** Q4 spikes, Q1 dips, etc.

## Acquisition: Which Categories Attract New Customers?

![First purchase category](charts/lens6_first_purchase_category.png)

### First Purchase Distribution

| Category | First Purchases | % of New Customers |
|----------|----------------|-------------------|
"""

        for _, row in first_purchase.iterrows():
            report += f"| {row['category']} | {row['first_purchase_count']:,.0f} | {row['pct_of_first_purchases']:.1f}% |\n"

        report += """
**Why this matters:** Categories with high first-purchase rates are your acquisition drivers. These
categories bring customers into your ecosystem, while other categories may be more important for
retention or cross-sell.

## Customer Distribution Across Categories

![Category distribution](charts/lens6_category_distribution.png)

The charts above show how customers and orders are distributed across categories. Categories with
high order counts relative to customer counts indicate strong repeat purchase behavior.

## Cross-Sell Analysis: Customer Overlap Between Categories

![Category overlap](charts/lens6_category_overlap.png)

This heatmap shows how many customers purchase from multiple categories. Diagonal values show the
total number of customers in each category. Off-diagonal values show shared customers.

**How to read this:**
- **High overlap** between two categories suggests natural cross-sell opportunities
- **Low overlap** may indicate distinct customer segments or missed bundling opportunities
- **Asymmetric patterns** (A→B high, B→A low) suggest directional purchase flows

### Insights for Product Strategy

Based on the category analysis:

1. **Acquisition priorities:** Focus marketing spend on categories that drive first purchases
2. **Retention priorities:** Invest in categories with high repeat rates and revenue per customer
3. **Cross-sell opportunities:** Promote bundles for high-overlap category pairs
4. **Portfolio balance:** Ensure a healthy mix of acquisition and retention categories

---

_Report generated by Customer-Base Audit Pipeline_
"""

        # Write report
        report_path = self.output_dir / '06_product_dimension.md'
        with open(report_path, 'w') as f:
            f.write(report)
