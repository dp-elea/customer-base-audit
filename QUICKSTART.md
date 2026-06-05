# Customer-Base Audit Pipeline - Quick Start

## What's Working Now

The pipeline is functional with the following components:

**✓ Implemented:**
- Synthetic data generator (creates realistic test data)
- Database abstraction (DuckDB, Snowflake, BigQuery support)
- Derived tables creation (shared analytics foundation)
- **Lens 1: Customer Heterogeneity** (complete with charts and reports)
- Main orchestrator script

**⏳ To Be Implemented:**
- Lens 2: Period Change Analysis
- Lens 3: Cohort Evolution
- Lens 4: Cohort Comparison
- Lens 5: Customer Health (C3)
- Lens 6: Product Dimension

## Quick Start

### 1. Install Dependencies

```bash
pip install numpy pandas duckdb pyyaml matplotlib seaborn jinja2
```

### 2. Generate Test Data

```bash
python run_generator.py
```

This creates `data/retail.duckdb` with 150K realistic transactions across 50K customers.

### 3. Run the Analysis

```bash
# Run Lens 1 (currently implemented)
python -m cba --config audit_config.yaml --lens 1
```

### 4. View Results

Open `output/01_heterogeneity.md` to see the analysis report with embedded charts.

## What You Get

### Generated Data Characteristics:
- **150,406 transactions** across 50,000 customers
- **Date range:** 2019-01-01 to 2024-12-31
- **Realistic patterns:**
  - Heavy-tailed distribution (top 10% = 51% of revenue)
  - 31% repeat purchase rate
  - 8 product categories with varying margins
  - Seasonal patterns and cohort quality shifts
  - Multi-item transactions

### Lens 1 Output:
- **6 visualizations:**
  - Distribution plots (orders, revenue, AOV, active periods)
  - Revenue concentration by decile
  - Decile profile heatmap
- **Comprehensive markdown report** with:
  - Revenue decomposition
  - Decile analysis table
  - Single vs. multi-buyer comparison
  - Key insights and narratives

## Project Structure

```
customer_base_audit_specs/
├── cba/                          # Main package
│   ├── __init__.py
│   ├── __main__.py              # Main orchestrator
│   ├── config.py                # Configuration management
│   ├── db.py                    # Database abstraction
│   ├── data_generator.py        # Synthetic data generator
│   ├── derived_tables.py        # Shared derived tables
│   └── lenses/
│       ├── __init__.py
│       └── lens_1_heterogeneity.py  # Lens 1 implementation
├── data/
│   └── retail.duckdb            # Generated test database
├── output/                      # Generated reports
│   ├── 01_heterogeneity.md
│   └── charts/                  # PNG visualizations
├── audit_config.yaml            # Configuration file
├── requirements.txt             # Python dependencies
├── run_generator.py             # Quick data generation script
└── README.md                    # Full documentation
```

## Configuration

Edit `audit_config.yaml` to customize:

```yaml
database:
  engine: duckdb                 # or snowflake, bigquery
  path: data/retail.duckdb

time:
  analysis_start: "2019-01-01"
  analysis_end: "2024-12-31"
  period_grain: quarter          # quarter | month | year
  cohort_grain: quarter

output:
  dir: output
  chart_format: png
  chart_dpi: 150
```

## Sample Output

From the generated Lens 1 report:

```
Top 10% of customers account for 51.3% of total revenue
Top 30% of customers account for 79.1% of total revenue

Revenue decomposition:
- 50,000 active customers
- 1.84 avg orders per customer
- $194.99 avg revenue per order
- $17.98M total revenue

Single buyers: 69% of customers, 46% of revenue
Multi buyers: 31% of customers, 54% of revenue
→ Multi-buyers generate 3.5× more revenue on average
```

## Next Steps

To continue development:

1. **Implement Lens 2** (Period Change): See `03-lens-period-change.md` for spec
2. **Implement Lens 3** (Cohort Evolution): See `04-lens-cohort-evolution.md`
3. **Implement Lens 4** (Cohort Comparison): See `05-lens-cohort-comparison.md`
4. **Implement Lens 5** (Customer Health C3): See `06-lens-health-c3.md`
5. **Implement Lens 6** (Product Dimension): See `07-product-dimension.md`

Each lens follows the same pattern as Lens 1:
- Create `cba/lenses/lens_N_xxx.py`
- Implement SQL queries and Python analysis
- Generate charts with matplotlib/seaborn
- Produce markdown report
- Register in `cba/__main__.py`

## Testing

```bash
# Test individual components
python test_derived_tables.py   # Verify derived tables
python test_lens1.py             # Test Lens 1 standalone

# Test full pipeline
python -m cba --config audit_config.yaml --lens 1
```

## Troubleshooting

**Problem:** `ModuleNotFoundError: No module named 'cba'`
**Solution:** Run from the project root directory

**Problem:** `FileNotFoundError: Config file not found`
**Solution:** Ensure `audit_config.yaml` exists in current directory

**Problem:** `Table transactions does not exist`
**Solution:** Run `python run_generator.py` first to create test data
