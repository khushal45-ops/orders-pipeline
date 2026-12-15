# Business metrics

The six PostgreSQL tables in [the reporting schema](../dbt_project/models/marts/reporting.yml) summarize the current Olist snapshot. Run the [complete build](../README.md#check-sources-and-build-all-models) after refreshing raw data. Reporting tables retain their previous contents until rebuilt. Query a completed build between refreshes.

| Table in marts | One row per | Status filter | Verified rows |
|---|---|---|---:|
| mart_sales_monthly | Observed purchase month | All | 25 |
| mart_customer_summary | Buyer with at least one order | All | 96,096 |
| mart_product_performance | Product with delivered units | Delivered | 32,216 |
| mart_seller_performance | Seller with delivered units | Delivered | 2,970 |
| mart_delivery_monthly | Observed purchase month | All for coverage, delivered for outcomes | 25 |
| mart_payment_summary | Recorded payment method | All | 5 |

## Month and payment rules

Both monthly reports use the first day of the purchase month as a label. Join them one-to-one on month_start. The daily calendar starts on September 4, 2016. Its month_start includes September 1 even though its date_key does not. Joining monthly amounts to every calendar day would duplicate them.

Order count includes cancellations and unavailable orders. active_days counts distinct purchase dates. all_days requires purchases on every calendar day. Growth is 100 times the change in orders divided by the prior count. A missing month, either month lacking coverage, or a zero denominator gives NULL. Of 25 observed months, six lack full daily coverage and 18 have eligible growth comparisons. Missing months have unknown sales. Daily activity is a coverage proxy and can exclude genuine zero-order days.

Recorded payments are amounts in BRL before refund adjustments. The data has no settlement date. Monthly totals attribute payments to the order's purchase date. Count each paid order once after summing split payments, including genuine zero amounts. With no payment records, monthly total is zero to match the analytical SQL, paid_orders is zero and average order value is NULL. November 2017 had 7,544 orders, 62.90% growth and R$1,194,882.80 recorded.

## Buyers

Group customer registrations by customer_unique_id. Frequency is the number of orders in the snapshot. First and last dates describe observed purchases only. A buyer with at least two orders is a repeat buyer. The flag supports recalculating the rate for a selected group of buyers. A buyer with no payments retains NULL for the amount and average. Use the order fact to recalculate a buyer's history within a different reporting period.

```sql
select count(*) as buyers,
       round(avg(order_count), 4) as orders_per_buyer,
       count(*) filter (where is_repeat_buyer) as repeat_buyers,
       round(100 * avg(is_repeat_buyer::int), 2) as repeat_pct
from marts.mart_customer_summary;
```

There are 2,997 repeat buyers (3.12%) and 1.0348 orders per buyer across 96,096 buyers.

## Products and sellers

Each delivered item line contributes one unit and its price excluding freight. Both reports independently total 110,197 units and R$13,221,498.11. Do not add the two reports together. Product labels follow the English, Portuguese, Unknown fallback. Group products by category_label and sum units to reproduce category rankings. Distinct order counts overlap across products and sellers.

The seller report groups lines by seller and order before attaching outcomes. A shared order counts once for each participating seller. The 97,811 measurable seller-order observations describe associated orders. They cannot identify responsibility for delays. Use measured_orders to assess sample size. For a combined delivery duration across sellers use distinct order facts where appropriate, avoiding averages of rounded seller averages.

## Delivery

Only delivered orders with actual and promised timestamps contribute to measured_orders. Receipt by the promised calendar day is on time. The rate is 100 times on-time count divided by measured count. Duration is fractional days from purchase to receipt. Months without measured deliveries retain NULL rates and durations. Incomplete months remain visible with their coverage flag. Delivery outcomes for recent purchases may still be incomplete.

## Payment methods

Count each payment record once regardless of installments. An order can use multiple methods. orders_using_method counts distinct orders within each method and cannot be added across methods. Contribution is 100 times method BRL divided by all recorded BRL. A zero overall total yields NULL. The three not_defined entries total R$0.00 and contribute 0.00% here. Rounded percentages may sum to 99.99%.

## Combining periods

Use totals and their corresponding denominators. Never sum percentages or take a simple mean of monthly averages. The following calculations reproduce the snapshot average of R$160.99 per paid order and the 93.23% on-time rate across 96,470 measurable orders.

```sql
select round(sum(recorded_payment_brl) / nullif(sum(paid_orders), 0), 2) as average_brl
from marts.mart_sales_monthly;

select round(100 * sum(on_time_orders) / nullif(sum(measured_orders), 0), 2) as on_time_pct,
       round(sum(total_delivery_days) / nullif(sum(measured_orders), 0), 2) as average_days
from marts.mart_delivery_monthly;
```

The buyer, product, seller and payment summaries cover the full snapshot. Use the [facts](dimensional_model.md) for date-filtered detail. The original [analytical SQL](../analytics/postgres_queries.sql) remains the independent reference.
