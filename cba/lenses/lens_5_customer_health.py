"""
Lens 5: Customer Health (C3 - Customer Cohort Charts)

This lens creates stacked area charts showing how different cohorts contribute to
business performance over calendar time. It reveals whether growth is driven by
new customer acquisition or sustained engagement from older cohorts.
"""

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path
from ..utils import format_period


class CustomerHealthLens:
    """
    Customer Health (C3) analysis.

    This lens stacks cohort contributions over calendar time to show:
    - How much of each period's revenue comes from each cohort vintage
    - Whether the business depends on new cohorts or has a healthy retained base
    - How cohort mix changes over time
    """

    def __init__(self, db, config, output_dir='output'):
        self.db = db
        self.config = config
        self.output_dir = Path(output_dir)
        self.charts_dir = self.output_dir / 'charts'
        self.charts_dir.mkdir(parents=True, exist_ok=True)

        self.period_grain = config.get('time.period_grain', 'quarter')
        self.current_period = config.get('time.current_period')

    def run(self):
        """Execute the complete Customer Health analysis."""
        print("=== Lens 5: Customer Health (C3) ===")

        # Load cohort-period data
        print("Loading cohort-period activity data...")
        cohort_period_data = self._load_cohort_period_data()

        # Create C3 charts
        print("Creating stacked cohort charts...")
        self._create_revenue_c3_chart(cohort_period_data)
        self._create_customer_c3_chart(cohort_period_data)
        self._create_orders_c3_chart(cohort_period_data)

        # Create proportion charts (100% stacked)
        print("Creating cohort proportion charts...")
        self._create_revenue_proportion_chart(cohort_period_data)
        self._create_customer_proportion_chart(cohort_period_data)

        # Cohort maturity analysis
        print("Analyzing cohort maturity...")
        maturity_stats = self._compute_cohort_maturity(cohort_period_data)

        # Generate report
        print("Generating report...")
        self._generate_report(cohort_period_data, maturity_stats)

        print(f"Report saved to: {self.output_dir}/05_customer_health.md")
        print("✓ Lens 5 complete\n")

        return {
            'cohort_period_data': cohort_period_data,
            'maturity_stats': maturity_stats
        }

    def _load_cohort_period_data(self):
        """Load cohort activity by calendar period."""
        sql = """
        SELECT
            cohort_period,
            period,
            active_customers,
            cohort_orders as total_orders,
            cohort_revenue as total_revenue,
            avg_revenue_per_customer as revenue_per_customer,
            avg_orders_per_customer as orders_per_customer
        FROM period_cohort_summary
        ORDER BY period, cohort_period
        """
        df = self.db.run_query(sql)

        # Convert to datetime for proper sorting
        df['period_dt'] = pd.to_datetime(df['period'])
        df['cohort_dt'] = pd.to_datetime(df['cohort_period'])
        df['cohort'] = df['cohort_period']  # Add alias for easier reference

        return df

    def _create_revenue_c3_chart(self, df):
        """Create stacked area chart of revenue by cohort over time."""
        # Pivot to cohorts as columns, periods as rows
        pivot = df.pivot(index='period_dt', columns='cohort', values='total_revenue')

        # Limit to top 15 cohorts by total revenue to avoid clutter
        cohort_totals = pivot.sum().sort_values(ascending=False)
        top_cohorts = cohort_totals.head(15).index
        pivot_top = pivot[top_cohorts]

        # Fill NAs with 0 for stacking
        pivot_top = pivot_top.fillna(0)

        # Create stacked area chart
        fig, ax = plt.subplots(figsize=(12, 7))

        # Use a color palette with enough colors
        colors = sns.color_palette('tab20', n_colors=len(top_cohorts))

        pivot_top.plot.area(ax=ax, color=colors, alpha=0.8, linewidth=0.5)

        ax.set_title('Revenue by Cohort Over Time', fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Calendar Period', fontsize=11)
        ax.set_ylabel('Total Revenue ($)', fontsize=11)

        # Format y-axis
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'${x/1000:.0f}K' if x >= 1000 else f'${x:.0f}'))

        # Format legend
        handles, labels = ax.get_legend_handles_labels()
        formatted_labels = [format_period(pd.to_datetime(label), self.period_grain) for label in labels]
        ax.legend(handles[::-1], formatted_labels[::-1],
                 title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left',
                 fontsize=8, title_fontsize=9)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens5_revenue_c3.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_customer_c3_chart(self, df):
        """Create stacked area chart of active customers by cohort over time."""
        pivot = df.pivot(index='period_dt', columns='cohort', values='active_customers')

        # Limit to top 15 cohorts by customer count
        cohort_totals = pivot.sum().sort_values(ascending=False)
        top_cohorts = cohort_totals.head(15).index
        pivot_top = pivot[top_cohorts]

        pivot_top = pivot_top.fillna(0)

        fig, ax = plt.subplots(figsize=(12, 7))
        colors = sns.color_palette('tab20', n_colors=len(top_cohorts))

        pivot_top.plot.area(ax=ax, color=colors, alpha=0.8, linewidth=0.5)

        ax.set_title('Active Customers by Cohort Over Time', fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Calendar Period', fontsize=11)
        ax.set_ylabel('Active Customers', fontsize=11)

        # Format y-axis
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{x:,.0f}'))

        # Format legend
        handles, labels = ax.get_legend_handles_labels()
        formatted_labels = [format_period(pd.to_datetime(label), self.period_grain) for label in labels]
        ax.legend(handles[::-1], formatted_labels[::-1],
                 title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left',
                 fontsize=8, title_fontsize=9)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens5_customers_c3.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_orders_c3_chart(self, df):
        """Create stacked area chart of orders by cohort over time."""
        pivot = df.pivot(index='period_dt', columns='cohort', values='total_orders')

        # Limit to top 15 cohorts
        cohort_totals = pivot.sum().sort_values(ascending=False)
        top_cohorts = cohort_totals.head(15).index
        pivot_top = pivot[top_cohorts]

        pivot_top = pivot_top.fillna(0)

        fig, ax = plt.subplots(figsize=(12, 7))
        colors = sns.color_palette('tab20', n_colors=len(top_cohorts))

        pivot_top.plot.area(ax=ax, color=colors, alpha=0.8, linewidth=0.5)

        ax.set_title('Orders by Cohort Over Time', fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Calendar Period', fontsize=11)
        ax.set_ylabel('Total Orders', fontsize=11)

        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: f'{x:,.0f}'))

        handles, labels = ax.get_legend_handles_labels()
        formatted_labels = [format_period(pd.to_datetime(label), self.period_grain) for label in labels]
        ax.legend(handles[::-1], formatted_labels[::-1],
                 title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left',
                 fontsize=8, title_fontsize=9)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens5_orders_c3.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_revenue_proportion_chart(self, df):
        """Create 100% stacked area chart showing revenue proportions by cohort."""
        pivot = df.pivot(index='period_dt', columns='cohort', values='total_revenue')

        # Limit to top 12 cohorts, group rest as "Other"
        cohort_totals = pivot.sum().sort_values(ascending=False)
        top_cohorts = cohort_totals.head(12).index

        pivot_top = pivot[top_cohorts].fillna(0)
        other = pivot.drop(columns=top_cohorts).sum(axis=1)
        pivot_top['Other'] = other

        # Calculate percentages
        pivot_pct = pivot_top.div(pivot_top.sum(axis=1), axis=0) * 100

        fig, ax = plt.subplots(figsize=(12, 7))
        colors = sns.color_palette('tab20', n_colors=len(pivot_pct.columns))

        pivot_pct.plot.area(ax=ax, color=colors, alpha=0.8, linewidth=0.5)

        ax.set_title('Revenue Mix by Cohort Over Time (% of Total)',
                    fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Calendar Period', fontsize=11)
        ax.set_ylabel('Revenue Share (%)', fontsize=11)
        ax.set_ylim(0, 100)

        # Format legend
        handles, labels = ax.get_legend_handles_labels()
        formatted_labels = [
            format_period(pd.to_datetime(label), self.period_grain) if label != 'Other' else 'Other'
            for label in labels
        ]
        ax.legend(handles[::-1], formatted_labels[::-1],
                 title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left',
                 fontsize=8, title_fontsize=9)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens5_revenue_proportion.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _create_customer_proportion_chart(self, df):
        """Create 100% stacked area chart showing customer mix by cohort."""
        pivot = df.pivot(index='period_dt', columns='cohort', values='active_customers')

        # Limit to top 12 cohorts
        cohort_totals = pivot.sum().sort_values(ascending=False)
        top_cohorts = cohort_totals.head(12).index

        pivot_top = pivot[top_cohorts].fillna(0)
        other = pivot.drop(columns=top_cohorts).sum(axis=1)
        pivot_top['Other'] = other

        # Calculate percentages
        pivot_pct = pivot_top.div(pivot_top.sum(axis=1), axis=0) * 100

        fig, ax = plt.subplots(figsize=(12, 7))
        colors = sns.color_palette('tab20', n_colors=len(pivot_pct.columns))

        pivot_pct.plot.area(ax=ax, color=colors, alpha=0.8, linewidth=0.5)

        ax.set_title('Customer Mix by Cohort Over Time (% of Total)',
                    fontsize=14, fontweight='bold', pad=20)
        ax.set_xlabel('Calendar Period', fontsize=11)
        ax.set_ylabel('Customer Share (%)', fontsize=11)
        ax.set_ylim(0, 100)

        # Format legend
        handles, labels = ax.get_legend_handles_labels()
        formatted_labels = [
            format_period(pd.to_datetime(label), self.period_grain) if label != 'Other' else 'Other'
            for label in labels
        ]
        ax.legend(handles[::-1], formatted_labels[::-1],
                 title='Cohort', bbox_to_anchor=(1.05, 1), loc='upper left',
                 fontsize=8, title_fontsize=9)

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens5_customer_proportion.png', dpi=150, bbox_inches='tight')
        plt.close()

    def _compute_cohort_maturity(self, df):
        """
        Compute cohort maturity metrics for the most recent period.

        Maturity = proportion of revenue from cohorts older than X periods.
        """
        # Get most recent period
        latest_period = df['period_dt'].max()
        latest_data = df[df['period_dt'] == latest_period].copy()

        # Calculate cohort age in periods
        latest_data['cohort_age_periods'] = (
            (latest_data['period_dt'].dt.year - latest_data['cohort_dt'].dt.year) * 4 +
            (latest_data['period_dt'].dt.quarter - latest_data['cohort_dt'].dt.quarter)
        )

        total_revenue = latest_data['total_revenue'].sum()
        total_customers = latest_data['active_customers'].sum()

        # Revenue from cohorts of different ages
        age_buckets = [
            ('0-1 periods old (new)', latest_data['cohort_age_periods'] <= 1),
            ('2-3 periods old (recent)', (latest_data['cohort_age_periods'] >= 2) & (latest_data['cohort_age_periods'] <= 3)),
            ('4-7 periods old (maturing)', (latest_data['cohort_age_periods'] >= 4) & (latest_data['cohort_age_periods'] <= 7)),
            ('8+ periods old (mature)', latest_data['cohort_age_periods'] >= 8),
        ]

        maturity_breakdown = []
        for label, mask in age_buckets:
            revenue = latest_data.loc[mask, 'total_revenue'].sum()
            customers = latest_data.loc[mask, 'active_customers'].sum()
            cohort_count = mask.sum()

            maturity_breakdown.append({
                'age_bucket': label,
                'revenue': revenue,
                'revenue_pct': 100 * revenue / total_revenue if total_revenue > 0 else 0,
                'customers': customers,
                'customers_pct': 100 * customers / total_customers if total_customers > 0 else 0,
                'cohort_count': cohort_count
            })

        return pd.DataFrame(maturity_breakdown)

    def _generate_report(self, df, maturity_stats):
        """Generate markdown report for Lens 5."""
        report = f"""# Lens 5: Customer Health (C3 - Customer Cohort Charts)

**Cohort grain:** {self.period_grain}
**Analysis period:** {df['period_dt'].min().strftime('%Y-%m-%d')} to {df['period_dt'].max().strftime('%Y-%m-%d')}
**Current period:** {self.current_period}

## Summary

This lens shows how different cohort vintages contribute to business performance over calendar time.
The C3 (Customer Cohort Charts) reveal whether growth is driven by new acquisition or sustained
engagement from older cohorts, and whether the business has a healthy retained base.

## Revenue by Cohort Over Time

![Revenue C3](charts/lens5_revenue_c3.png)

This stacked area chart shows total revenue by cohort for each calendar period. The chart answers:
- **How much of current revenue comes from recent vs. older cohorts?**
- **Is revenue growing due to new cohorts or expanding spend from existing cohorts?**
- **Which cohort vintages are the most valuable contributors?**

A healthy business typically shows sustained contribution from older cohorts (not just new ones).

## Active Customers by Cohort Over Time

![Customers C3](charts/lens5_customers_c3.png)

This shows the number of active customers from each cohort in each period. The visualization reveals:
- **Retention decay:** How quickly cohorts shrink over time
- **Acquisition trends:** How new cohort sizes change
- **Customer base composition:** What proportion of the active base comes from each vintage

## Orders by Cohort Over Time

![Orders C3](charts/lens5_orders_c3.png)

This shows transaction volume by cohort over time, revealing:
- **Which cohorts generate the most transaction activity**
- **Whether older cohorts remain engaged or taper off**
- **How order volume trends compare to customer count trends**

## Revenue Mix by Cohort (Proportional View)

![Revenue proportions](charts/lens5_revenue_proportion.png)

This 100% stacked chart shows each cohort's share of total revenue over time. Key insights:
- **New vs. mature balance:** What % comes from recent cohorts vs. older vintages?
- **Concentration risk:** Is revenue overly dependent on one or two cohorts?
- **Retention health:** Do older cohorts maintain meaningful contribution or vanish quickly?

## Customer Mix by Cohort (Proportional View)

![Customer proportions](charts/lens5_customer_proportion.png)

This shows each cohort's share of total active customers over time, revealing:
- **Base composition:** How much of the active base is new vs. retained?
- **Acquisition vs. retention balance:** Is growth driven by new cohorts or retained engagement?

## Cohort Maturity Analysis

The table below breaks down the current period's business by cohort age:

"""
        # Add maturity table
        report += "| Age Bucket | Revenue | % of Total Revenue | Active Customers | % of Total Customers | Cohorts |\n"
        report += "|------------|---------|-------------------|------------------|---------------------|----------|\n"

        for _, row in maturity_stats.iterrows():
            report += f"| {row['age_bucket']} | ${row['revenue']:,.0f} | {row['revenue_pct']:.1f}% | {row['customers']:,.0f} | {row['customers_pct']:.1f}% | {row['cohort_count']} |\n"

        report += """
### Interpretation

- **Heavy dependence on new cohorts** suggests the business relies on acquisition and may struggle with retention
- **Balanced mix across age buckets** indicates healthy retention and sustainable growth
- **High contribution from mature cohorts** shows strong long-term customer value

---

_Report generated by Customer-Base Audit Pipeline_
"""

        # Write report
        report_path = self.output_dir / '05_customer_health.md'
        with open(report_path, 'w') as f:
            f.write(report)
