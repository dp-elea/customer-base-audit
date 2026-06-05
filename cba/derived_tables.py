"""
Create derived tables used across all lenses.

These tables are computed once at the start of the audit pipeline and
shared by all analytical lenses.
"""

from .config import AuditConfig
from .db import Database


class DerivedTablesBuilder:
    """Build derived tables from raw transactions."""

    def __init__(self, db: Database, config: AuditConfig):
        """
        Initialize builder.

        Args:
            db: Database connection
            config: Audit configuration
        """
        self.db = db
        self.config = config

    def build_all(self):
        """Build all derived tables in correct dependency order."""
        print("\n=== Building Derived Tables ===")

        print("1/5: Creating customer_first_purchase...")
        self.create_customer_first_purchase()

        print("2/5: Creating customer_period_summary...")
        self.create_customer_period_summary()

        print("3/5: Creating customer_lifetime_summary...")
        self.create_customer_lifetime_summary()

        print("4/5: Creating period_cohort_summary...")
        self.create_period_cohort_summary()

        print("5/5: Creating cohort_size...")
        self.create_cohort_size()

        print("✓ All derived tables created\n")

    def create_customer_first_purchase(self):
        """
        One row per customer with acquisition date and cohort assignment.
        """
        sql = """
        CREATE OR REPLACE TABLE customer_first_purchase AS
        SELECT
            {{ customer_id_col }} AS customer_id,
            MIN({{ transaction_date_col }}) AS first_purchase_date,
            DATE_TRUNC('{{ cohort_grain }}', MIN({{ transaction_date_col }})) AS cohort_period,
            EXTRACT(YEAR FROM MIN({{ transaction_date_col }})) AS cohort_year,
            EXTRACT(QUARTER FROM MIN({{ transaction_date_col }})) AS cohort_quarter_num
        FROM {{ transactions_table }}
        WHERE {{ transaction_date_col }} BETWEEN '{{ analysis_start }}' AND '{{ analysis_end }}'
        GROUP BY {{ customer_id_col }}
        """
        self.db.execute(sql)

    def create_customer_period_summary(self):
        """
        One row per customer per period with aggregated metrics.
        """
        # Handle optional columns
        transaction_id_col = self.config.get('schema.transaction_id_col')
        margin_col = self.config.get('schema.margin_col')
        quantity_col = self.config.get('schema.quantity_col')
        category_col = self.config.get('schema.category_col')

        # Build column expressions
        if transaction_id_col:
            num_orders_expr = f"COUNT(DISTINCT t.{transaction_id_col})"
            aov_denom = f"NULLIF(COUNT(DISTINCT t.{transaction_id_col}), 0)"
        else:
            num_orders_expr = "COUNT(*)"
            aov_denom = "NULLIF(COUNT(*), 0)"

        margin_expr = f"t.{margin_col}" if margin_col else "t.{{ revenue_col }}"
        quantity_expr = f"t.{quantity_col}" if quantity_col else "1"

        if category_col:
            categories_expr = f"COUNT(DISTINCT t.{category_col})"
        else:
            categories_expr = "0"

        sql = f"""
        CREATE OR REPLACE TABLE customer_period_summary AS
        SELECT
            t.{{{{ customer_id_col }}}} AS customer_id,
            DATE_TRUNC('{{{{ period_grain }}}}', t.{{{{ transaction_date_col }}}}) AS period,
            fp.cohort_period,
            fp.cohort_year,
            fp.cohort_quarter_num,

            -- Order-level metrics
            {num_orders_expr} AS num_orders,

            -- Transaction-level metrics
            COUNT(*) AS num_transactions,
            SUM(t.{{{{ revenue_col }}}}) AS total_revenue,
            SUM({margin_expr}) AS total_margin,
            SUM({quantity_expr}) AS total_units,

            -- Derived metrics
            SUM(t.{{{{ revenue_col }}}}) / {aov_denom} AS avg_order_value,

            -- Category breadth
            {categories_expr} AS num_categories_purchased

        FROM {{{{ transactions_table }}}} t
        JOIN customer_first_purchase fp
            ON t.{{{{ customer_id_col }}}} = fp.customer_id
        WHERE t.{{{{ transaction_date_col }}}} BETWEEN '{{{{ analysis_start }}}}' AND '{{{{ analysis_end }}}}'
        GROUP BY
            t.{{{{ customer_id_col }}}},
            DATE_TRUNC('{{{{ period_grain }}}}', t.{{{{ transaction_date_col }}}}),
            fp.cohort_period,
            fp.cohort_year,
            fp.cohort_quarter_num
        """
        self.db.execute(sql)

    def create_customer_lifetime_summary(self):
        """
        One row per customer with lifetime aggregates.
        """
        sql = """
        CREATE OR REPLACE TABLE customer_lifetime_summary AS
        SELECT
            customer_id,
            cohort_period,
            cohort_year,
            cohort_quarter_num,
            COUNT(DISTINCT period) AS num_active_periods,
            SUM(num_orders) AS lifetime_orders,
            SUM(num_transactions) AS lifetime_transactions,
            SUM(total_revenue) AS lifetime_revenue,
            SUM(total_margin) AS lifetime_margin,
            SUM(total_units) AS lifetime_units,
            MAX(period) AS last_active_period,
            -- Weighted average of AOV
            SUM(total_revenue) / NULLIF(SUM(num_orders), 0) AS avg_order_value,
            MAX(num_categories_purchased) AS max_categories_purchased
        FROM customer_period_summary
        GROUP BY customer_id, cohort_period, cohort_year, cohort_quarter_num
        """
        self.db.execute(sql)

    def create_period_cohort_summary(self):
        """
        One row per cohort per period with aggregated metrics.
        """
        # Calculate tenure based on period grain
        period_grain = self.config.get('time.period_grain', 'quarter')

        if period_grain == 'quarter':
            tenure_expr = "DATEDIFF('quarter', cohort_period, period)"
        elif period_grain == 'month':
            tenure_expr = "DATEDIFF('month', cohort_period, period)"
        elif period_grain == 'year':
            tenure_expr = "DATEDIFF('year', cohort_period, period)"
        else:
            tenure_expr = "DATEDIFF('day', cohort_period, period) / 30"

        sql = f"""
        CREATE OR REPLACE TABLE period_cohort_summary AS
        SELECT
            cohort_period,
            period,

            -- Tenure calculation
            {tenure_expr} AS tenure_periods,

            COUNT(DISTINCT customer_id) AS active_customers,
            SUM(total_revenue) AS cohort_revenue,
            SUM(total_margin) AS cohort_margin,
            SUM(num_orders) AS cohort_orders,
            AVG(total_revenue) AS avg_revenue_per_customer,
            AVG(num_orders) AS avg_orders_per_customer,
            AVG(avg_order_value) AS avg_order_value

        FROM customer_period_summary
        GROUP BY cohort_period, period
        ORDER BY cohort_period, period
        """
        self.db.execute(sql)

    def create_cohort_size(self):
        """
        One row per cohort with the number of customers acquired.
        """
        sql = """
        CREATE OR REPLACE TABLE cohort_size AS
        SELECT
            cohort_period,
            COUNT(DISTINCT customer_id) AS num_customers_acquired
        FROM customer_first_purchase
        GROUP BY cohort_period
        ORDER BY cohort_period
        """
        self.db.execute(sql)

    def verify_tables(self):
        """Verify all tables were created successfully."""
        tables = [
            'customer_first_purchase',
            'customer_period_summary',
            'customer_lifetime_summary',
            'period_cohort_summary',
            'cohort_size',
        ]

        print("\n=== Verifying Derived Tables ===")
        for table in tables:
            if self.db.table_exists(table):
                count = self.db.run_query(f"SELECT COUNT(*) as cnt FROM {table}")
                print(f"✓ {table}: {count['cnt'].iloc[0]:,} rows")
            else:
                print(f"✗ {table}: NOT FOUND")
                raise RuntimeError(f"Table {table} was not created")
