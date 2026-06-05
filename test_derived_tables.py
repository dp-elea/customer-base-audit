#!/usr/bin/env python3
"""
Test script to verify derived tables creation.
"""

from cba.config import AuditConfig
from cba.db import Database
from cba.derived_tables import DerivedTablesBuilder

def main():
    # Load config
    config = AuditConfig('audit_config.yaml')

    # Connect to database
    with Database(config) as db:
        # Build derived tables
        builder = DerivedTablesBuilder(db, config)
        builder.build_all()
        builder.verify_tables()

        # Show sample data
        print("\n=== Sample Data ===")
        print("\nCustomer First Purchase (first 5):")
        print(db.run_query("SELECT * FROM customer_first_purchase LIMIT 5"))

        print("\nCustomer Lifetime Summary (top 5 by revenue):")
        print(db.run_query("""
            SELECT customer_id, lifetime_orders, lifetime_revenue, lifetime_margin, avg_order_value
            FROM customer_lifetime_summary
            ORDER BY lifetime_revenue DESC
            LIMIT 5
        """))

        print("\nCohort Sizes:")
        print(db.run_query("SELECT * FROM cohort_size ORDER BY cohort_period"))

if __name__ == '__main__':
    main()
