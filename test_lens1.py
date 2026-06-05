#!/usr/bin/env python3
"""
Test script for Lens 1 - Heterogeneity Analysis.
"""

from cba.config import AuditConfig
from cba.db import Database
from cba.derived_tables import DerivedTablesBuilder
from cba.lenses.lens_1_heterogeneity import HeterogeneityLens

def main():
    # Load config
    config = AuditConfig('audit_config.yaml')

    # Connect to database
    with Database(config) as db:
        # Ensure derived tables exist
        builder = DerivedTablesBuilder(db, config)
        if not db.table_exists('customer_lifetime_summary'):
            print("Building derived tables first...")
            builder.build_all()

        # Run Lens 1
        lens = HeterogeneityLens(db, config)
        results = lens.run()

        print("\n=== Results Summary ===")
        print(f"Total customers: {results['stats']['n_customers']:,}")
        print(f"Total revenue: ${results['stats']['total_revenue']:,.2f}")
        print(f"Top decile revenue %: {results['stats']['top_decile_revenue_pct']:.1f}%")
        print(f"\nReport generated: output/01_heterogeneity.md")
        print(f"Charts saved to: output/charts/")

if __name__ == '__main__':
    main()
