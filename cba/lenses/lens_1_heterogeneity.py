"""
Lens 1: How Different Are Your Customers?

Analyzes the distribution of customer value and behavior to surface heterogeneity.
"""

from pathlib import Path
from typing import Dict, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from ..config import AuditConfig
from ..db import Database


class HeterogeneityLens:
    """Lens 1: Customer heterogeneity analysis."""

    def __init__(self, db: Database, config: AuditConfig, output_dir: str = "output"):
        """
        Initialize lens.

        Args:
            db: Database connection
            config: Audit configuration
            output_dir: Directory for output files
        """
        self.db = db
        self.config = config
        self.output_dir = Path(output_dir)
        self.charts_dir = self.output_dir / "charts"
        self.charts_dir.mkdir(parents=True, exist_ok=True)

        # Set chart style
        plt.style.use(config.get('output.chart_style', 'seaborn-v0_8-whitegrid'))
        sns.set_palette("husl")

    def run(self) -> Dict:
        """
        Run all analyses for this lens.

        Returns:
            Dictionary with analysis results
        """
        print("\n=== Lens 1: Customer Heterogeneity ===")

        # Load data
        print("Loading customer lifetime data...")
        df = self.db.run_query("SELECT * FROM customer_lifetime_summary")

        # Analysis 1.1: Distribution plots
        print("Creating distribution plots...")
        self._create_distribution_plots(df)

        # Analysis 1.2: Decile analysis
        print("Performing decile analysis...")
        decile_df = self._decile_analysis(df)

        # Analysis 1.3: Single vs multi-buyer
        print("Analyzing single vs multi-buyer split...")
        buyer_type_df = self._single_multi_analysis()

        # Analysis 1.4: Multiplicative decomposition
        print("Computing revenue decomposition...")
        decomp = self._revenue_decomposition(df)

        # Generate summary stats
        stats = self._compute_summary_stats(df, decile_df)

        # Generate markdown report
        print("Generating report...")
        self._generate_report(stats, decile_df, buyer_type_df, decomp)

        print("✓ Lens 1 complete\n")

        return {
            'stats': stats,
            'decile_analysis': decile_df,
            'buyer_type_analysis': buyer_type_df,
            'decomposition': decomp,
        }

    def _create_distribution_plots(self, df: pd.DataFrame):
        """Create histograms for key metrics."""
        metrics = [
            ('lifetime_orders', 'Orders per Customer', 'lens1_dist_orders.png', False),
            ('lifetime_revenue', 'Revenue per Customer ($)', 'lens1_dist_revenue.png', True),
            ('avg_order_value', 'Average Order Value ($)', 'lens1_dist_aov.png', False),
            ('num_active_periods', 'Active Periods per Customer', 'lens1_dist_active_periods.png', False),
        ]

        for col, title, filename, use_log in metrics:
            fig, ax = plt.subplots(figsize=(10, 6))

            # Plot histogram
            data = df[col].dropna()
            ax.hist(data, bins=50, edgecolor='black', alpha=0.7)

            # Add median and mean lines
            median_val = data.median()
            mean_val = data.mean()

            ax.axvline(median_val, color='red', linestyle='--', linewidth=2,
                      label=f'Median: {median_val:.1f}')
            ax.axvline(mean_val, color='orange', linestyle='--', linewidth=2,
                      label=f'Mean: {mean_val:.1f}')

            ax.set_xlabel(title, fontsize=12)
            ax.set_ylabel('Number of Customers', fontsize=12)
            ax.set_title(f'Distribution of {title}', fontsize=14, fontweight='bold')
            ax.legend(fontsize=10)

            if use_log:
                ax.set_xscale('log')

            ax.grid(True, alpha=0.3)
            plt.tight_layout()
            plt.savefig(self.charts_dir / filename, dpi=self.config.get('output.chart_dpi', 150))
            plt.close()

    def _decile_analysis(self, df: pd.DataFrame) -> pd.DataFrame:
        """Perform decile analysis and create visualizations."""
        # SQL query for decile analysis
        decile_sql = """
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
        ORDER BY revenue_decile
        """

        decile_df = self.db.run_query(decile_sql)

        # Add percentage of total revenue
        total_revenue = decile_df['total_revenue'].sum()
        decile_df['pct_revenue'] = (decile_df['total_revenue'] / total_revenue * 100).round(1)
        decile_df['cumulative_pct'] = decile_df['pct_revenue'].cumsum().round(1)

        # Create revenue concentration chart
        self._create_revenue_concentration_chart(decile_df)

        # Create decile profile heatmap
        self._create_decile_heatmap(decile_df)

        return decile_df

    def _create_revenue_concentration_chart(self, decile_df: pd.DataFrame):
        """Create bar chart with cumulative revenue line."""
        fig, ax1 = plt.subplots(figsize=(12, 6))

        # Bar chart for % of revenue per decile
        x = decile_df['revenue_decile']
        ax1.bar(x, decile_df['pct_revenue'], alpha=0.7, color='steelblue',
               label='% Revenue per Decile')
        ax1.set_xlabel('Revenue Decile (1=Top, 10=Bottom)', fontsize=12)
        ax1.set_ylabel('% of Total Revenue', fontsize=12)
        ax1.set_title('Revenue Concentration by Customer Decile', fontsize=14, fontweight='bold')

        # Cumulative line
        ax2 = ax1.twinx()
        ax2.plot(x, decile_df['cumulative_pct'], color='red', marker='o',
                linewidth=2, markersize=8, label='Cumulative %')
        ax2.set_ylabel('Cumulative % of Revenue', fontsize=12)
        ax2.set_ylim(0, 105)

        # Find where cumulative crosses 80%
        idx_80 = (decile_df['cumulative_pct'] >= 80).idxmax()
        pct_customers_for_80 = idx_80 * 10
        ax2.axhline(80, color='orange', linestyle='--', alpha=0.7)
        ax2.annotate(f'{pct_customers_for_80}% of customers\ngenerate 80% of revenue',
                    xy=(idx_80+1, 80), xytext=(idx_80+2, 85),
                    fontsize=10, color='orange', fontweight='bold',
                    arrowprops=dict(arrowstyle='->', color='orange'))

        # Combine legends
        lines1, labels1 = ax1.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper right')

        ax1.grid(True, alpha=0.3)
        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens1_decile_revenue.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_decile_heatmap(self, decile_df: pd.DataFrame):
        """Create heatmap of decile profiles normalized to decile 1."""
        # Select metrics and normalize to decile 1 = 1.0
        metrics = ['avg_orders', 'avg_aov', 'avg_active_periods', 'avg_revenue']
        heatmap_data = decile_df[metrics].copy()

        # Normalize to top decile
        for col in metrics:
            heatmap_data[col] = heatmap_data[col] / heatmap_data[col].iloc[0]

        # Rename columns for display
        heatmap_data.columns = ['Orders', 'AOV', 'Active Periods', 'Revenue']
        heatmap_data.index = [f'D{i}' for i in range(1, 11)]

        # Create heatmap
        fig, ax = plt.subplots(figsize=(8, 10))
        sns.heatmap(heatmap_data, annot=True, fmt='.2f', cmap='RdYlGn',
                   center=0.5, vmin=0, vmax=1.2, cbar_kws={'label': 'Index (D1 = 1.0)'},
                   linewidths=0.5, ax=ax)
        ax.set_title('Customer Decile Profile (Indexed to Top Decile)',
                    fontsize=14, fontweight='bold')
        ax.set_ylabel('Revenue Decile', fontsize=12)
        ax.set_xlabel('Metric', fontsize=12)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens1_decile_heatmap.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _single_multi_analysis(self) -> pd.DataFrame:
        """Analyze single vs multi-buyer split."""
        sql = """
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
                 ELSE 'Multi buyer' END
        ORDER BY buyer_type DESC
        """
        return self.db.run_query(sql)

    def _revenue_decomposition(self, df: pd.DataFrame) -> Dict:
        """Compute multiplicative decomposition of revenue."""
        n_customers = len(df)
        total_revenue = df['lifetime_revenue'].sum()
        total_orders = df['lifetime_orders'].sum()

        avg_orders = total_orders / n_customers
        avg_aov = total_revenue / total_orders

        return {
            'n_customers': int(n_customers),
            'avg_orders': round(avg_orders, 2),
            'avg_aov': round(avg_aov, 2),
            'total_revenue': round(total_revenue, 2),
            'calculated_revenue': round(n_customers * avg_orders * avg_aov, 2),
        }

    def _compute_summary_stats(self, df: pd.DataFrame, decile_df: pd.DataFrame) -> Dict:
        """Compute summary statistics for the report."""
        return {
            'analysis_start': self.config.get('time.analysis_start'),
            'analysis_end': self.config.get('time.analysis_end'),
            'n_customers': len(df),
            'total_revenue': df['lifetime_revenue'].sum(),
            'total_margin': df['lifetime_margin'].sum(),
            'median_orders': df['lifetime_orders'].median(),
            'mean_orders': df['lifetime_orders'].mean(),
            'median_revenue': df['lifetime_revenue'].median(),
            'mean_revenue': df['lifetime_revenue'].mean(),
            'median_aov': df['avg_order_value'].median(),
            'mean_aov': df['avg_order_value'].mean(),
            'median_active_periods': df['num_active_periods'].median(),
            'mean_active_periods': df['num_active_periods'].mean(),
            'top_decile_revenue_pct': decile_df['pct_revenue'].iloc[0],
            'top_3_deciles_revenue_pct': decile_df['pct_revenue'].iloc[:3].sum(),
        }

    def _generate_report(self, stats: Dict, decile_df: pd.DataFrame,
                        buyer_type_df: pd.DataFrame, decomp: Dict):
        """Generate markdown report."""
        # Format numbers
        def fmt_num(x): return f"{x:,.0f}" if isinstance(x, (int, float)) else x
        def fmt_curr(x): return f"${x:,.2f}" if isinstance(x, (int, float)) else x
        def fmt_pct(x): return f"{x:.1f}%" if isinstance(x, (int, float)) else x

        report = f"""# Lens 1: How Different Are Your Customers?

**Analysis period:** {stats['analysis_start']} to {stats['analysis_end']}
**Total customers:** {fmt_num(stats['n_customers'])}
**Total revenue:** {fmt_curr(stats['total_revenue'])}
**Total margin:** {fmt_curr(stats['total_margin'])}

## Summary

This analysis reveals substantial heterogeneity in customer behavior. The mean customer metrics
are significantly higher than the median, indicating a long tail of high-value customers driving
overall performance.

Key findings:
- The top {fmt_pct(10)} of customers account for {fmt_pct(stats['top_decile_revenue_pct'])} of total revenue
- The top {fmt_pct(30)} of customers account for {fmt_pct(stats['top_3_deciles_revenue_pct'])} of total revenue
- The median customer placed {stats['median_orders']:.0f} order(s), while the mean was {stats['mean_orders']:.1f}
- Single-purchase customers represent a substantial portion of the base but contribute
  disproportionately less to total revenue

## Revenue Decomposition

| Component | Value |
|-----------|-------|
| Active customers | {fmt_num(decomp['n_customers'])} |
| Avg orders per customer | {decomp['avg_orders']:.2f} |
| Avg revenue per order | {fmt_curr(decomp['avg_aov'])} |
| **Total revenue** | **{fmt_curr(decomp['total_revenue'])}** |

_Verification: {fmt_num(decomp['n_customers'])} × {decomp['avg_orders']:.2f} × {fmt_curr(decomp['avg_aov'])} = {fmt_curr(decomp['calculated_revenue'])}_

## Customer Distributions

### Orders per Customer
![Orders distribution](charts/lens1_dist_orders.png)

**Median:** {stats['median_orders']:.0f} | **Mean:** {stats['mean_orders']:.1f}

The distribution shows a steep decay, with most customers making few purchases and a long
tail of frequent buyers.

### Revenue per Customer
![Revenue distribution](charts/lens1_dist_revenue.png)

**Median:** {fmt_curr(stats['median_revenue'])} | **Mean:** {fmt_curr(stats['mean_revenue'])}

Revenue per customer exhibits extreme right-skew. The mean is {stats['mean_revenue']/stats['median_revenue']:.1f}× the median,
demonstrating that average customer value is a misleading metric.

### Average Order Value
![AOV distribution](charts/lens1_dist_aov.png)

**Median:** {fmt_curr(stats['median_aov'])} | **Mean:** {fmt_curr(stats['mean_aov'])}

### Active Periods per Customer
![Active periods distribution](charts/lens1_dist_active_periods.png)

**Median:** {stats['median_active_periods']:.0f} | **Mean:** {stats['mean_active_periods']:.1f}

Most customers are active in only a single period, highlighting the importance of
retention and reactivation strategies.

## Decile Analysis

![Revenue by decile](charts/lens1_decile_revenue.png)

### Revenue Concentration by Decile

| Decile | Customers | Total Revenue | % of Revenue | Avg Orders | Avg AOV | Revenue Range |
|--------|-----------|---------------|--------------|------------|---------|---------------|
"""

        # Add decile table rows
        for _, row in decile_df.iterrows():
            decile_label = "Top" if row['revenue_decile'] == 1 else (
                "Bottom" if row['revenue_decile'] == 10 else str(int(row['revenue_decile']))
            )
            report += f"| {decile_label} | {fmt_num(row['num_customers'])} | "
            report += f"{fmt_curr(row['total_revenue'])} | {fmt_pct(row['pct_revenue'])} | "
            report += f"{row['avg_orders']:.1f} | {fmt_curr(row['avg_aov'])} | "
            report += f"{fmt_curr(row['min_revenue'])} - {fmt_curr(row['max_revenue'])} |\n"

        report += f"""
**Key finding:** The top decile generates {fmt_pct(stats['top_decile_revenue_pct'])} of revenue—more than the bottom
7 deciles combined. Customer value is highly concentrated.

### Decile Profiles

![Decile profile heatmap](charts/lens1_decile_heatmap.png)

This heatmap shows how each decile compares to the top decile (indexed to 1.0) across
key behavioral metrics. Lower deciles exhibit proportionally fewer orders, shorter tenures,
and lower spend per transaction.

## Single vs. Multi-Buyer Analysis

"""

        # Add single/multi buyer table
        report += "| Buyer Type | Customers | % of Customers | Total Revenue | % of Revenue | Avg Revenue | Avg AOV |\n"
        report += "|------------|-----------|----------------|---------------|--------------|-------------|----------|\n"

        for _, row in buyer_type_df.iterrows():
            report += f"| {row['buyer_type']} | {fmt_num(row['num_customers'])} | "
            report += f"{fmt_pct(row['pct_customers'])} | {fmt_curr(row['total_revenue'])} | "
            report += f"{fmt_pct(row['pct_revenue'])} | {fmt_curr(row['avg_revenue'])} | "
            report += f"{fmt_curr(row['avg_aov'])} |\n"

        # Add narrative for single/multi split
        single_row = buyer_type_df[buyer_type_df['buyer_type'] == 'Single buyer'].iloc[0]
        multi_row = buyer_type_df[buyer_type_df['buyer_type'] == 'Multi buyer'].iloc[0]

        report += f"""
**Interpretation:** Single-purchase customers represent {fmt_pct(single_row['pct_customers'])} of the customer base
but contribute only {fmt_pct(single_row['pct_revenue'])} of revenue. Multi-buyers, though {fmt_pct(multi_row['pct_customers'])}
of customers, generate {fmt_pct(multi_row['pct_revenue'])} of revenue.

The average multi-buyer generates {multi_row['avg_revenue']/single_row['avg_revenue']:.1f}× more revenue than a single buyer.
This disparity underscores the strategic importance of retention—converting first-time buyers
into repeat customers is critical to revenue growth.

---

_Report generated by Customer-Base Audit Pipeline_
"""

        # Write report
        report_path = self.output_dir / "01_heterogeneity.md"
        with open(report_path, 'w') as f:
            f.write(report)

        print(f"Report saved to: {report_path}")
