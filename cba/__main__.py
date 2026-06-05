"""
Main entry point for Customer-Base Audit pipeline.

Usage:
    python -m cba --config audit_config.yaml
    python -m cba --config audit_config.yaml --lens 1
"""

import argparse
import sys
from pathlib import Path

from .config import AuditConfig
from .db import Database
from .derived_tables import DerivedTablesBuilder
from .lenses.lens_1_heterogeneity import HeterogeneityLens
from .lenses.lens_2_period_change import PeriodChangeLens
from .lenses.lens_3_cohort_evolution import CohortEvolutionLens
from .lenses.lens_4_cohort_comparison import CohortComparisonLens
from .lenses.lens_5_customer_health import CustomerHealthLens
from .lenses.lens_6_product_dimension import ProductDimensionLens


def run_audit(config_path: str, lens: int = None):
    """
    Run the complete customer-base audit pipeline.

    Args:
        config_path: Path to audit_config.yaml
        lens: Optional lens number (1-6) to run only that lens
    """
    # Load configuration
    print(f"Loading configuration from {config_path}...")
    config = AuditConfig(config_path)

    # Create output directory
    output_dir = Path(config.get('output.dir', 'output'))
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'charts').mkdir(parents=True, exist_ok=True)

    # Connect to database
    with Database(config) as db:
        # Build derived tables
        print("\n" + "=" * 60)
        print("CUSTOMER-BASE AUDIT PIPELINE")
        print("=" * 60)

        builder = DerivedTablesBuilder(db, config)

        # Check if derived tables exist
        if not db.table_exists('customer_lifetime_summary'):
            print("\n[Step 1/2] Building derived tables...")
            builder.build_all()
            builder.verify_tables()
        else:
            print("\n[Step 1/2] Using existing derived tables")
            builder.verify_tables()

        # Run lenses
        print("\n[Step 2/2] Running analytical lenses...")

        lenses_to_run = [lens] if lens else [1, 2, 3, 4, 5, 6]  # Default to all lenses
        results = {}

        for lens_num in lenses_to_run:
            if lens_num == 1:
                print(f"\n→ Running Lens {lens_num}: Customer Heterogeneity")
                lens_obj = HeterogeneityLens(db, config, output_dir=str(output_dir))
                results[1] = lens_obj.run()
            elif lens_num == 2:
                print(f"\n→ Running Lens {lens_num}: Period Change")
                lens_obj = PeriodChangeLens(db, config, output_dir=str(output_dir))
                results[2] = lens_obj.run()
            elif lens_num == 3:
                print(f"\n→ Running Lens {lens_num}: Cohort Evolution")
                lens_obj = CohortEvolutionLens(db, config, output_dir=str(output_dir))
                results[3] = lens_obj.run()
            elif lens_num == 4:
                print(f"\n→ Running Lens {lens_num}: Cohort Comparison")
                lens_obj = CohortComparisonLens(db, config, output_dir=str(output_dir))
                results[4] = lens_obj.run()
            elif lens_num == 5:
                print(f"\n→ Running Lens {lens_num}: Customer Health (C3)")
                lens_obj = CustomerHealthLens(db, config, output_dir=str(output_dir))
                results[5] = lens_obj.run()
            elif lens_num == 6:
                print(f"\n→ Running Lens {lens_num}: Product Dimension")
                lens_obj = ProductDimensionLens(db, config, output_dir=str(output_dir))
                results[6] = lens_obj.run()
            else:
                print(f"\n✗ Invalid lens number: {lens_num}")
                sys.exit(1)

        # Generate summary
        print("\n" + "=" * 60)
        print("AUDIT COMPLETE")
        print("=" * 60)
        print(f"\nOutput directory: {output_dir.absolute()}")
        print(f"Generated files:")

        # List generated reports
        for report_file in sorted(output_dir.glob("*.md")):
            print(f"  - {report_file.name}")

        # Count charts
        chart_count = len(list((output_dir / 'charts').glob("*.png")))
        print(f"  - {chart_count} charts in charts/")

        print("\nTo view the reports, open the markdown files in your editor.")
        print("Charts are embedded as relative links and will display in most")
        print("markdown viewers (VS Code, GitHub, etc.).\n")

        return results


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description='Run Customer-Base Audit pipeline',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run complete audit (all lenses)
  python -m cba --config audit_config.yaml

  # Run only Lens 1
  python -m cba --config audit_config.yaml --lens 1

  # Generate test data first
  python -m cba.data_generator --config audit_config.yaml
        """
    )

    parser.add_argument(
        '--config',
        required=True,
        help='Path to audit_config.yaml'
    )

    parser.add_argument(
        '--lens',
        type=int,
        choices=[1, 2, 3, 4, 5, 6],
        help='Run only the specified lens (1-6)'
    )

    args = parser.parse_args()

    try:
        run_audit(args.config, args.lens)
    except Exception as e:
        print(f"\n✗ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
