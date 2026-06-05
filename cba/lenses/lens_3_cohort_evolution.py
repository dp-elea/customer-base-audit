"""
Lens 3: How Does Customer Cohort Behavior Evolve?

Tracks retention, spend, and frequency patterns as cohorts age.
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


class CohortEvolutionLens:
    """Lens 3: Cohort lifecycle analysis."""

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

    def run(self) -> Dict:
        """
        Run all analyses for this lens.

        Returns:
            Dictionary with analysis results
        """
        print("\n=== Lens 3: Cohort Evolution ===")

        # Analysis 3.1: Retention curves
        print("Computing retention curves...")
        retention_data = self._get_retention_data()
        self._create_retention_curves(retention_data)
        self._create_retention_heatmap(retention_data)

        # Analysis 3.2: Revenue per customer evolution
        print("Analyzing revenue per customer evolution...")
        evolution_data = self._get_cohort_evolution_data()
        self._create_revenue_per_customer_chart(evolution_data)
        self._create_orders_per_customer_chart(evolution_data)
        self._create_aov_by_tenure_chart(evolution_data)

        # Analysis 3.3: Cohort revenue decay
        print("Analyzing cohort revenue decay...")
        self._create_cohort_revenue_decay_chart(evolution_data)

        # Analysis 3.4: Time to second purchase
        print("Analyzing repeat purchase timing...")
        repeat_timing = self._analyze_repeat_timing()
        if len(repeat_timing) > 0:
            self._create_time_to_second_purchase_chart(repeat_timing)

        # Generate report
        print("Generating report...")
        self._generate_report(retention_data, evolution_data, repeat_timing)

        print("✓ Lens 3 complete\n")

        return {
            'retention_data': retention_data,
            'evolution_data': evolution_data,
            'repeat_timing': repeat_timing,
        }

    def _get_retention_data(self) -> pd.DataFrame:
        """Get retention data for all cohorts."""
        sql = """
        SELECT
            pcs.cohort_period,
            pcs.tenure_periods,
            pcs.active_customers,
            cs.num_customers_acquired,
            ROUND(100.0 * pcs.active_customers / cs.num_customers_acquired, 1)
                AS active_rate_pct
        FROM period_cohort_summary pcs
        JOIN cohort_size cs ON pcs.cohort_period = cs.cohort_period
        WHERE pcs.tenure_periods >= 0
        ORDER BY pcs.cohort_period, pcs.tenure_periods
        """
        df = self.db.run_query(sql)

        # Format cohort periods
        df['cohort_label'] = df['cohort_period'].apply(
            lambda x: format_period(x, self.cohort_grain)
        )

        return df

    def _get_cohort_evolution_data(self) -> pd.DataFrame:
        """Get cohort behavior evolution data."""
        sql = """
        SELECT
            cohort_period,
            tenure_periods,
            active_customers,
            cohort_revenue,
            cohort_orders,
            ROUND(avg_revenue_per_customer, 2) AS avg_revenue_per_active_customer,
            ROUND(avg_orders_per_customer, 2) AS avg_orders_per_active_customer,
            ROUND(avg_order_value, 2) AS avg_order_value
        FROM period_cohort_summary
        WHERE tenure_periods >= 0
        ORDER BY cohort_period, tenure_periods
        """
        df = self.db.run_query(sql)

        # Format cohort periods
        df['cohort_label'] = df['cohort_period'].apply(
            lambda x: format_period(x, self.cohort_grain)
        )

        return df

    def _create_retention_curves(self, retention_data: pd.DataFrame):
        """Create retention curves line chart."""
        fig, ax = plt.subplots(figsize=(12, 7))

        # Get unique cohorts (limit to recent cohorts if too many)
        cohorts = retention_data['cohort_period'].unique()
        if len(cohorts) > 12:
            cohorts = cohorts[-12:]  # Show most recent 12

        # Use a color palette
        colors = sns.color_palette("husl", n_colors=len(cohorts))

        for i, cohort in enumerate(cohorts):
            cohort_df = retention_data[retention_data['cohort_period'] == cohort]
            cohort_label = format_period(cohort, self.cohort_grain)

            ax.plot(cohort_df['tenure_periods'], cohort_df['active_rate_pct'],
                   marker='o', label=cohort_label, color=colors[i], linewidth=2)

        grain_label = self.period_grain + 's'
        ax.set_xlabel(f'Tenure ({grain_label} since acquisition)', fontsize=12)
        ax.set_ylabel('Active Rate (% of original cohort)', fontsize=12)
        ax.set_title('Customer Retention by Cohort', fontsize=14, fontweight='bold')
        ax.legend(title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=9)
        ax.grid(True, alpha=0.3)
        ax.set_ylim(0, 105)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens3_retention_curves.png',
                   dpi=self.config.get('output.chart_dpi', 150), bbox_inches='tight')
        plt.close()

    def _create_retention_heatmap(self, retention_data: pd.DataFrame):
        """Create retention heatmap."""
        # Pivot data for heatmap
        pivot_data = retention_data.pivot(
            index='cohort_label',
            columns='tenure_periods',
            values='active_rate_pct'
        )

        # Limit rows if too many
        if len(pivot_data) > 16:
            pivot_data = pivot_data.iloc[-16:]

        fig, ax = plt.subplots(figsize=(14, max(8, len(pivot_data) * 0.5)))

        sns.heatmap(pivot_data, annot=True, fmt='.1f', cmap='YlOrRd_r',
                   cbar_kws={'label': 'Active Rate (%)'}, linewidths=0.5,
                   vmin=0, vmax=100, ax=ax)

        ax.set_title('Cohort Retention Heatmap', fontsize=14, fontweight='bold')
        ax.set_xlabel(f'Tenure ({self.period_grain}s since acquisition)', fontsize=12)
        ax.set_ylabel('Cohort', fontsize=12)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens3_retention_heatmap.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _create_revenue_per_customer_chart(self, evolution_data: pd.DataFrame):
        """Create revenue per active customer by tenure chart."""
        fig, ax = plt.subplots(figsize=(12, 7))

        cohorts = evolution_data['cohort_period'].unique()
        if len(cohorts) > 12:
            cohorts = cohorts[-12:]

        colors = sns.color_palette("husl", n_colors=len(cohorts))

        for i, cohort in enumerate(cohorts):
            cohort_df = evolution_data[evolution_data['cohort_period'] == cohort]
            cohort_label = format_period(cohort, self.cohort_grain)

            ax.plot(cohort_df['tenure_periods'], cohort_df['avg_revenue_per_active_customer'],
                   marker='o', label=cohort_label, color=colors[i], linewidth=2)

        ax.set_xlabel(f'Tenure ({self.period_grain}s since acquisition)', fontsize=12)
        ax.set_ylabel('Avg Revenue per Active Customer ($)', fontsize=12)
        ax.set_title('Revenue per Active Customer by Tenure', fontsize=14, fontweight='bold')
        ax.legend(title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=9)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens3_revenue_per_customer.png',
                   dpi=self.config.get('output.chart_dpi', 150), bbox_inches='tight')
        plt.close()

    def _create_orders_per_customer_chart(self, evolution_data: pd.DataFrame):
        """Create orders per active customer by tenure chart."""
        fig, ax = plt.subplots(figsize=(12, 7))

        cohorts = evolution_data['cohort_period'].unique()
        if len(cohorts) > 12:
            cohorts = cohorts[-12:]

        colors = sns.color_palette("husl", n_colors=len(cohorts))

        for i, cohort in enumerate(cohorts):
            cohort_df = evolution_data[evolution_data['cohort_period'] == cohort]
            cohort_label = format_period(cohort, self.cohort_grain)

            ax.plot(cohort_df['tenure_periods'], cohort_df['avg_orders_per_active_customer'],
                   marker='o', label=cohort_label, color=colors[i], linewidth=2)

        ax.set_xlabel(f'Tenure ({self.period_grain}s since acquisition)', fontsize=12)
        ax.set_ylabel('Avg Orders per Active Customer', fontsize=12)
        ax.set_title('Order Frequency by Tenure', fontsize=14, fontweight='bold')
        ax.legend(title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=9)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens3_orders_per_customer.png',
                   dpi=self.config.get('output.chart_dpi', 150), bbox_inches='tight')
        plt.close()

    def _create_aov_by_tenure_chart(self, evolution_data: pd.DataFrame):
        """Create AOV by tenure chart."""
        fig, ax = plt.subplots(figsize=(12, 7))

        cohorts = evolution_data['cohort_period'].unique()
        if len(cohorts) > 12:
            cohorts = cohorts[-12:]

        colors = sns.color_palette("husl", n_colors=len(cohorts))

        for i, cohort in enumerate(cohorts):
            cohort_df = evolution_data[evolution_data['cohort_period'] == cohort]
            cohort_label = format_period(cohort, self.cohort_grain)

            ax.plot(cohort_df['tenure_periods'], cohort_df['avg_order_value'],
                   marker='o', label=cohort_label, color=colors[i], linewidth=2)

        ax.set_xlabel(f'Tenure ({self.period_grain}s since acquisition)', fontsize=12)
        ax.set_ylabel('Average Order Value ($)', fontsize=12)
        ax.set_title('Average Order Value by Tenure', fontsize=14, fontweight='bold')
        ax.legend(title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=9)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens3_aov_by_tenure.png',
                   dpi=self.config.get('output.chart_dpi', 150), bbox_inches='tight')
        plt.close()

    def _create_cohort_revenue_decay_chart(self, evolution_data: pd.DataFrame):
        """Create cohort revenue decay chart."""
        fig, ax = plt.subplots(figsize=(12, 7))

        cohorts = evolution_data['cohort_period'].unique()
        if len(cohorts) > 12:
            cohorts = cohorts[-12:]

        colors = sns.color_palette("husl", n_colors=len(cohorts))

        for i, cohort in enumerate(cohorts):
            cohort_df = evolution_data[evolution_data['cohort_period'] == cohort]
            cohort_label = format_period(cohort, self.cohort_grain)

            # Normalize to tenure 0 = 100
            if len(cohort_df) > 0 and cohort_df['cohort_revenue'].iloc[0] > 0:
                normalized = (cohort_df['cohort_revenue'] /
                            cohort_df['cohort_revenue'].iloc[0] * 100)
            else:
                normalized = cohort_df['cohort_revenue']

            ax.plot(cohort_df['tenure_periods'], normalized,
                   marker='o', label=cohort_label, color=colors[i], linewidth=2)

        ax.set_xlabel(f'Tenure ({self.period_grain}s since acquisition)', fontsize=12)
        ax.set_ylabel('Cohort Revenue (Index, Tenure 0 = 100)', fontsize=12)
        ax.set_title('Cohort Revenue Decay', fontsize=14, fontweight='bold')
        ax.legend(title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=9)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens3_cohort_revenue_decay.png',
                   dpi=self.config.get('output.chart_dpi', 150), bbox_inches='tight')
        plt.close()

    def _analyze_repeat_timing(self) -> pd.DataFrame:
        """Analyze time to second purchase."""
        sql = """
        WITH customer_purchases AS (
            SELECT
                t.customer_id,
                fp.cohort_period,
                fp.first_purchase_date,
                t.transaction_date,
                ROW_NUMBER() OVER (PARTITION BY t.customer_id
                                  ORDER BY t.transaction_date) AS purchase_num
            FROM transactions t
            JOIN customer_first_purchase fp
                ON t.customer_id = fp.customer_id
        ),
        second_purchase AS (
            SELECT
                customer_id,
                cohort_period,
                first_purchase_date,
                transaction_date AS second_purchase_date,
                DATEDIFF('day', first_purchase_date, transaction_date) AS days_to_second
            FROM customer_purchases
            WHERE purchase_num = 2
        )
        SELECT
            cohort_period,
            COUNT(*) AS repeat_buyers,
            ROUND(AVG(days_to_second), 0) AS avg_days_to_second,
            MIN(days_to_second) AS min_days,
            MAX(days_to_second) AS max_days
        FROM second_purchase
        GROUP BY cohort_period
        ORDER BY cohort_period
        """

        try:
            df = self.db.run_query(sql)
            df['cohort_label'] = df['cohort_period'].apply(
                lambda x: format_period(x, self.cohort_grain)
            )
            return df
        except Exception as e:
            print(f"Warning: Could not compute repeat timing: {e}")
            return pd.DataFrame()

    def _create_time_to_second_purchase_chart(self, repeat_timing: pd.DataFrame):
        """Create time to second purchase distribution chart."""
        # Show distribution for a few recent cohorts
        fig, ax = plt.subplots(figsize=(10, 6))

        cohorts_to_show = repeat_timing['cohort_label'].tail(5).tolist()

        # Create a simple bar chart of averages
        recent_timing = repeat_timing[repeat_timing['cohort_label'].isin(cohorts_to_show)]

        ax.barh(recent_timing['cohort_label'], recent_timing['avg_days_to_second'],
               color='steelblue', alpha=0.7)

        ax.set_xlabel('Average Days to Second Purchase', fontsize=12)
        ax.set_ylabel('Cohort', fontsize=12)
        ax.set_title('Time to Second Purchase by Cohort', fontsize=14, fontweight='bold')
        ax.grid(True, alpha=0.3, axis='x')

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens3_time_to_second_purchase.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _generate_report(self, retention_data: pd.DataFrame,
                        evolution_data: pd.DataFrame, repeat_timing: pd.DataFrame):
        """Generate markdown report."""
        def fmt_num(x): return f"{x:,.0f}" if isinstance(x, (int, float)) else x
        def fmt_pct(x): return f"{x:.1f}%" if isinstance(x, (int, float)) else x

        num_cohorts = retention_data['cohort_period'].nunique()

        # Compute key metrics
        tenure_1_retention = retention_data[
            retention_data['tenure_periods'] == 1
        ]['active_rate_pct'].mean()

        report = f"""# Lens 3: How Does Customer Cohort Behavior Evolve?

**Cohort grain:** {self.cohort_grain}
**Period grain:** {self.period_grain}
**Analysis period:** {self.config.get('time.analysis_start')} to {self.config.get('time.analysis_end')}
**Number of cohorts:** {num_cohorts}

## Summary

This lens tracks how customer behavior changes as cohorts age. We examine retention curves,
spending patterns, and order frequency across the customer lifecycle.

## Retention Curves

![Retention curves](charts/lens3_retention_curves.png)

### Key Findings

**First-period retention (Tenure 1):** On average, {fmt_pct(tenure_1_retention)} of customers
who make their first purchase return to buy again in the next period. This "tenure 1 cliff"
represents the steepest drop-off in the customer lifecycle.

The retention curves show how each cohort's active customer base decays over time. This is NOT
survival-curve retention (which requires continuous activity) — customers who skip periods but
return later still count as active.

### Retention Heatmap

![Retention heatmap](charts/lens3_retention_heatmap.png)

The heatmap provides an at-a-glance view of retention patterns across all cohorts and tenure periods.
Darker cells indicate higher retention rates.

## Revenue Per Active Customer

![Revenue per customer by tenure](charts/lens3_revenue_per_customer.png)

**Important Note:** Revenue per *active* customer often increases with tenure. This is primarily
a **composition effect** — lower-value customers lapse, so the surviving pool skews toward heavier
buyers. It does NOT necessarily mean individual customers are spending more over time.

To isolate genuine behavior change from composition effects, Lens 2's retained customer analysis
provides a cleaner measure.

## Order Frequency by Tenure

![Orders per customer](charts/lens3_orders_per_customer.png)

This chart shows how the average number of orders per active customer changes with tenure. An
increasing trend suggests that customers who remain active are transacting more frequently over time.

## Average Order Value by Tenure

![AOV by tenure](charts/lens3_aov_by_tenure.png)

Average order value trends reveal whether customers trade up to higher-value items over time (genuine
AOV growth) or whether spending per transaction remains stable. Unlike revenue per customer, AOV is
less affected by retention composition effects.

## Cohort Revenue Over Time

![Cohort revenue decay](charts/lens3_cohort_revenue_decay.png)

This chart shows total revenue generated by each cohort at each tenure period, indexed to their
acquisition period (tenure 0 = 100). It combines the effects of retention decay and per-customer
spending evolution.

A rapidly declining curve indicates that most of a cohort's lifetime value is realized early.
Flatter curves suggest more sustained revenue streams from repeat purchases.

"""

        # Add repeat timing section if data available
        if len(repeat_timing) > 0:
            avg_days_overall = repeat_timing['avg_days_to_second'].mean()

            report += f"""## Time to Second Purchase

![Time to second purchase](charts/lens3_time_to_second_purchase.png)

### Summary by Cohort

| Cohort | Repeat Buyers | Avg Days to 2nd Purchase | Min Days | Max Days |
|--------|---------------|--------------------------|----------|----------|
"""

            for _, row in repeat_timing.tail(10).iterrows():
                report += f"| {row['cohort_label']} | {fmt_num(row['repeat_buyers'])} | "
                report += f"{fmt_num(row['avg_days_to_second'])} | {fmt_num(row['min_days'])} | "
                report += f"{fmt_num(row['max_days'])} |\n"

            report += f"""
**Overall average time to second purchase:** {avg_days_overall:.0f} days

This metric indicates how quickly first-time buyers convert to repeat customers. Shorter times
suggest stronger product-market fit and effective retention strategies. Longer times may indicate
opportunity for targeted reactivation campaigns.
"""

        report += """
---

_Report generated by Customer-Base Audit Pipeline_
"""

        # Write report
        report_path = self.output_dir / "03_cohort_evolution.md"
        with open(report_path, 'w') as f:
            f.write(report)

        print(f"Report saved to: {report_path}")
