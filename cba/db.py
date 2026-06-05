"""
Database abstraction layer for Customer-Base Audit pipeline.

Supports DuckDB (development), Snowflake, and BigQuery (production).
"""

from typing import Optional

import duckdb
import pandas as pd
from jinja2 import Template

from .config import AuditConfig


class Database:
    """Thin database abstraction layer."""

    def __init__(self, config: AuditConfig):
        """
        Initialize database connection based on config.

        Args:
            config: AuditConfig instance
        """
        self.config = config
        self.engine = config.get('database.engine', 'duckdb')
        self.conn = None

        if self.engine == 'duckdb':
            self._init_duckdb()
        elif self.engine == 'snowflake':
            self._init_snowflake()
        elif self.engine == 'bigquery':
            self._init_bigquery()
        else:
            raise ValueError(f"Unsupported database engine: {self.engine}")

    def _init_duckdb(self):
        """Initialize DuckDB connection."""
        db_path = self.config.get('database.path', ':memory:')
        self.conn = duckdb.connect(db_path)
        print(f"Connected to DuckDB: {db_path}")

    def _init_snowflake(self):
        """Initialize Snowflake connection."""
        try:
            import snowflake.connector
        except ImportError:
            raise ImportError(
                "snowflake-connector-python is required for Snowflake. "
                "Install with: pip install snowflake-connector-python"
            )

        self.conn = snowflake.connector.connect(
            account=self.config.get('database.account'),
            user=self.config.get('database.user'),
            password=self.config.get('database.password'),
            warehouse=self.config.get('database.warehouse'),
            database=self.config.get('database.database'),
            schema=self.config.get('database.schema', 'PUBLIC'),
        )
        print(f"Connected to Snowflake: {self.config.get('database.account')}")

    def _init_bigquery(self):
        """Initialize BigQuery connection."""
        try:
            from google.cloud import bigquery
        except ImportError:
            raise ImportError(
                "google-cloud-bigquery is required for BigQuery. "
                "Install with: pip install google-cloud-bigquery"
            )

        credentials_path = self.config.get('database.credentials_path')
        if credentials_path:
            import os
            os.environ['GOOGLE_APPLICATION_CREDENTIALS'] = credentials_path

        self.conn = bigquery.Client(
            project=self.config.get('database.project')
        )
        print(f"Connected to BigQuery: {self.config.get('database.project')}")

    def run_query(self, sql: str, params: Optional[dict] = None) -> pd.DataFrame:
        """
        Execute SQL query and return results as pandas DataFrame.

        Args:
            sql: SQL query string (can contain Jinja2 templates)
            params: Optional parameters for template substitution

        Returns:
            pandas DataFrame with query results
        """
        # Substitute template parameters
        if params:
            template = Template(sql)
            sql = template.render(**params)

        # Substitute config values
        sql = self._substitute_config_values(sql)

        # Execute based on engine
        if self.engine == 'duckdb':
            return self.conn.execute(sql).df()
        elif self.engine == 'snowflake':
            cursor = self.conn.cursor()
            cursor.execute(sql)
            columns = [col[0] for col in cursor.description]
            data = cursor.fetchall()
            return pd.DataFrame(data, columns=columns)
        elif self.engine == 'bigquery':
            return self.conn.query(sql).to_dataframe()

    def execute(self, sql: str, params: Optional[dict] = None):
        """
        Execute SQL command without returning results (for DDL, DML).

        Args:
            sql: SQL command string
            params: Optional parameters for template substitution
        """
        # Substitute template parameters
        if params:
            template = Template(sql)
            sql = template.render(**params)

        # Substitute config values
        sql = self._substitute_config_values(sql)

        # Execute based on engine
        if self.engine == 'duckdb':
            self.conn.execute(sql)
        elif self.engine == 'snowflake':
            cursor = self.conn.cursor()
            cursor.execute(sql)
            cursor.close()
        elif self.engine == 'bigquery':
            self.conn.query(sql)

    def _substitute_config_values(self, sql: str) -> str:
        """
        Substitute {{ config_key }} placeholders with values from config.

        Examples:
            {{ transactions_table }} -> transactions
            {{ customer_id_col }} -> customer_id
        """
        # Common substitutions
        substitutions = {
            'transactions_table': self.config.get('schema.transactions_table', 'transactions'),
            'customer_id_col': self.config.get('schema.customer_id_col', 'customer_id'),
            'transaction_date_col': self.config.get('schema.transaction_date_col', 'transaction_date'),
            'transaction_id_col': self.config.get('schema.transaction_id_col', 'transaction_id'),
            'revenue_col': self.config.get('schema.revenue_col', 'revenue'),
            'margin_col': self.config.get('schema.margin_col') or self.config.get('schema.revenue_col', 'revenue'),
            'quantity_col': self.config.get('schema.quantity_col', '1'),
            'category_col': self.config.get('schema.category_col', 'category'),
            'sku_col': self.config.get('schema.sku_col', 'sku'),
            'analysis_start': self.config.get('time.analysis_start', '2019-01-01'),
            'analysis_end': self.config.get('time.analysis_end', '2024-12-31'),
            'period_grain': self.config.get('time.period_grain', 'quarter'),
            'cohort_grain': self.config.get('time.cohort_grain', 'quarter'),
            'current_period': self.config.get('time.current_period', '2024-Q4'),
            'prior_period': self.config.get('time.prior_period', '2024-Q3'),
            'recency_window_days': self.config.get('active_customer.recency_window_days', 365),
        }

        # Perform substitutions
        template = Template(sql)
        return template.render(**substitutions)

    def table_exists(self, table_name: str) -> bool:
        """Check if a table exists."""
        if self.engine == 'duckdb':
            result = self.conn.execute(
                f"SELECT COUNT(*) FROM information_schema.tables WHERE table_name = '{table_name}'"
            ).fetchone()
            return result[0] > 0
        elif self.engine == 'snowflake':
            cursor = self.conn.cursor()
            cursor.execute(f"SHOW TABLES LIKE '{table_name}'")
            return len(cursor.fetchall()) > 0
        elif self.engine == 'bigquery':
            dataset_id = self.config.get('database.dataset')
            tables = list(self.conn.list_tables(dataset_id))
            return any(table.table_id == table_name for table in tables)

    def close(self):
        """Close database connection."""
        if self.conn:
            if self.engine == 'duckdb':
                self.conn.close()
            elif self.engine == 'snowflake':
                self.conn.close()
            elif self.engine == 'bigquery':
                self.conn.close()
            print(f"Closed {self.engine} connection")

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
