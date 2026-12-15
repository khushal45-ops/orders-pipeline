# Olist dimensional model

The PostgreSQL `marts` schema contains three fact tables sharing four dimensions. Choose the fact that matches the business question. The [dbt models](../dbt_project/models/marts/) are tables rebuilt from the current staging and intermediate views. They contain no historical versions of dimension attributes.

```mermaid
erDiagram
    dim_customers ||--o{ fct_orders : customer_id
    dim_customers ||--o{ fct_order_items : customer_id
    dim_customers ||--o{ fct_order_payments : customer_id
    dim_products ||--o{ fct_order_items : product_id
    dim_sellers ||--o{ fct_order_items : seller_id
    dim_date ||--o{ fct_orders : purchase_date
    dim_date ||--o{ fct_order_items : purchase_date
    dim_date ||--o{ fct_order_payments : purchase_date
    fct_orders ||--o{ fct_order_items : order_id
    fct_orders ||--o{ fct_order_payments : order_id
```

## Keys and grain

| Table | One row per | Logical primary key | Rows |
|---|---|---|---:|
| dim_customers | Customer registration | customer_id | 99,441 |
| dim_products | Product | product_id | 32,951 |
| dim_sellers | Seller | seller_id | 3,095 |
| dim_date | Calendar day | date_key | 1,314 |
| fct_orders | Order across all statuses | order_id | 99,441 |
| fct_order_items | Item sequence within order | order_id, order_item_id | 112,650 |
| fct_order_payments | Payment sequence within order | order_id, payment_sequence | 103,886 |

Source keys already identify each row deterministically. Preserve text IDs and postal prefixes, including leading zeros. Payment sequence is the original payment_sequential integer. The [schema tests](../dbt_project/models/marts/dimensional.yml) validate logical keys and relationships on build. PostgreSQL does not enforce these as physical constraints on the dbt tables.

All facts reference dim_customers by customer_id. Count repeat buyers by grouping orders by customer_unique_id after joining that dimension. Two or more purchases across all statuses qualify. The snapshot has 2,997 repeat buyers among 96,096 buyers. Registration geography can differ across purchases. Postal prefixes cannot uniquely identify locations.

Item facts carry the original product_id and seller_id. The product dimension retains both category labels. Prefer English, then Portuguese, then Unknown for display. No category or seller allocation is assumed for payments.

## Date roles

date_key is a PostgreSQL DATE. All facts reference it by purchase_date. Orders additionally reference approval_date, carrier_date, delivery_date and estimated_delivery_date. Items reference shipping_deadline_date. Join dim_date under a separate alias for each role and left join optional dates. Missing approvals and delivery events stay NULL. ISO weekdays run from Monday (1) to Sunday (7).

The calendar spans all eight staged event timestamps, including review creation and response. It covers 2016-09-04 through 2020-04-09 inclusive. A shipping deadline extends beyond the last purchase on 2018-10-17. Calendar coverage does not establish complete sales periods. Apply the [monthly coverage rules](data_quality.md#postgresql-analytics) before computing growth.

## Measures and safe joins

- Use fct_orders for counts, repeat purchases, delivery and review metrics. Average recorded_payment_brl over orders with a payment. A missing payment yields NULL and a genuine zero remains zero. Missing child counts are zero. Weight order review means by review_count for an overall rating.
- Delivery requires delivered status and recorded actual and promised times. delivery_days uses elapsed seconds divided by 86,400. delivered_on_time compares calendar dates and includes the promised day. Unmeasurable outcomes are NULL.
- Use fct_order_items for units, seller and product analysis. Each line contributes one unit. Product value excludes freight. Category rankings include delivered orders only. Deduplicate seller and order pairs before attributing delivery outcomes.
- Use fct_order_payments for payment-method totals across all statuses. Each entry contributes once, regardless of installments. Amounts are recorded BRL before refund adjustments. Purchase date is the only available attribution date.
- Use exact NUMERIC sums. Order amounts already summarize the detail tables. Never add those totals together or join the two detail tables directly. Two items and two payments would become four rows. Reduce each independently before combining, as in this example.

```sql
with items as (
    select order_id, sum(product_value_brl) as products
    from marts.fct_order_items group by order_id
), payments as (
    select order_id, sum(recorded_payment_brl) as paid
    from marts.fct_order_payments group by order_id
)
select o.order_id, i.products, p.paid
from marts.fct_orders o
left join items i using (order_id)
left join payments p using (order_id);
```

Run the [full build](../README.md#dbt-setup-level-3-in-progress) after each raw refresh. Avoid overlapping refreshes and builds. dbt updates individual tables independently, so check the complete build result before reporting.

## Reporting layer

Six [business reports](business_metrics.md) read these facts and dimensions. Only the monthly sales and delivery reports share a unique purchase-month key. For other combinations, choose the appropriate fact and aggregate before joining.
