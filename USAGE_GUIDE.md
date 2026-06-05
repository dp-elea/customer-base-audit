# Usage Guide: Running Your First Customer-Base Audit

This guide is for anyone running the audit pipeline against real transaction
data for the first time. The specs describe *what* the pipeline computes; this
document covers the practical *how* — the data cleaning, segmentation decisions,
and iterative process that separates a useful audit from a misleading one.

The single most important thing to understand: **your first run will be wrong.**
Not because the code is broken, but because raw transaction data contains noise
that distorts every metric. Plan for 2–3 iterations of cleaning and
re-running before the results are trustworthy.

---

## Step 1: Know Your Data Before You Run Anything

Before touching the pipeline, answer these questions about your transaction
data. If you can't answer them confidently, find someone in your organization
who can.

**What's in each row?** Is it one row per order, one row per line item (SKU),
or one row per shipment? This affects how you count "orders" and how revenue
rolls up. The pipeline expects line-item-level data (one row per item purchased).
If your data is order-level, `transaction_id` and the order count will be
identical, which is fine — just know that "items per order" analysis won't work.

**What currency and tax treatment?** Is revenue gross or net of tax? Gross or
net of returns? Net of discounts, or does a separate column track discount
amount? Ideally you want net revenue (after discounts, returns, and tax). If
your data includes returns as negative-revenue rows, that's actually good —
they'll net out naturally.

**What does `customer_id` actually represent?** Is it a person, a household,
a loyalty account, or an email address? Can one person have multiple IDs
(e.g., they checked out as guest twice, then created an account)? Duplicate
customer IDs inflate your customer count and deflate your per-customer metrics.
If your data has a known identity resolution problem, address it before running
the audit.

**What time zone are transaction dates in?** Usually doesn't matter for
quarterly or monthly analysis, but can shift daily counts near period
boundaries.

---

## Step 2: Clean the Data (The Iteration Loop)

This is where most of the work happens. Run the audit once with raw data,
then review the results — particularly the Lens 1 distributions — for
anomalies. Each anomaly suggests a cleaning step. Re-run after each round of
cleaning and compare.

### 2.1 Remove Internal and Non-Customer Transactions

These are the most common pollutants. They show up as extreme outliers in
Lens 1 and distort per-customer averages.

**Employee purchases.** Employees buying at a discount (often 40–60% off)
will cluster at a suspiciously low AOV but high frequency. They pollute your
frequency distributions and make retention look better than it is (employees
rarely "churn"). Remove them by:
- Filtering on a known employee flag or discount code.
- Identifying customer IDs associated with employee email domains.
- Looking for customers with abnormally high order counts AND below-average
  AOV — that pattern is almost always employees.

**Trade, wholesale, and B2B orders.** Corporate bulk purchases — outfitting
an office, buying uniforms, stocking a retail partner — look nothing like
consumer behavior. A single trade order can be 50–100× your typical AOV and
completely skew revenue distributions. Remove them by:
- Filtering on order type, channel code, or price list.
- Flagging any single order above a threshold (e.g., 10× median AOV) for
  manual review.
- Excluding customer IDs associated with corporate accounts.

**Corporate discounts and special pricing.** Similar to trade orders but
sometimes mixed into consumer channels. A company might buy 200 backpacks
for a team retreat through your consumer website. These inflate "customer"
counts (the company is one buyer, not 200) and distort AOV.

**Internal test orders.** QA teams, developers testing checkout flows, store
managers doing test transactions. Usually identifiable by specific email
patterns, tiny order values ($0.01), or "test" in the customer name.

**Fraudulent orders.** Chargebacks and confirmed fraud. If your data doesn't
automatically exclude these, filter on fraud flags.

### 2.2 Handle Returns and Refunds

How returns appear in your data matters:

- **Negative-revenue rows:** These net out automatically when summed. A
  customer who bought $100 and returned $30 shows $70 lifetime revenue.
  This is the ideal format.
- **Separate returns table:** You'll need to join returns against orders and
  compute net revenue before loading data into the pipeline.
- **Full refunds creating $0 orders:** These inflate order counts without
  adding revenue. Consider excluding fully-refunded orders.
- **Net-negative customers:** A customer whose total returns exceed total
  purchases has negative lifetime revenue. Don't remove them — they're real
  and the audit should reflect them. But be aware they'll appear as the bottom
  of your revenue distribution.

### 2.3 Remove (or Separate) Revenue Whales

Almost every dataset has a handful of customers whose spending is so extreme
it distorts the entire analysis. These aren't necessarily bad data — they
might be legitimate superfans — but including them makes the "average"
meaningless and can dominate your decile analysis.

**How to identify them:** After your first run, look at Lens 1's revenue
distribution. If the top 5–10 customers account for more than 5% of total
revenue, they're whales worth examining individually.

**What to do:**
- Don't delete them silently. Run the audit twice: once with whales included,
  once without. Compare the Lens 1 decile tables — if removing 10 customers
  changes the top-decile revenue share by more than 5 percentage points,
  they're distorting the picture.
- In your report, note how many whales were excluded and their total revenue.
- A reasonable threshold: exclude customers above the 99.5th percentile of
  lifetime revenue, or set a hard cap based on business knowledge (e.g.,
  "no individual consumer spends $50,000/year on backpacks").

### 2.4 Decide on Gift Card and Store Credit Treatment

Gift cards create accounting confusion:
- **Gift card purchases** are revenue for the line item but not true "spend"
  by the buyer — the recipient spends it later.
- **Gift card redemptions** look like $0 or discounted orders, deflating AOV.
- If you can, exclude gift card line items from revenue and instead count the
  redemption as the true revenue event. If you can't cleanly separate them,
  note it as a known limitation.

### 2.5 Subscription vs. One-Time Revenue

If your business has both subscription products (e.g., a monthly refill
program) and one-time purchases, decide whether to include subscription
revenue. Subscriptions create artificially regular purchase patterns that
make retention and frequency metrics look better than they are for the
one-time business.

Options:
- Include everything and note that subscription customers will appear as
  high-frequency, high-retention outliers.
- Run the audit separately for subscription and non-subscription customers
  (see Step 3).
- Exclude subscription revenue entirely if it's a small fraction of the
  business.

---

## Step 3: Segment Before You Aggregate

The audit is most powerful when run on a *homogeneous* group of customers.
Mixing fundamentally different customer types produces averages that describe
nobody. Common segmentation cuts:

### 3.1 Channel Segmentation

**Retail-only vs. e-commerce-only vs. omnichannel.** These customers behave
very differently:
- Retail-only customers may appear to have lower frequency (they don't buy
  online, so you only see in-store transactions — and maybe not all of them).
- E-commerce-only customers typically have higher AOV (shipping encourages
  larger baskets) but lower frequency.
- Omnichannel customers (who buy both in-store and online) almost always have
  higher lifetime value — but this may partly be a selection effect (they're
  more engaged, not necessarily *because* they use both channels).

If your business has both physical retail and e-commerce, consider running
three separate audits: all customers, e-commerce-only, and retail-only. The
"all customers" view is the master, but the channel-specific views reveal
whether trends are driven by one channel.

### 3.2 Geographic Segmentation

When to split by geography:
- You operate in markets with very different pricing (domestic vs.
  international, with currency conversion creating AOV differences).
- You launched in a new market recently — those customers will form their own
  cohorts and may have different retention patterns.
- Regulatory or seasonal differences (e.g., a Southern Hemisphere market with
  opposite seasonality will confuse your Q4 spike analysis).

When NOT to split: if pricing and behavior are similar across regions, splitting
just reduces sample sizes without adding insight.

### 3.3 Customer Type

**Consumer vs. business.** If you sell to both consumers and small businesses,
their purchasing patterns are fundamentally different. Business buyers have
higher AOV, more regular frequency, and different retention drivers. Mix them
and you get a bimodal distribution that fools every average.

**First-party vs. marketplace.** If you sell through your own channels AND
through marketplaces (Amazon, etc.), you may only have customer-level data for
first-party. Don't mix partial marketplace data with full first-party data.

### 3.4 Product-Based Segmentation

Sometimes the product itself defines the customer type:
- A furniture company that also sells small accessories has two very different
  purchase cycles. Furniture buyers purchase once every 3–5 years; accessory
  buyers might purchase quarterly. Mixing them gives you a meaningless average
  frequency.
- Consider running the audit separately for "big-ticket" and "replenishable"
  product lines if they have fundamentally different purchase rhythms.

### 3.5 How to Implement Segmentation

The simplest approach: filter the transactions table before running the
pipeline. Create a view or a filtered copy:

```sql
-- E-commerce only
CREATE VIEW transactions_ecomm AS
SELECT * FROM transactions WHERE channel = 'web';

-- Excluding employees and trade
CREATE VIEW transactions_clean AS
SELECT * FROM transactions
WHERE customer_type != 'employee'
  AND order_type != 'trade'
  AND order_type != 'b2b';
```

Then point the pipeline at the filtered view by updating `transactions_table`
in `audit_config.yaml`.

For running multiple segments, create a config file per segment:

```
config/
  audit_config_all.yaml          # All customers, cleaned
  audit_config_ecomm.yaml        # E-commerce only
  audit_config_retail.yaml       # Retail only
  audit_config_excl_whales.yaml  # Excluding top 0.5%
```

---

## Step 4: Validate the First Run

After your first clean run, check these before trusting the results:

### Sanity Checks

- **Total customer count** — does it match what your CRM or analytics tool
  reports? If the audit shows 80K customers but your CRM says 120K, you have
  a data gap or filtering issue.
- **Total revenue** — does it match your finance team's number for the same
  period? It won't be exact (different revenue recognition rules, returns
  timing, etc.) but should be within 5–10%.
- **Cohort sizes** — do they track with what you know about customer
  acquisition? If you ran a big campaign in Q3 2022, that cohort should be
  larger.
- **Period revenue** — plot total revenue by quarter. Does it match the
  seasonality and growth you know exists? Any quarter that looks wildly off
  suggests a data loading or filtering issue.

### Red Flags in Lens 1

- **Median lifetime orders = 1 and mean > 5:** You probably have a small
  number of extreme outliers (employees, trade accounts) pulling up the mean.
  Go back to Step 2.
- **AOV distribution with two clear peaks:** You're mixing two customer
  types (e.g., consumer and wholesale). Go back to Step 3.
- **Top decile accounts for >80% of revenue:** Almost certainly includes
  non-consumer accounts. Investigate the top 20 customers manually.

### Red Flags in Lens 3

- **Retention curves that go UP after tenure 0:** This means more customers
  are "active" at tenure 1 than at tenure 0, which shouldn't happen.
  Usually indicates a data issue with first-purchase dates (e.g., the
  `customer_first_purchase` table is using a date before your analysis
  window, so tenure 0 is partially outside the window).
- **One cohort with radically different retention:** If 2021-Q2 retains at
  3× the rate of every other cohort, something unusual happened — a data
  migration, a system change, or a one-time event. Investigate before
  drawing conclusions.

### Red Flags in Lens 5 (C3)

- **A single cohort layer dominates the entire chart:** You might have a
  one-time data import that assigned too many customers to a single cohort
  (e.g., a system migration that reset all "first purchase" dates).
- **Cohort layers growing over time instead of shrinking:** This means
  customers are being assigned to the wrong cohort, or "first purchase"
  dates are being retroactively updated.

---

## Step 5: Iterate and Compare

The real value comes from running the audit multiple times with different
cuts and comparing:

### Recommended Sequence

1. **Raw data run** — just to see what you're working with. Expect ugly
   distributions and obvious outliers.
2. **Cleaned data run** — after removing employees, trade, test orders, and
   revenue whales. This is your baseline.
3. **Segmented runs** — e-commerce vs. retail, or consumer vs. business, if
   applicable. Compare against the baseline to see which segment is driving
   overall trends.
4. **Sensitivity run** — change the recency window (e.g., 180 days vs. 365
   days) to see how the "active customer" definition affects Lenses 2 and 5.
   If the conclusions change dramatically based on this parameter, note it as
   a fragile finding.

### What to Compare Across Runs

- **Decile concentration:** Does removing whales change the story? If the top
  decile still holds 50%+ of revenue after cleaning, the concentration is
  real, not an artifact.
- **Retention trends:** Does the cohort quality decline seen in the "all
  customer" run persist in the e-commerce-only run? If yes, it's a real
  trend. If not, it might be a channel-mix effect.
- **Period decomposition:** In the cleaned run, which factor (customers,
  frequency, AOV) is driving revenue change? Is it the same factor in the
  segmented runs?

---

## Step 6: Common Pitfalls

### Pitfall: "The data is clean enough"

It never is on the first pass. Even well-maintained databases have edge cases.
The most insidious pollutants are the ones that look plausible — an employee
who orders 15 times a year isn't an obvious outlier, but 200 of them in your
data will inflate retention rates noticeably.

### Pitfall: Confusing "active" with "alive"

In non-contractual settings, a customer who hasn't bought in 11 months might
still be "alive" — they just haven't purchased yet. The recency window
(default: 365 days) is a crude heuristic, not a ground truth. Two people
can look at the same C3 chart and disagree on whether the business is
growing, depending on how they define "active." Be explicit about the
definition you're using.

### Pitfall: Survivorship bias in per-customer metrics

Lens 3 warns about this: revenue per *active* customer at tenure 4 is higher
than at tenure 0, but that doesn't mean customers are spending more. It means
the low-spenders already left. The remaining pool is biased toward heavy
buyers. Always pair per-active-customer metrics with retention rates to get
the full picture.

### Pitfall: Small cohort noise

A cohort of 30 customers will produce wildly unstable metrics. One whale in
a small cohort can make it look 3× better than its neighbors. The pipeline
flags cohorts below 50 customers, but even 50 is noisy. If your business
acquires fewer than 100 customers per quarter, consider using yearly cohorts
instead.

### Pitfall: Confusing correlation with causation in the product lens

Lens 6 might show that customers who enter through "Premium" items have
2× higher lifetime value. That doesn't mean you should push everyone toward
Premium first purchases — it might just mean that wealthier customers
self-select into Premium and would have been high-value regardless. The audit
shows *what*, not *why*.

### Pitfall: Ignoring the denominator

"Retention improved from 22% to 28%!" — but if the cohort shrank from 500 to
200 customers, the absolute number retained might have dropped. Always look at
both rates and absolute numbers.

---

## Quick Reference: Cleaning Checklist

Use this checklist before considering a run "clean":

- [ ] Employee purchases removed or flagged
- [ ] Trade / wholesale / B2B orders removed or separated
- [ ] Corporate discount orders reviewed
- [ ] Test orders removed (QA, dev, store demos)
- [ ] Fraud / chargeback orders excluded
- [ ] Returns are properly netted (or noted as limitation)
- [ ] Gift card purchases and redemptions handled
- [ ] Revenue whales identified and run compared with/without
- [ ] Customer ID deduplication checked (no one person = multiple IDs)
- [ ] Currency is consistent (single currency, or converted)
- [ ] Tax treatment is consistent (gross vs. net)
- [ ] Date range covers complete periods (no partial quarters at edges)
- [ ] Channel segmentation decided (all, ecomm, retail, or separate runs)
- [ ] Subscription revenue handled (included, excluded, or separate)
- [ ] Total revenue cross-checked against finance
- [ ] Total customer count cross-checked against CRM

---

## Appendix: Example Cleaning SQL

These are starting points — adapt column names and logic to your schema.

```sql
-- Create a cleaned view excluding common pollutants
CREATE VIEW transactions_clean AS
SELECT *
FROM transactions
WHERE 1=1
  -- Remove employees
  AND customer_id NOT IN (
      SELECT customer_id FROM employee_customers
  )
  -- Remove trade/wholesale
  AND COALESCE(order_type, '') NOT IN ('trade', 'wholesale', 'b2b')
  -- Remove test orders
  AND revenue > 0.50  -- sub-dollar orders are usually tests
  AND LOWER(COALESCE(customer_email, '')) NOT LIKE '%@yourcompany.com'
  AND LOWER(COALESCE(customer_name, '')) NOT LIKE '%test%'
  -- Remove fraud
  AND COALESCE(fraud_flag, 0) = 0
  -- Remove gift card purchases (keep redemptions)
  AND COALESCE(category, '') != 'Gift Card'
;

-- Identify potential revenue whales for review
SELECT
    customer_id,
    SUM(revenue) AS lifetime_revenue,
    COUNT(DISTINCT transaction_id) AS lifetime_orders,
    AVG(revenue) AS avg_item_revenue
FROM transactions_clean
GROUP BY customer_id
ORDER BY lifetime_revenue DESC
LIMIT 25;

-- Revenue whale threshold (99.5th percentile)
SELECT PERCENTILE_CONT(0.995) WITHIN GROUP (ORDER BY lifetime_revenue)
FROM (
    SELECT customer_id, SUM(revenue) AS lifetime_revenue
    FROM transactions_clean
    GROUP BY customer_id
);
```
