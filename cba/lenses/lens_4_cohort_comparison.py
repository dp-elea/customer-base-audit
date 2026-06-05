"""
Lens 4: Comparing and Contrasting Cohort Performance

Compares cohorts at the same tenure points to assess quality trends.
"""

from pathlib import Path
from typing import Dict, List

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from ..config import AuditConfig
from ..db import Database
from ..utils import format_period


class CohortComparisonLens:
    """Lens 4: Cross-cohort benchmarking."""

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

        self.period_grain = config.get('time.period_grain', 'quarter')
        self.cohort_grain = config.get('time.cohort_grain', 'quarter')

        # Tenure checkpoints (default for quarterly grain)
        self.tenure_checkpoints = config.get('time.tenure_checkpoints', [1, 2, 4, 8])

    def run(self) -> Dict:
        """
        Run all analyses for this lens.

        Returns:
            Dictionary with analysis results
        """
        print("\n=== Lens 4: Cohort Comparison ===")

        # Get cohort sizes
        print("Loading cohort sizes...")
        cohort_sizes = self._get_cohort_sizes()
        self._create_cohort_sizes_chart(cohort_sizes)

        # Analysis 4.1: Cross-cohort retention benchmark
        print("Comparing retention across cohorts...")
        retention_data = self._get_retention_comparison()
        self._create_retention_trend_chart(retention_data)

        # Analysis 4.2: Cross-cohort revenue benchmark
        print("Comparing revenue metrics across cohorts...")
        revenue_data = self._get_revenue_comparison()
        self._create_revenue_per_acquired_chart(revenue_data)
        self._create_aov_trend_chart(revenue_data)
        self._create_frequency_trend_chart(revenue_data)

        # Analysis 4.3: Cohort decomposition
        print("Decomposing cohort quality differences...")
        self._create_cohort_decomposition_chart(revenue_data, retention_data)

        # Analysis 4.4: Cumulative cohort value
        print("Computing cumulative cohort value...")
        cumulative_data = self._get_cumulative_value()
        self._create_cumulative_value_chart(cumulative_data)

        # Generate report
        print("Generating report...")
        self._generate_report(cohort_sizes, retention_data, revenue_data, cumulative_data)

        print("✓ Lens 4 complete\n")

        return {
            'cohort_sizes': cohort_sizes,
            'retention_data': retention_data,
            'revenue_data': revenue_data,
            'cumulative_data': cumulative_data,
        }

    def _get_cohort_sizes(self) -> pd.DataFrame:
        """Get cohort sizes."""
        sql = """
        SELECT
            cohort_period,
            num_customers_acquired
        FROM cohort_size
        ORDER BY cohort_period
        """
        df = self.db.run_query(sql)
        df['cohort_label'] = df['cohort_period'].apply(
            lambda x: format_period(x, self.cohort_grain)
        )
        return df

    def _get_retention_comparison(self) -> pd.DataFrame:
        """Get retention data at key tenure checkpoints."""
        checkpoints_str = ','.join(map(str, self.tenure_checkpoints))

        sql = f"""
        SELECT
            pcs.cohort_period,
            cs.num_customers_acquired AS cohort_size,
            pcs.tenure_periods,
            pcs.active_customers,
            ROUND(100.0 * pcs.active_customers / cs.num_customers_acquired, 1)
                AS active_rate_pct
        FROM period_cohort_summary pcs
        JOIN cohort_size cs ON pcs.cohort_period = cs.cohort_period
        WHERE pcs.tenure_periods IN ({checkpoints_str})
        ORDER BY pcs.tenure_periods, pcs.cohort_period
        """
        df = self.db.run_query(sql)
        df['cohort_label'] = df['cohort_period'].apply(
            lambda x: format_period(x, self.cohort_grain)
        )
        return df

    def _get_revenue_comparison(self) -> pd.DataFrame:
        """Get revenue metrics at key tenure checkpoints."""
        checkpoints_str = ','.join(map(str, [0] + self.tenure_checkpoints[:3]))  # Include T0

        sql = f"""
        SELECT
            pcs.cohort_period,
            cs.num_customers_acquired,
            pcs.tenure_periods,
            pcs.active_customers,
            ROUND(100.0 * pcs.active_customers / cs.num_customers_acquired, 1)
                AS active_rate_pct,
            ROUND(avg_revenue_per_customer, 2) AS avg_revenue_per_active,
            ROUND(avg_orders_per_customer, 2) AS avg_orders_per_active,
            ROUND(avg_order_value, 2) AS avg_order_value,
            ROUND(cohort_revenue / cs.num_customers_acquired, 2)
                AS revenue_per_acquired_customer
        FROM period_cohort_summary pcs
        JOIN cohort_size cs ON pcs.cohort_period = cs.cohort_period
        WHERE pcs.tenure_periods IN ({checkpoints_str})
        ORDER BY pcs.tenure_periods, pcs.cohort_period
        """
        df = self.db.run_query(sql)
        df['cohort_label'] = df['cohort_period'].apply(
            lambda x: format_period(x, self.cohort_grain)
        )
        return df

    def _get_cumulative_value(self) -> pd.DataFrame:
        """Get cumulative revenue per acquired customer."""
        sql = """
        SELECT
            pcs.cohort_period,
            pcs.tenure_periods,
            SUM(pcs.cohort_revenue) OVER (
                PARTITION BY pcs.cohort_period
                ORDER BY pcs.tenure_periods
            ) AS cumulative_revenue,
            SUM(pcs.cohort_revenue) OVER (
                PARTITION BY pcs.cohort_period
                ORDER BY pcs.tenure_periods
            ) / cs.num_customers_acquired AS cumulative_revenue_per_acquired
        FROM period_cohort_summary pcs
        JOIN cohort_size cs ON pcs.cohort_period = cs.cohort_period
        ORDER BY pcs.cohort_period, pcs.tenure_periods
        """
        df = self.db.run_query(sql)
        df['cohort_label'] = df['cohort_period'].apply(
            lambda x: format_period(x, self.cohort_grain)
        )
        return df

    def _create_cohort_sizes_chart(self, cohort_sizes: pd.DataFrame):
        """Create bar chart of cohort sizes."""
        fig, ax = plt.subplots(figsize=(14, 6))

        ax.bar(range(len(cohort_sizes)), cohort_sizes['num_customers_acquired'],
              color='steelblue', alpha=0.7, edgecolor='black')

        ax.set_xticks(range(len(cohort_sizes)))
        ax.set_xticklabels(cohort_sizes['cohort_label'], rotation=45, ha='right')
        ax.set_xlabel('Cohort', fontsize=12)
        ax.set_ylabel('Number of Customers Acquired', fontsize=12)
        ax.set_title('Cohort Acquisition Sizes', fontsize=14, fontweight='bold')
        ax.grid(True, alpha=0.3, axis='y')

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens4_cohort_sizes.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_retention_trend_chart(self, retention_data: pd.DataFrame):
        """Create retention trend chart across cohorts."""
        fig, ax = plt.subplots(figsize=(14, 7))

        # Get unique cohorts and create x-axis positions
        cohorts = retention_data['cohort_label'].unique()
        x_positions = range(len(cohorts))

        # Plot a line for each tenure checkpoint
        colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']

        for i, tenure in enumerate(self.tenure_checkpoints):
            tenure_data = retention_data[retention_data['tenure_periods'] == tenure]

            # Merge with all cohorts to handle missing data
            full_data = pd.DataFrame({'cohort_label': cohorts})
            full_data = full_data.merge(tenure_data[['cohort_label', 'active_rate_pct']],
                                       on='cohort_label', how='left')

            ax.plot(x_positions, full_data['active_rate_pct'],
                   marker='o', label=f'Tenure {tenure}',
                   color=colors[i % len(colors)], linewidth=2, markersize=6)

        ax.set_xticks(x_positions)
        ax.set_xticklabels(cohorts, rotation=45, ha='right')
        ax.set_xlabel('Cohort', fontsize=12)
        ax.set_ylabel('Active Rate (% of original cohort)', fontsize=12)
        ax.set_title('Retention Rate Trends Across Cohorts', fontsize=14, fontweight='bold')
        ax.legend(title='Tenure Checkpoint', fontsize=10)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens4_retention_trend.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_revenue_per_acquired_chart(self, revenue_data: pd.DataFrame):
        """Create revenue per acquired customer trend chart."""
        fig, ax = plt.subplots(figsize=(14, 7))

        cohorts = revenue_data['cohort_label'].unique()
        x_positions = range(len(cohorts))

        colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']
        tenures_to_plot = [0] + self.tenure_checkpoints[:3]

        for i, tenure in enumerate(tenures_to_plot):
            tenure_data = revenue_data[revenue_data['tenure_periods'] == tenure]

            full_data = pd.DataFrame({'cohort_label': cohorts})
            full_data = full_data.merge(
                tenure_data[['cohort_label', 'revenue_per_acquired_customer']],
                on='cohort_label', how='left'
            )

            ax.plot(x_positions, full_data['revenue_per_acquired_customer'],
                   marker='o', label=f'Tenure {tenure}',
                   color=colors[i % len(colors)], linewidth=2, markersize=6)

        ax.set_xticks(x_positions)
        ax.set_xticklabels(cohorts, rotation=45, ha='right')
        ax.set_xlabel('Cohort', fontsize=12)
        ax.set_ylabel('Revenue per Acquired Customer ($)', fontsize=12)
        ax.set_title('Revenue per Acquired Customer by Cohort', fontsize=14, fontweight='bold')
        ax.legend(title='Tenure Checkpoint', fontsize=10)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens4_revenue_per_acquired.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_aov_trend_chart(self, revenue_data: pd.DataFrame):
        """Create AOV trend chart across cohorts."""
        fig, ax = plt.subplots(figsize=(14, 7))

        cohorts = revenue_data['cohort_label'].unique()
        x_positions = range(len(cohorts))

        colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']
        tenures_to_plot = [0] + self.tenure_checkpoints[:3]

        for i, tenure in enumerate(tenures_to_plot):
            tenure_data = revenue_data[revenue_data['tenure_periods'] == tenure]

            full_data = pd.DataFrame({'cohort_label': cohorts})
            full_data = full_data.merge(
                tenure_data[['cohort_label', 'avg_order_value']],
                on='cohort_label', how='left'
            )

            ax.plot(x_positions, full_data['avg_order_value'],
                   marker='o', label=f'Tenure {tenure}',
                   color=colors[i % len(colors)], linewidth=2, markersize=6)

        ax.set_xticks(x_positions)
        ax.set_xticklabels(cohorts, rotation=45, ha='right')
        ax.set_xlabel('Cohort', fontsize=12)
        ax.set_ylabel('Average Order Value ($)', fontsize=12)
        ax.set_title('AOV Trends Across Cohorts', fontsize=14, fontweight='bold')
        ax.legend(title='Tenure Checkpoint', fontsize=10)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens4_aov_trend.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_frequency_trend_chart(self, revenue_data: pd.DataFrame):
        """Create order frequency trend chart across cohorts."""
        fig, ax = plt.subplots(figsize=(14, 7))

        cohorts = revenue_data['cohort_label'].unique()
        x_positions = range(len(cohorts))

        colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']
        tenures_to_plot = [0] + self.tenure_checkpoints[:3]

        for i, tenure in enumerate(tenures_to_plot):
            tenure_data = revenue_data[revenue_data['tenure_periods'] == tenure]

            full_data = pd.DataFrame({'cohort_label': cohorts})
            full_data = full_data.merge(
                tenure_data[['cohort_label', 'avg_orders_per_active']],
                on='cohort_label', how='left'
            )

            ax.plot(x_positions, full_data['avg_orders_per_active'],
                   marker='o', label=f'Tenure {tenure}',
                   color=colors[i % len(colors)], linewidth=2, markersize=6)

        ax.set_xticks(x_positions)
        ax.set_xticklabels(cohorts, rotation=45, ha='right')
        ax.set_xlabel('Cohort', fontsize=12)
        ax.set_ylabel('Avg Orders per Active Customer', fontsize=12)
        ax.set_title('Purchase Frequency Trends Across Cohorts', fontsize=14, fontweight='bold')
        ax.legend(title='Tenure Checkpoint', fontsize=10)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens4_frequency_trend.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_cohort_decomposition_chart(self, revenue_data: pd.DataFrame,
                                          retention_data: pd.DataFrame):
        """Create indexed decomposition chart."""
        # Use tenure 1 for decomposition
        tenure = 1

        rev_t1 = revenue_data[revenue_data['tenure_periods'] == tenure].copy()
        ret_t1 = retention_data[retention_data['tenure_periods'] == tenure].copy()

        # Merge
        decomp = rev_t1.merge(ret_t1[['cohort_label', 'active_rate_pct']],
                             on='cohort_label', how='left', suffixes=('', '_ret'))

        if len(decomp) == 0 or decomp['revenue_per_acquired_customer'].iloc[0] == 0:
            print("Warning: Insufficient data for decomposition chart")
            return

        # Index to first cohort
        baseline = decomp.iloc[0]

        decomp['retention_index'] = decomp['active_rate_pct'] / baseline['active_rate_pct']
        decomp['frequency_index'] = (decomp['avg_orders_per_active'] /
                                    baseline['avg_orders_per_active'])
        decomp['aov_index'] = decomp['avg_order_value'] / baseline['avg_order_value']
        decomp['value_index'] = (decomp['revenue_per_acquired_customer'] /
                                baseline['revenue_per_acquired_customer'])

        # Create chart
        fig, ax = plt.subplots(figsize=(14, 7))

        cohorts = decomp['cohort_label']
        x_positions = range(len(cohorts))

        ax.plot(x_positions, decomp['retention_index'], marker='o',
               label='Retention', linewidth=2, markersize=6)
        ax.plot(x_positions, decomp['frequency_index'], marker='s',
               label='Order Frequency', linewidth=2, markersize=6)
        ax.plot(x_positions, decomp['aov_index'], marker='^',
               label='AOV', linewidth=2, markersize=6)
        ax.plot(x_positions, decomp['value_index'], marker='D',
               label='Combined Value', linewidth=3, markersize=7, color='black')

        ax.axhline(y=1.0, color='gray', linestyle='--', alpha=0.7, linewidth=1)
        ax.set_xticks(x_positions)
        ax.set_xticklabels(cohorts, rotation=45, ha='right')
        ax.set_xlabel('Cohort', fontsize=12)
        ax.set_ylabel(f'Index (First Cohort = 1.0)', fontsize=12)
        ax.set_title(f'Cohort Quality Decomposition (Tenure {tenure})',
                    fontsize=14, fontweight='bold')
        ax.legend(fontsize=10)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens4_cohort_decomposition.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_cumulative_value_chart(self, cumulative_data: pd.DataFrame):
        """Create cumulative value curves chart."""
        fig, ax = plt.subplots(figsize=(12, 7))

        cohorts = cumulative_data['cohort_period'].unique()

        # Limit to recent cohorts if too many
        if len(cohorts) > 12:
            cohorts = cohorts[-12:]

        colors = sns.color_palette("husl", n_colors=len(cohorts))

        for i, cohort in enumerate(cohorts):
            cohort_df = cumulative_data[cumulative_data['cohort_period'] == cohort]
            cohort_label = format_period(cohort, self.cohort_grain)

            ax.plot(cohort_df['tenure_periods'],
                   cohort_df['cumulative_revenue_per_acquired'],
                   marker='o', label=cohort_label, color=colors[i], linewidth=2)

        ax.set_xlabel(f'Tenure ({self.period_grain}s since acquisition)', fontsize=12)
        ax.set_ylabel('Cumulative Revenue per Acquired Customer ($)', fontsize=12)
        ax.set_title('Cumulative Cohort Value', fontsize=14, fontweight='bold')
        ax.legend(title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=9)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens4_cumulative_value.png',
                   dpi=self.config.get('output.chart_dpi', 150), bbox_inches='tight')
        plt.close()

    def _generate_report(self, cohort_sizes: pd.DataFrame, retention_data: pd.DataFrame,
                        revenue_data: pd.DataFrame, cumulative_data: pd.DataFrame):
        """Generate markdown report."""
        def fmt_num(x): return f"{x:,.0f}" if isinstance(x, (int, float)) and not pd.isna(x) else "—"
        def fmt_pct(x): return f"{x:.1f}%" if isinstance(x, (int, float)) and not pd.isna(x) else "—"
        def fmt_curr(x): return f"${x:,.2f}" if isinstance(x, (int, float)) and not pd.isna(x) else "—"

        num_cohorts = len(cohort_sizes)

        report = f"""# Lens 4: Comparing and Contrasting Cohort Performance

**Cohort grain:** {self.cohort_grain}
**Number of cohorts:** {num_cohorts}
**Tenure checkpoints:** {', '.join(map(str, self.tenure_checkpoints))}

## Summary

This lens compares cohorts at the same tenure points to assess whether customer quality is
improving or deteriorating over time. Unlike period-level metrics, this approach isolates
cohort effects from lifecycle effects by ensuring fair comparisons (same age, different cohorts).

## Cohort Acquisition Sizes

![Cohort sizes](charts/lens4_cohort_sizes.png)

### Cohort Size Summary

| Cohort | Customers Acquired |
|--------|-------------------|
"""

        for _, row in cohort_sizes.tail(10).iterrows():
            report += f"| {row['cohort_label']} | {fmt_num(row['num_customers_acquired'])} |\n"

        # Identify trends
        if len(cohort_sizes) >= 4:
            recent_avg = cohort_sizes.tail(4)['num_customers_acquired'].mean()
            older_avg = cohort_sizes.head(4)['num_customers_acquired'].mean()
            if recent_avg > older_avg * 1.2:
                report += "\n**Trend:** Cohort sizes have increased significantly in recent periods.\n"
            elif recent_avg < older_avg * 0.8:
                report += "\n**Trend:** Cohort sizes have decreased in recent periods.\n"

        report += """
## Retention Comparison

![Retention trend](charts/lens4_retention_trend.png)

### Retention Rates by Cohort and Tenure

| Cohort | Size | """

        for t in self.tenure_checkpoints:
            report += f"T{t} Retention | "
        report += "\n|--------|------|"
        for _ in self.tenure_checkpoints:
            report += "------------|"
        report += "\n"

        # Build retention pivot
        cohorts = retention_data['cohort_label'].unique()
        for cohort in cohorts:
            cohort_ret = retention_data[retention_data['cohort_label'] == cohort]
            size = cohort_ret['cohort_size'].iloc[0] if len(cohort_ret) > 0 else 0

            report += f"| {cohort} | {fmt_num(size)} | "

            for t in self.tenure_checkpoints:
                t_data = cohort_ret[cohort_ret['tenure_periods'] == t]
                if len(t_data) > 0:
                    report += f"{fmt_pct(t_data['active_rate_pct'].iloc[0])} | "
                else:
                    report += "— | "
            report += "\n"

        report += """
**Interpretation:** This table shows the percentage of each cohort's original customers who
were active at each tenure checkpoint. Lower retention rates in recent cohorts may indicate
declining customer quality or changes in acquisition strategy.

## Revenue Per Acquired Customer

![Revenue per acquired customer](charts/lens4_revenue_per_acquired.png)

This metric combines retention and spending into a single measure of cohort value. It shows
total revenue divided by the original cohort size, regardless of how many customers remained active.

**Why this matters:** A cohort with great retention but low spend, or high spend but terrible
retention, will both show as low-value here. This is the most holistic quality metric.

## Cohort Quality Decomposition

![Decomposition](charts/lens4_cohort_decomposition.png)

This chart decomposes cohort value differences into three factors, indexed to the first cohort:
- **Retention:** Are customers staying active?
- **Order Frequency:** Are active customers buying more often?
- **AOV:** Are customers spending more per order?

The black line shows the combined effect. If the combined value index is declining but AOV is
flat, the problem is retention or frequency, not pricing.

## Cumulative Cohort Value

![Cumulative value](charts/lens4_cumulative_value.png)

This shows how quickly each cohort accumulates lifetime value. Steeper curves indicate faster
payback. Comparing cohorts at the same tenure reveals whether recent cohorts are generating
value faster or slower than their predecessors.

## AOV and Frequency Trends

![AOV trend](charts/lens4_aov_trend.png)

![Frequency trend](charts/lens4_frequency_trend.png)

These charts show how average order value and purchase frequency evolve across cohorts at
fixed tenure points. Trends here reveal whether recent customers are buying more expensive
items or transacting more frequently than earlier cohorts.

---

_Report generated by Customer-Base Audit Pipeline_
"""

        # Write report
        report_path = self.output_dir / "04_cohort_comparison.md"
        with open(report_path, 'w') as f:
            f.write(report)

        print(f"Report saved to: {report_path}")
