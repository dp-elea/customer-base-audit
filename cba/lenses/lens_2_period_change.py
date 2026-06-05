"""
Lens 2: What Changed Since Last Period?

Performs multiplicative decomposition of revenue changes between two periods.
"""

from pathlib import Path
from typing import Dict, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from ..config import AuditConfig
from ..db import Database
from ..utils import parse_period, format_period, is_sequential_periods


class PeriodChangeLens:
    """Lens 2: Period-over-period change analysis."""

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

        # Get period configuration
        self.current_period_str = config.get('time.current_period')
        self.prior_period_str = config.get('time.prior_period')
        self.period_grain = config.get('time.period_grain', 'quarter')

        # Parse periods
        self.current_period_date = parse_period(self.current_period_str, self.period_grain)
        self.prior_period_date = parse_period(self.prior_period_str, self.period_grain)

        # Check if sequential
        self.is_sequential = is_sequential_periods(
            self.prior_period_str, self.current_period_str, self.period_grain
        )

    def run(self) -> Dict:
        """
        Run all analyses for this lens.

        Returns:
            Dictionary with analysis results
        """
        print("\n=== Lens 2: Period Change Analysis ===")
        print(f"Comparing: {self.prior_period_str} → {self.current_period_str}")
        print(f"Type: {'Sequential' if self.is_sequential else 'Year-over-year'}")

        # Analysis 2.1: Period aggregates
        print("Loading period aggregates...")
        period_data = self._get_period_aggregates()

        if len(period_data) < 2:
            raise ValueError(
                f"Not enough data for comparison. Found {len(period_data)} period(s). "
                f"Need both {self.prior_period_str} and {self.current_period_str}"
            )

        prior_row = period_data[period_data['period'] == self.prior_period_date].iloc[0]
        current_row = period_data[period_data['period'] == self.current_period_date].iloc[0]

        prior_dict = prior_row.to_dict()
        current_dict = current_row.to_dict()

        # Analysis 2.2: Multiplicative decomposition
        print("Performing multiplicative decomposition...")
        decomp = self._multiplicative_decomposition(current_dict, prior_dict)

        # Analysis 2.3: Waterfall charts
        print("Creating waterfall charts...")
        self._create_waterfall_chart(prior_dict, current_dict, decomp, 'revenue')
        if prior_dict.get('total_margin') and current_dict.get('total_margin'):
            self._create_waterfall_chart(prior_dict, current_dict, decomp, 'margin')

        # Analysis 2.4: Customer flow
        print("Analyzing customer flow...")
        customer_flow = self._analyze_customer_flow()

        # Analysis 2.5: Retained customer behavior
        print("Analyzing retained customer behavior...")
        retained_behavior = self._analyze_retained_behavior()

        # Generate report
        print("Generating report...")
        self._generate_report(prior_dict, current_dict, decomp, customer_flow, retained_behavior)

        print("✓ Lens 2 complete\n")

        return {
            'prior': prior_dict,
            'current': current_dict,
            'decomposition': decomp,
            'customer_flow': customer_flow,
            'retained_behavior': retained_behavior,
        }

    def _get_period_aggregates(self) -> pd.DataFrame:
        """Get period-level aggregates for comparison."""
        sql = f"""
        SELECT
            period,
            COUNT(DISTINCT customer_id) AS active_customers,
            SUM(num_orders) AS total_orders,
            SUM(total_revenue) AS total_revenue,
            SUM(total_margin) AS total_margin,

            -- Derived ratios
            ROUND(SUM(num_orders) * 1.0 / COUNT(DISTINCT customer_id), 2) AS orders_per_customer,
            ROUND(SUM(total_revenue) / NULLIF(SUM(num_orders), 0), 2) AS avg_order_value,
            ROUND(SUM(total_margin) / NULLIF(SUM(total_revenue), 0), 4) AS margin_rate

        FROM customer_period_summary
        WHERE period IN ('{self.prior_period_date}', '{self.current_period_date}')
        GROUP BY period
        ORDER BY period
        """
        return self.db.run_query(sql)

    def _multiplicative_decomposition(self, current: Dict, prior: Dict) -> Dict:
        """
        Compute multiplicative decomposition of revenue change.

        Revenue_t / Revenue_t-1 = (Customers_t / Customers_t-1)
                                × (OPC_t / OPC_t-1)
                                × (AOV_t / AOV_t-1)
        """
        # Customer ratio
        cust_ratio = current['active_customers'] / prior['active_customers']

        # Orders per customer ratio
        opc_prior = prior['total_orders'] / prior['active_customers']
        opc_current = current['total_orders'] / current['active_customers']
        opc_ratio = opc_current / opc_prior

        # Average order value ratio
        aov_prior = prior['total_revenue'] / prior['total_orders']
        aov_current = current['total_revenue'] / current['total_orders']
        aov_ratio = aov_current / aov_prior

        # Revenue ratio (for verification)
        revenue_ratio = current['total_revenue'] / prior['total_revenue']

        # Margin decomposition
        margin_ratio = None
        margin_rate_ratio = None
        if current.get('total_margin') and prior.get('total_margin'):
            margin_ratio = current['total_margin'] / prior['total_margin']
            margin_rate_prior = prior['total_margin'] / prior['total_revenue']
            margin_rate_current = current['total_margin'] / current['total_revenue']
            margin_rate_ratio = margin_rate_current / margin_rate_prior

        return {
            'revenue_ratio': revenue_ratio,
            'customer_ratio': cust_ratio,
            'frequency_ratio': opc_ratio,
            'aov_ratio': aov_ratio,
            'margin_ratio': margin_ratio,
            'margin_rate_ratio': margin_rate_ratio,
            # Percentage contributions (approximate)
            'customer_pct': (cust_ratio - 1) * 100,
            'frequency_pct': (opc_ratio - 1) * 100,
            'aov_pct': (aov_ratio - 1) * 100,
            'margin_rate_pct': (margin_rate_ratio - 1) * 100 if margin_rate_ratio else None,
            # Dollar contributions
            'prior_revenue': prior['total_revenue'],
            'current_revenue': current['total_revenue'],
            'revenue_change': current['total_revenue'] - prior['total_revenue'],
        }

    def _create_waterfall_chart(self, prior: Dict, current: Dict, decomp: Dict, metric: str):
        """Create waterfall chart showing decomposition."""
        if metric == 'revenue':
            start_val = prior['total_revenue']
            end_val = current['total_revenue']

            # Calculate dollar contributions
            customer_contrib = start_val * (decomp['customer_ratio'] - 1)
            freq_contrib = start_val * decomp['customer_ratio'] * (decomp['frequency_ratio'] - 1)
            aov_contrib = start_val * decomp['customer_ratio'] * decomp['frequency_ratio'] * \
                         (decomp['aov_ratio'] - 1)

            labels = ['Prior Period', 'Customer\nCount', 'Orders per\nCustomer',
                     'Avg Order\nValue', 'Current Period']
            values = [0, customer_contrib, freq_contrib, aov_contrib, 0]
            filename = 'lens2_waterfall_revenue.png'
            title = 'Revenue Change Decomposition'

        else:  # margin
            start_val = prior['total_margin']
            end_val = current['total_margin']

            customer_contrib = start_val * (decomp['customer_ratio'] - 1)
            freq_contrib = start_val * decomp['customer_ratio'] * (decomp['frequency_ratio'] - 1)
            aov_contrib = start_val * decomp['customer_ratio'] * decomp['frequency_ratio'] * \
                         (decomp['aov_ratio'] - 1)
            margin_rate_contrib = start_val * decomp['customer_ratio'] * \
                                 decomp['frequency_ratio'] * decomp['aov_ratio'] * \
                                 (decomp['margin_rate_ratio'] - 1)

            labels = ['Prior Period', 'Customer\nCount', 'Orders per\nCustomer',
                     'Avg Order\nValue', 'Margin\nRate', 'Current Period']
            values = [0, customer_contrib, freq_contrib, aov_contrib, margin_rate_contrib, 0]
            filename = 'lens2_waterfall_margin.png'
            title = 'Margin Change Decomposition'

        # Create waterfall
        fig, ax = plt.subplots(figsize=(12, 6))

        # Calculate positions
        positions = []
        current_height = start_val

        for i, val in enumerate(values):
            if i == 0:  # Start bar
                positions.append((0, start_val))
            elif i == len(values) - 1:  # End bar
                positions.append((0, end_val))
            else:  # Middle bars (floating)
                positions.append((current_height, val))
                current_height += val

        # Draw bars
        x_positions = range(len(labels))
        colors = []

        for i, (bottom, height) in enumerate(positions):
            if i == 0 or i == len(positions) - 1:  # Start/end bars
                color = 'lightgray'
                ax.bar(i, positions[i][1], bottom=0, color=color, edgecolor='black', width=0.6)
            else:  # Contribution bars
                color = 'green' if height >= 0 else 'red'
                ax.bar(i, abs(height), bottom=bottom if height >= 0 else bottom + height,
                      color=color, alpha=0.7, edgecolor='black', width=0.6)

                # Add value labels
                label_y = bottom + height / 2
                label_text = f"${abs(height):,.0f}\n({abs(height/start_val)*100:.1f}%)"
                ax.text(i, label_y, label_text, ha='center', va='center',
                       fontsize=9, fontweight='bold')

        # Add connecting lines
        for i in range(len(positions) - 1):
            if i == 0:
                y_start = start_val
            else:
                y_start = positions[i][0] + positions[i][1]

            if i + 1 == len(positions) - 1:
                y_end = end_val
            else:
                y_end = positions[i + 1][0]

            ax.plot([i + 0.3, i + 0.7], [y_start, y_end], 'k--', alpha=0.3, linewidth=1)

        # Labels and formatting
        ax.set_xticks(x_positions)
        ax.set_xticklabels(labels, fontsize=10)
        ax.set_ylabel(f'{metric.capitalize()} ($)', fontsize=12)
        ax.set_title(title, fontsize=14, fontweight='bold')
        ax.grid(True, alpha=0.3, axis='y')

        # Add start/end value labels
        ax.text(0, start_val + (end_val - start_val) * 0.05, f'${start_val:,.0f}',
               ha='center', fontsize=10, fontweight='bold')
        ax.text(len(labels) - 1, end_val + (end_val - start_val) * 0.05, f'${end_val:,.0f}',
               ha='center', fontsize=10, fontweight='bold')

        plt.tight_layout()
        plt.savefig(self.charts_dir / filename, dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _analyze_customer_flow(self) -> pd.DataFrame:
        """Analyze customer flow between periods (retained, new, lapsed)."""
        sql = f"""
        WITH prior_customers AS (
            SELECT DISTINCT customer_id
            FROM customer_period_summary
            WHERE period = '{self.prior_period_date}'
        ),
        current_customers AS (
            SELECT DISTINCT customer_id
            FROM customer_period_summary
            WHERE period = '{self.current_period_date}'
        ),
        segments AS (
            -- Retained
            SELECT
                'Retained' AS segment,
                COUNT(*) AS num_customers,
                SUM(cps.total_revenue) AS total_revenue,
                AVG(cps.total_revenue) AS avg_revenue
            FROM prior_customers p
            JOIN current_customers c ON p.customer_id = c.customer_id
            JOIN customer_period_summary cps
                ON c.customer_id = cps.customer_id
                AND cps.period = '{self.current_period_date}'

            UNION ALL

            -- New (first-time)
            SELECT
                'New (first-time)' AS segment,
                COUNT(*) AS num_customers,
                SUM(cps.total_revenue) AS total_revenue,
                AVG(cps.total_revenue) AS avg_revenue
            FROM current_customers c
            LEFT JOIN prior_customers p ON c.customer_id = p.customer_id
            JOIN customer_first_purchase fp ON c.customer_id = fp.customer_id
            JOIN customer_period_summary cps
                ON c.customer_id = cps.customer_id
                AND cps.period = '{self.current_period_date}'
            WHERE p.customer_id IS NULL
              AND fp.first_purchase_date >= '{self.current_period_date}'

            UNION ALL

            -- Reactivated
            SELECT
                'Reactivated' AS segment,
                COUNT(*) AS num_customers,
                SUM(cps.total_revenue) AS total_revenue,
                AVG(cps.total_revenue) AS avg_revenue
            FROM current_customers c
            LEFT JOIN prior_customers p ON c.customer_id = p.customer_id
            JOIN customer_first_purchase fp ON c.customer_id = fp.customer_id
            JOIN customer_period_summary cps
                ON c.customer_id = cps.customer_id
                AND cps.period = '{self.current_period_date}'
            WHERE p.customer_id IS NULL
              AND fp.first_purchase_date < '{self.current_period_date}'

            UNION ALL

            -- Lapsed
            SELECT
                'Lapsed' AS segment,
                COUNT(*) AS num_customers,
                NULL AS total_revenue,
                NULL AS avg_revenue
            FROM prior_customers p
            LEFT JOIN current_customers c ON p.customer_id = c.customer_id
            WHERE c.customer_id IS NULL
        )
        SELECT * FROM segments
        ORDER BY
            CASE segment
                WHEN 'Retained' THEN 1
                WHEN 'New (first-time)' THEN 2
                WHEN 'Reactivated' THEN 3
                WHEN 'Lapsed' THEN 4
            END
        """

        df = self.db.run_query(sql)

        # Create customer flow waterfall chart
        self._create_customer_flow_chart(df)

        return df

    def _create_customer_flow_chart(self, flow_df: pd.DataFrame):
        """Create waterfall chart for customer flow."""
        # Get values
        retained = flow_df[flow_df['segment'] == 'Retained']['num_customers'].iloc[0]
        new = flow_df[flow_df['segment'] == 'New (first-time)']['num_customers'].iloc[0]
        reactivated = flow_df[flow_df['segment'] == 'Reactivated']['num_customers'].iloc[0]
        lapsed = flow_df[flow_df['segment'] == 'Lapsed']['num_customers'].iloc[0]

        prior_total = retained + lapsed
        current_total = retained + new + reactivated

        labels = ['Prior Period', 'Lapsed', 'New', 'Reactivated', 'Current Period']
        values = [0, -lapsed, new, reactivated, 0]

        # Create waterfall
        fig, ax = plt.subplots(figsize=(10, 6))

        positions = []
        current_height = prior_total

        for i, val in enumerate(values):
            if i == 0:
                positions.append((0, prior_total))
            elif i == len(values) - 1:
                positions.append((0, current_total))
            else:
                positions.append((current_height, val))
                current_height += val

        x_positions = range(len(labels))

        for i, (bottom, height) in enumerate(positions):
            if i == 0 or i == len(positions) - 1:
                color = 'lightgray'
                ax.bar(i, positions[i][1], bottom=0, color=color, edgecolor='black', width=0.6)
            else:
                color = 'green' if height >= 0 else 'red'
                ax.bar(i, abs(height), bottom=bottom if height >= 0 else bottom + height,
                      color=color, alpha=0.7, edgecolor='black', width=0.6)

                label_y = bottom + height / 2
                ax.text(i, label_y, f"{int(abs(height)):,}", ha='center', va='center',
                       fontsize=10, fontweight='bold')

        ax.set_xticks(x_positions)
        ax.set_xticklabels(labels, fontsize=10)
        ax.set_ylabel('Number of Customers', fontsize=12)
        ax.set_title('Customer Flow Between Periods', fontsize=14, fontweight='bold')
        ax.grid(True, alpha=0.3, axis='y')

        plt.tight_layout()
        plt.savefig(self.charts_dir / 'lens2_customer_flow.png',
                   dpi=self.config.get('output.chart_dpi', 150))
        plt.close()

    def _analyze_retained_behavior(self) -> pd.DataFrame:
        """Analyze behavior changes among retained customers."""
        sql = f"""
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
            WHERE p.period = '{self.prior_period_date}'
              AND c.period = '{self.current_period_date}'
        )
        SELECT
            COUNT(*) AS retained_customers,
            ROUND(AVG(current_revenue - prior_revenue), 2) AS avg_revenue_change,
            ROUND(AVG(current_orders - prior_orders), 2) AS avg_orders_change,
            ROUND(AVG(current_aov - prior_aov), 2) AS avg_aov_change,
            ROUND(100.0 * SUM(CASE WHEN current_revenue > prior_revenue THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_spent_more,
            ROUND(100.0 * SUM(CASE WHEN current_revenue < prior_revenue THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_spent_less,
            ROUND(100.0 * SUM(CASE WHEN current_revenue = prior_revenue THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_spent_same
        FROM both_periods
        """
        return self.db.run_query(sql)

    def _generate_report(self, prior: Dict, current: Dict, decomp: Dict,
                        customer_flow: pd.DataFrame, retained_behavior: pd.DataFrame):
        """Generate markdown report."""
        def fmt_num(x): return f"{x:,.0f}" if isinstance(x, (int, float)) else x
        def fmt_curr(x): return f"${x:,.2f}" if isinstance(x, (int, float)) else x
        def fmt_pct(x): return f"{x:.1f}%" if isinstance(x, (int, float)) else x
        def fmt_change(x): return f"+{x:,.2f}" if x >= 0 else f"{x:,.2f}"

        revenue_change = current['total_revenue'] - prior['total_revenue']
        revenue_change_pct = (revenue_change / prior['total_revenue']) * 100

        comparison_type = "sequential" if self.is_sequential else "year-over-year"

        report = f"""# Lens 2: What Changed Since Last Period?

**Comparing:** {self.prior_period_str} → {self.current_period_str} ({comparison_type})

## Period Summary

| Metric | {self.prior_period_str} | {self.current_period_str} | Change | % Change |
|--------|----------|----------|---------|----------|
| Active customers | {fmt_num(prior['active_customers'])} | {fmt_num(current['active_customers'])} | {fmt_change(current['active_customers'] - prior['active_customers'])} | {fmt_pct((current['active_customers'] / prior['active_customers'] - 1) * 100)} |
| Total orders | {fmt_num(prior['total_orders'])} | {fmt_num(current['total_orders'])} | {fmt_change(current['total_orders'] - prior['total_orders'])} | {fmt_pct((current['total_orders'] / prior['total_orders'] - 1) * 100)} |
| Total revenue | {fmt_curr(prior['total_revenue'])} | {fmt_curr(current['total_revenue'])} | {fmt_curr(revenue_change)} | {fmt_pct(revenue_change_pct)} |
| Orders per customer | {prior['orders_per_customer']:.2f} | {current['orders_per_customer']:.2f} | {fmt_change(current['orders_per_customer'] - prior['orders_per_customer'])} | {fmt_pct((current['orders_per_customer'] / prior['orders_per_customer'] - 1) * 100)} |
| Avg order value | {fmt_curr(prior['avg_order_value'])} | {fmt_curr(current['avg_order_value'])} | {fmt_curr(current['avg_order_value'] - prior['avg_order_value'])} | {fmt_pct((current['avg_order_value'] / prior['avg_order_value'] - 1) * 100)} |
| Margin rate | {fmt_pct(prior['margin_rate'] * 100)} | {fmt_pct(current['margin_rate'] * 100)} | {(current['margin_rate'] - prior['margin_rate']) * 100:.1f}pp | — |

## Revenue Decomposition

Revenue changed by **{fmt_pct(revenue_change_pct)}** ({fmt_curr(revenue_change)}).

The multiplicative decomposition shows:

| Factor | Ratio | Contribution |
|--------|-------|--------------|
| Customer count | {decomp['customer_ratio']:.3f} | {fmt_pct(decomp['customer_pct'])} |
| Orders per customer | {decomp['frequency_ratio']:.3f} | {fmt_pct(decomp['frequency_pct'])} |
| Average order value | {decomp['aov_ratio']:.3f} | {fmt_pct(decomp['aov_pct'])} |
| **Combined (Revenue)** | **{decomp['revenue_ratio']:.3f}** | **{fmt_pct(revenue_change_pct)}** |
"""

        if decomp['margin_rate_ratio']:
            margin_change_pct = (decomp['margin_ratio'] - 1) * 100
            report += f"""| Margin rate | {decomp['margin_rate_ratio']:.3f} | {fmt_pct(decomp['margin_rate_pct'])} |
| **Combined (Margin)** | **{decomp['margin_ratio']:.3f}** | **{fmt_pct(margin_change_pct)}** |
"""

        report += f"""
![Revenue waterfall](charts/lens2_waterfall_revenue.png)

### Interpretation

"""

        # Generate narrative based on the data
        drivers = []
        if abs(decomp['customer_pct']) >= 1:
            direction = "increase" if decomp['customer_pct'] > 0 else "decrease"
            drivers.append(f"customer count {direction} ({fmt_pct(abs(decomp['customer_pct']))})")
        if abs(decomp['frequency_pct']) >= 1:
            direction = "increase" if decomp['frequency_pct'] > 0 else "decrease"
            drivers.append(f"purchase frequency {direction} ({fmt_pct(abs(decomp['frequency_pct']))})")
        if abs(decomp['aov_pct']) >= 1:
            direction = "increase" if decomp['aov_pct'] > 0 else "decrease"
            drivers.append(f"average order value {direction} ({fmt_pct(abs(decomp['aov_pct']))})")

        if drivers:
            driver_text = ", ".join(drivers[:-1]) + (" and " if len(drivers) > 1 else "") + (drivers[-1] if drivers else "")
            report += f"The revenue change was primarily driven by {driver_text}.\n\n"
        else:
            report += "Revenue remained relatively stable with minimal changes across all factors.\n\n"

        report += """Note: Percentage contributions are approximate due to interaction effects in
multiplicative decomposition. The product of the ratios equals the exact revenue change.

## Customer Flow

"""

        # Customer flow table
        report += "| Segment | Customers | Total Revenue | Avg Revenue |\n"
        report += "|---------|-----------|---------------|-------------|\n"

        for _, row in customer_flow.iterrows():
            if row['segment'] == 'Lapsed':
                report += f"| {row['segment']} | {fmt_num(row['num_customers'])} | — | — |\n"
            else:
                report += f"| {row['segment']} | {fmt_num(row['num_customers'])} | "
                report += f"{fmt_curr(row['total_revenue'])} | {fmt_curr(row['avg_revenue'])} |\n"

        report += f"""
![Customer flow](charts/lens2_customer_flow.png)

"""

        # Customer flow narrative
        retained = customer_flow[customer_flow['segment'] == 'Retained']['num_customers'].iloc[0]
        new = customer_flow[customer_flow['segment'] == 'New (first-time)']['num_customers'].iloc[0]
        reactivated = customer_flow[customer_flow['segment'] == 'Reactivated']['num_customers'].iloc[0]
        lapsed = customer_flow[customer_flow['segment'] == 'Lapsed']['num_customers'].iloc[0]

        net_change = new + reactivated - lapsed

        report += f"""### Customer Movement

Between periods, **{fmt_num(retained)}** customers were retained (active in both periods).
The customer base grew by **{fmt_num(net_change)}** through:
- **{fmt_num(new)}** new first-time buyers
- **{fmt_num(reactivated)}** reactivated customers (previous buyers returning)
- **-{fmt_num(lapsed)}** lapsed customers (active in prior period but not current)

Retention rate: {(retained / (retained + lapsed) * 100):.1f}% of prior period customers remained active.

## Retained Customer Behavior

Among the **{fmt_num(retained)}** customers active in both periods:

"""

        ret_row = retained_behavior.iloc[0]

        report += f"""| Metric | Avg Change |
|--------|------------|
| Revenue per customer | {fmt_curr(ret_row['avg_revenue_change'])} |
| Orders per customer | {ret_row['avg_orders_change']:.2f} |
| Average order value | {fmt_curr(ret_row['avg_aov_change'])} |

**Spending distribution:**
- {fmt_pct(ret_row['pct_spent_more'])} spent more in the current period
- {fmt_pct(ret_row['pct_spent_less'])} spent less in the current period
- {fmt_pct(ret_row['pct_spent_same'])} spent the same amount

### Interpretation

"""

        if ret_row['avg_revenue_change'] > 0:
            report += f"""On average, retained customers increased their spending by {fmt_curr(ret_row['avg_revenue_change'])}.
This represents genuine behavior change, not just composition effects from customer churn.
"""
        else:
            report += f"""On average, retained customers decreased their spending by {fmt_curr(abs(ret_row['avg_revenue_change']))}.
This decline in per-customer spending among retained customers is a concern, as it cannot be
attributed to mix shift effects.
"""

        report += """
---

_Report generated by Customer-Base Audit Pipeline_
"""

        # Write report
        report_path = self.output_dir / "02_period_change.md"
        with open(report_path, 'w') as f:
            f.write(report)

        print(f"Report saved to: {report_path}")
