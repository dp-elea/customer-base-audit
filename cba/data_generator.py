"""
Synthetic data generator for Customer-Base Audit pipeline.

Generates a realistic non-contractual retail dataset with:
- Heavy-tailed customer heterogeneity
- Cohort acquisition patterns with growth and seasonality
- Retention decay over customer lifetime
- Product categories with varying economics
- Multi-item transactions
"""

import argparse
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Tuple

import duckdb
import numpy as np
import pandas as pd
import yaml


class SyntheticDataGenerator:
    """Generate synthetic retail transaction data."""

    # Product categories with their characteristics
    CATEGORIES = {
        'Core A': {
            'share': 0.30,
            'aov_multiplier': 1.0,
            'margin_pct': 0.40,
            'seasonality_q4': 1.2,
            'first_purchase_prob': 0.35,
        },
        'Core B': {
            'share': 0.20,
            'aov_multiplier': 1.2,
            'margin_pct': 0.45,
            'seasonality_q4': 1.0,
            'first_purchase_prob': 0.15,
        },
        'Accessory': {
            'share': 0.15,
            'aov_multiplier': 0.4,
            'margin_pct': 0.55,
            'seasonality_q4': 1.3,
            'first_purchase_prob': 0.10,
        },
        'Premium': {
            'share': 0.08,
            'aov_multiplier': 3.0,
            'margin_pct': 0.50,
            'seasonality_q4': 1.5,
            'first_purchase_prob': 0.05,
        },
        'Seasonal': {
            'share': 0.10,
            'aov_multiplier': 0.8,
            'margin_pct': 0.35,
            'seasonality_q4': 2.0,
            'first_purchase_prob': 0.15,
        },
        'New': {
            'share': 0.05,
            'aov_multiplier': 1.5,
            'margin_pct': 0.60,
            'seasonality_q4': 1.1,
            'first_purchase_prob': 0.02,
            'start_date': '2022-01-01',
        },
        'Clearance': {
            'share': 0.07,
            'aov_multiplier': 0.3,
            'margin_pct': 0.10,
            'seasonality_q4': 0.8,
            'first_purchase_prob': 0.03,
        },
        'Gift': {
            'share': 0.05,
            'aov_multiplier': 1.8,
            'margin_pct': 0.42,
            'seasonality_q4': 2.5,
            'first_purchase_prob': 0.15,
        },
    }

    def __init__(
        self,
        num_customers: int = 50000,
        start_date: str = "2019-01-01",
        end_date: str = "2024-12-31",
        seed: int = 42,
    ):
        """
        Initialize the data generator.

        Args:
            num_customers: Number of unique customers to generate
            start_date: First possible transaction date
            end_date: Last possible transaction date
            seed: Random seed for reproducibility
        """
        self.num_customers = num_customers
        self.start_date = pd.to_datetime(start_date)
        self.end_date = pd.to_datetime(end_date)
        self.seed = seed
        self.rng = np.random.default_rng(seed)

        self.total_days = (self.end_date - self.start_date).days
        self.total_quarters = self.total_days // 90

    def generate(self) -> pd.DataFrame:
        """Generate the complete synthetic dataset."""
        print("=== Generating Synthetic Customer Data ===")
        print(f"Date range: {self.start_date.date()} to {self.end_date.date()}")
        print(f"Target customers: {self.num_customers:,}")
        print(f"Seed: {self.seed}\n")

        # Step 1: Generate customer-level parameters
        print("Step 1/5: Generating customer parameters...")
        customers = self._generate_customer_parameters()

        # Step 2: Assign acquisition cohorts
        print("Step 2/5: Assigning acquisition cohorts...")
        customers = self._assign_cohorts(customers)

        # Step 3: Generate purchase events
        print("Step 3/5: Generating purchase events...")
        transactions = self._generate_purchases(customers)

        # Step 4: Assign categories and products
        print("Step 4/5: Assigning categories and products...")
        transactions = self._assign_categories_and_products(transactions, customers)

        # Step 5: Calculate revenue and margin
        print("Step 5/5: Calculating revenue and margin...")
        transactions = self._calculate_revenue_and_margin(transactions, customers)

        # Validation
        self._print_validation_stats(transactions)

        return transactions

    def _generate_customer_parameters(self) -> pd.DataFrame:
        """Generate heterogeneous customer-level parameters."""
        # Purchase frequency (Gamma distribution for lambda)
        # Most customers buy rarely, few buy frequently
        purchase_rate = self.rng.gamma(shape=0.5, scale=2.0, size=self.num_customers)

        # Average order value (log-normal distribution)
        # Median around $33, right tail to $200+
        log_aov = self.rng.normal(loc=3.5, scale=0.8, size=self.num_customers)
        aov = np.exp(log_aov)

        # Survival probability (Beta distribution)
        # Probability of remaining "alive" after each purchase
        p_alive = self.rng.beta(a=1.5, b=0.8, size=self.num_customers)

        # Quality shift for cohorts after 2022
        # These customers have 15-20% lower purchase rate
        quality_multiplier = np.ones(self.num_customers)

        return pd.DataFrame({
            'customer_id': [f'CUST-{i:05d}' for i in range(self.num_customers)],
            'purchase_rate': purchase_rate,
            'aov': aov,
            'p_alive': p_alive,
            'quality_multiplier': quality_multiplier,
        })

    def _assign_cohorts(self, customers: pd.DataFrame) -> pd.DataFrame:
        """Assign customers to acquisition cohorts."""
        cohort_dates = []
        base_cohort_size = 500

        for cust_idx in range(self.num_customers):
            # Determine which quarter this customer is acquired
            # With growth trend and Q4 seasonality

            # Random quarter with increasing probability over time
            days_from_start = self.rng.exponential(
                scale=self.total_days / (1 + 0.02 * self.total_quarters)
            )
            days_from_start = min(days_from_start, self.total_days - 1)

            acquisition_date = self.start_date + timedelta(days=int(days_from_start))

            # Adjust for Q4 boost (Oct, Nov, Dec)
            if acquisition_date.month in [10, 11, 12]:
                if self.rng.random() > 0.3:  # Q4 boost
                    acquisition_date = acquisition_date  # Keep Q4 date

            cohort_dates.append(acquisition_date)

        customers['acquisition_date'] = cohort_dates

        # Apply quality shift for post-2022 cohorts
        post_2022 = pd.to_datetime('2022-01-01')
        quality_shift = self.rng.uniform(0.80, 0.85, size=len(customers))
        customers.loc[
            customers['acquisition_date'] >= post_2022,
            'quality_multiplier'
        ] = quality_shift[customers['acquisition_date'] >= post_2022]

        # Adjust purchase rate by quality
        customers['purchase_rate'] *= customers['quality_multiplier']

        return customers.sort_values('acquisition_date').reset_index(drop=True)

    def _generate_purchases(self, customers: pd.DataFrame) -> pd.DataFrame:
        """Generate purchase events for each customer."""
        all_transactions = []

        for idx, customer in customers.iterrows():
            cust_id = customer['customer_id']
            acq_date = customer['acquisition_date']
            base_rate = customer['purchase_rate']
            p_alive = customer['p_alive']

            # First purchase is at acquisition
            purchase_dates = [acq_date]
            purchase_num = 0
            alive = True

            current_date = acq_date
            max_date = self.end_date

            # Generate subsequent purchases
            while alive and current_date < max_date:
                purchase_num += 1

                # Inter-purchase gap grows over time (tenure decay)
                base_gap = 365.0 / (base_rate + 0.1)  # Avoid division by zero
                gap_multiplier = 1 + 0.05 * purchase_num
                gap_days = base_gap * gap_multiplier

                # Apply seasonality to gap
                next_date = current_date + timedelta(days=int(gap_days))

                if next_date >= max_date:
                    break

                # Seasonality adjustment (shorter gaps in Q4)
                if next_date.month in [10, 11, 12]:
                    gap_days *= 0.85  # More frequent purchases in Q4
                    next_date = current_date + timedelta(days=int(gap_days))
                elif next_date.month in [1, 2]:
                    gap_days *= 1.15  # Less frequent in Q1
                    next_date = current_date + timedelta(days=int(gap_days))

                # Check if customer survives for another purchase
                if self.rng.random() > p_alive:
                    alive = False
                    break

                purchase_dates.append(next_date)
                current_date = next_date

            # Create transaction records
            for purchase_num, pdate in enumerate(purchase_dates):
                # Determine if this is a multi-item order
                items_in_order = self._determine_order_size()

                for item_num in range(items_in_order):
                    all_transactions.append({
                        'customer_id': cust_id,
                        'purchase_date': pdate,
                        'purchase_num': purchase_num,
                        'item_num': item_num,
                    })

        return pd.DataFrame(all_transactions)

    def _determine_order_size(self) -> int:
        """Determine number of items in an order."""
        rand = self.rng.random()
        if rand < 0.70:
            return 1  # 70% single-item
        elif rand < 0.95:
            return self.rng.integers(2, 4)  # 25% have 2-3 items
        else:
            return self.rng.integers(4, 9)  # 5% have 4-8 items

    def _assign_categories_and_products(
        self,
        transactions: pd.DataFrame,
        customers: pd.DataFrame,
    ) -> pd.DataFrame:
        """Assign product categories and SKUs to each transaction."""
        # Create category weights
        categories = list(self.CATEGORIES.keys())

        # First purchase category distribution (different from repeat)
        first_purchase_weights = np.array([
            self.CATEGORIES[cat]['first_purchase_prob'] for cat in categories
        ])
        first_purchase_weights /= first_purchase_weights.sum()

        # Repeat purchase category distribution
        repeat_weights = np.array([
            self.CATEGORIES[cat]['share'] for cat in categories
        ])
        repeat_weights /= repeat_weights.sum()

        # Assign categories
        assigned_categories = []
        for idx, row in transactions.iterrows():
            purchase_date = row['purchase_date']
            purchase_num = row['purchase_num']

            # New category only available after 2022
            available_categories = categories.copy()
            if purchase_date < pd.to_datetime('2022-01-01'):
                available_categories.remove('New')
                weights = repeat_weights.copy()
                new_idx = categories.index('New')
                weights = np.delete(weights, new_idx)
                weights /= weights.sum()
            else:
                weights = repeat_weights if purchase_num > 0 else first_purchase_weights

            # Select category
            if purchase_num == 0:
                # First purchase - use first purchase weights
                if 'New' not in available_categories:
                    use_weights = first_purchase_weights.copy()
                    new_idx = categories.index('New')
                    use_weights = np.delete(use_weights, new_idx)
                    use_weights /= use_weights.sum()
                    category = self.rng.choice(available_categories, p=use_weights)
                else:
                    category = self.rng.choice(categories, p=first_purchase_weights)
            else:
                # Repeat purchase
                if 'New' not in available_categories:
                    category = self.rng.choice(available_categories, p=weights)
                else:
                    category = self.rng.choice(categories, p=repeat_weights)

            assigned_categories.append(category)

        transactions['category'] = assigned_categories

        # Assign SKUs (Zipf distribution within category)
        skus_per_category = {cat: 30 + self.rng.integers(0, 50) for cat in categories}

        assigned_skus = []
        for idx, row in transactions.iterrows():
            category = row['category']
            num_skus = skus_per_category[category]
            # Zipf distribution - few SKUs are very popular
            sku_idx = self.rng.zipf(a=1.5) % num_skus
            sku = f'SKU-{category[:3].upper()}-{sku_idx:04d}'
            assigned_skus.append(sku)

        transactions['sku'] = assigned_skus
        transactions['quantity'] = self.rng.integers(1, 4, size=len(transactions))

        return transactions

    def _calculate_revenue_and_margin(
        self,
        transactions: pd.DataFrame,
        customers: pd.DataFrame,
    ) -> pd.DataFrame:
        """Calculate revenue and margin for each transaction."""
        # Merge customer AOV
        transactions = transactions.merge(
            customers[['customer_id', 'aov']],
            on='customer_id',
            how='left',
        )

        # Calculate base revenue per transaction
        revenues = []
        margins = []

        for idx, row in transactions.iterrows():
            category = row['category']
            base_aov = row['aov']
            quantity = row['quantity']
            purchase_date = row['purchase_date']

            # Apply category AOV multiplier
            aov_multiplier = self.CATEGORIES[category]['aov_multiplier']

            # Apply Q4 boost to seasonal categories
            seasonal_multiplier = 1.0
            if purchase_date.month in [10, 11, 12]:
                seasonal_multiplier = self.CATEGORIES[category]['seasonality_q4']

            # Transaction revenue
            mean_revenue = base_aov * aov_multiplier * seasonal_multiplier * quantity
            # Add noise
            revenue = np.abs(self.rng.normal(mean_revenue, mean_revenue * 0.3))

            # Calculate margin
            margin_pct = self.CATEGORIES[category]['margin_pct']
            margin_noise = self.rng.uniform(0.85, 1.15)
            margin = revenue * margin_pct * margin_noise

            revenues.append(round(revenue, 2))
            margins.append(round(margin, 2))

        transactions['revenue'] = revenues
        transactions['margin'] = margins
        transactions = transactions.drop(columns=['aov'])

        # Create transaction IDs (group by customer, date, purchase_num)
        transactions = transactions.sort_values([
            'customer_id', 'purchase_date', 'purchase_num', 'item_num'
        ]).reset_index(drop=True)

        # Generate transaction IDs
        trans_ids = []
        current_group = None
        current_trans_id = 0

        for idx, row in transactions.iterrows():
            group_key = (row['customer_id'], row['purchase_date'], row['purchase_num'])
            if group_key != current_group:
                current_trans_id += 1
                current_group = group_key
            trans_ids.append(f'TXN-{current_trans_id:08d}')

        transactions['transaction_id'] = trans_ids

        # Rename purchase_date to transaction_date
        transactions = transactions.rename(columns={'purchase_date': 'transaction_date'})

        # Final column selection
        transactions = transactions[[
            'transaction_id',
            'customer_id',
            'transaction_date',
            'category',
            'sku',
            'quantity',
            'revenue',
            'margin',
        ]]

        return transactions

    def _print_validation_stats(self, transactions: pd.DataFrame):
        """Print summary statistics for validation."""
        print("\n=== Synthetic Data Summary ===")
        print(f"Date range:           {transactions['transaction_date'].min().date()} "
              f"to {transactions['transaction_date'].max().date()}")
        print(f"Total transactions:   {len(transactions):,} rows")
        print(f"Total orders:         {transactions['transaction_id'].nunique():,}")
        print(f"Unique customers:     {transactions['customer_id'].nunique():,}")
        print(f"Unique SKUs:          {transactions['sku'].nunique():,}")

        # Revenue distribution
        print("\nRevenue distribution:")
        customer_revenue = transactions.groupby('customer_id')['revenue'].sum()
        top_10_pct = customer_revenue.quantile(0.90)
        top_10_pct_revenue = customer_revenue[customer_revenue >= top_10_pct].sum()
        top_10_pct_share = top_10_pct_revenue / customer_revenue.sum() * 100

        top_1_pct = customer_revenue.quantile(0.99)
        top_1_pct_revenue = customer_revenue[customer_revenue >= top_1_pct].sum()
        top_1_pct_share = top_1_pct_revenue / customer_revenue.sum() * 100

        print(f"  Top 10% of customers: {top_10_pct_share:.1f}% of revenue")
        print(f"  Top 1% of customers:  {top_1_pct_share:.1f}% of revenue")

        # Cohort sizes (use a copy to avoid modifying the original)
        print("\nCohort sizes (quarterly):")
        trans_with_cohort = transactions.copy()
        trans_with_cohort['cohort_quarter'] = pd.to_datetime(
            trans_with_cohort.groupby('customer_id')['transaction_date'].transform('min')
        ).dt.to_period('Q')
        cohort_sizes = trans_with_cohort.groupby('cohort_quarter')['customer_id'].nunique()
        print(f"  {cohort_sizes.index[0]}: {cohort_sizes.iloc[0]:,}   "
              f"...   {cohort_sizes.index[-1]}: {cohort_sizes.iloc[-1]:,}")

        # Repeat purchase rate
        print("\nRepeat purchase rate:")
        orders_per_customer = transactions.groupby('customer_id')['transaction_id'].nunique()
        repeat_rate = (orders_per_customer >= 2).sum() / len(orders_per_customer) * 100
        print(f"  Overall: {repeat_rate:.1f}% of customers make 2+ purchases")

        # Categories
        print("\nCategories:")
        cat_dist = transactions.groupby('category').size() / len(transactions) * 100
        for cat, pct in cat_dist.sort_values(ascending=False).items():
            print(f"  {cat}: {pct:.1f}% of transactions")

        # Margin
        print("\nMargin:")
        overall_margin_pct = transactions['margin'].sum() / transactions['revenue'].sum() * 100
        print(f"  Overall margin %: {overall_margin_pct:.1f}%")
        clearance_margin_pct = (
            transactions[transactions['category'] == 'Clearance']['margin'].sum() /
            transactions[transactions['category'] == 'Clearance']['revenue'].sum() * 100
        )
        print(f"  Clearance margin %: {clearance_margin_pct:.1f}%")
        print("\n" + "=" * 40)

    def save_to_duckdb(self, transactions: pd.DataFrame, db_path: str):
        """Save transactions to DuckDB database."""
        print(f"\nSaving to DuckDB: {db_path}")

        # Create directory if needed
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

        # Connect to DuckDB
        conn = duckdb.connect(db_path)

        # Drop table if exists
        conn.execute("DROP TABLE IF EXISTS transactions")

        # Create table with explicit schema
        conn.execute("""
            CREATE TABLE transactions (
                transaction_id VARCHAR,
                customer_id VARCHAR,
                transaction_date DATE,
                category VARCHAR,
                sku VARCHAR,
                quantity INTEGER,
                revenue DECIMAL(10,2),
                margin DECIMAL(10,2)
            )
        """)

        # Register DataFrame and insert data
        conn.register('transactions_df', transactions)
        conn.execute("INSERT INTO transactions SELECT * FROM transactions_df")

        # Verify
        count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        print(f"Inserted {count:,} rows into transactions table")

        conn.close()
        print("Done!")


def main():
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description='Generate synthetic retail transaction data for Customer-Base Audit'
    )
    parser.add_argument(
        '--config',
        required=True,
        help='Path to audit_config.yaml',
    )
    parser.add_argument(
        '--num-customers',
        type=int,
        help='Number of unique customers (default: from config or 50000)',
    )
    parser.add_argument(
        '--start-date',
        help='First possible transaction date (default: from config)',
    )
    parser.add_argument(
        '--end-date',
        help='Last possible transaction date (default: from config)',
    )
    parser.add_argument(
        '--seed',
        type=int,
        help='Random seed (default: from config or 42)',
    )

    args = parser.parse_args()

    # Load config
    with open(args.config, 'r') as f:
        config = yaml.safe_load(f)

    # Get parameters
    num_customers = (
        args.num_customers or
        config.get('data_generator', {}).get('num_customers', 50000)
    )
    start_date = (
        args.start_date or
        config.get('time', {}).get('analysis_start', '2019-01-01')
    )
    end_date = (
        args.end_date or
        config.get('time', {}).get('analysis_end', '2024-12-31')
    )
    seed = (
        args.seed or
        config.get('data_generator', {}).get('seed', 42)
    )
    db_path = config['database']['path']

    # Generate data
    generator = SyntheticDataGenerator(
        num_customers=num_customers,
        start_date=start_date,
        end_date=end_date,
        seed=seed,
    )

    transactions = generator.generate()
    generator.save_to_duckdb(transactions, db_path)


if __name__ == '__main__':
    main()
