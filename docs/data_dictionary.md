# Olist data dictionary

Run `venv/Scripts/python.exe ingestion/explore_data.py` to refresh.
Table names match the SQLite schema. Disk size includes any ZIP compression. Empty fields count as missing. IDs and postal prefixes are text. Dates remain strings. Duplicates count extra identical parsed rows.

| SQLite table | CSV | CSV bytes | Disk bytes | Rows | Columns | Missing cells | Duplicates |
|---|---|---:|---:|---:|---:|---:|---:|
| customers | olist_customers_dataset.csv | 9,033,957 | 4,814,694 | 99,441 | 5 | 0 | 0 |
| orders | olist_orders_dataset.csv | 17,654,914 | 7,080,364 | 99,441 | 8 | 4,908 | 0 |
| order_items | olist_order_items_dataset.csv | 15,438,671 | 6,674,851 | 112,650 | 7 | 0 | 0 |
| order_payments | olist_order_payments_dataset.csv | 5,777,138 | 2,609,426 | 103,886 | 5 | 0 | 0 |
| order_reviews | olist_order_reviews_dataset.csv | 14,451,670 | 6,733,913 | 99,224 | 7 | 145,903 | 0 |
| products | olist_products_dataset.csv | 2,379,446 | 1,066,775 | 32,951 | 9 | 2,448 | 0 |
| sellers | olist_sellers_dataset.csv | 174,703 | 174,703 | 3,095 | 4 | 0 | 0 |
| category_translation | product_category_name_translation.csv | 2,613 | 2,613 | 71 | 2 | 0 | 0 |
| geolocation | olist_geolocation_dataset.csv | 61,273,883 | 15,651,556 | 1,000,163 | 5 | 0 | 261,831 |

## Relationships

A foreign key links a child row to its parent. Both tables use the column shown. Unmatched counts exclude blanks. The last column counts parents without children.

| Child | Parent | Candidate foreign key | Blank | Unmatched rows | Unmatched distinct keys | Parents without children |
|---|---|---|---:|---:|---:|---:|
| orders | customers | customer_id | 0 | 0 | 0 | 0 |
| order_items | products | product_id | 0 | 0 | 0 | 0 |
| order_items | sellers | seller_id | 0 | 0 | 0 | 0 |
| products | category_translation | product_category_name | 610 | 13 | 2 | 0 |
| order_items | orders | order_id | 0 | 0 | 0 | 775 |
| order_payments | orders | order_id | 0 | 0 | 0 | 1 |
| order_reviews | orders | order_id | 0 | 0 | 0 | 768 |

Use customer_id to connect an order to its customer record. Use customer_unique_id to recognize repeat buyers. Items link orders to products and sellers. Payments and reviews also belong to orders. Aggregate each child table by order before combining totals to avoid double counting.

Postal prefixes repeat in geolocation. A direct join can multiply rows. Use a unique prefix lookup for geographic analysis.

- customers has 278 rows without a matching prefix.
- sellers has 7 rows without a matching prefix.

## customers

Candidate primary key `customer_id` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| customer_id | string | 0 | 99,441 |
| customer_unique_id | string | 0 | 96,096 |
| customer_zip_code_prefix | string | 0 | 14,994 |
| customer_city | str | 0 | 4,119 |
| customer_state | str | 0 | 27 |

## orders

Candidate primary key `order_id` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| order_id | string | 0 | 99,441 |
| customer_id | string | 0 | 99,441 |
| order_status | str | 0 | 8 |
| order_purchase_timestamp | str | 0 | 98,875 |
| order_approved_at | str | 160 | 90,733 |
| order_delivered_carrier_date | str | 1,783 | 81,018 |
| order_delivered_customer_date | str | 2,965 | 95,664 |
| order_estimated_delivery_date | str | 0 | 459 |

## order_items

Candidate primary key `order_id, order_item_id` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| order_id | string | 0 | 98,666 |
| order_item_id | string | 0 | 21 |
| product_id | string | 0 | 32,951 |
| seller_id | string | 0 | 3,095 |
| shipping_limit_date | str | 0 | 93,318 |
| price | float64 | 0 | 5,968 |
| freight_value | float64 | 0 | 6,999 |

## order_payments

Candidate primary key `order_id, payment_sequential` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| order_id | string | 0 | 99,440 |
| payment_sequential | int64 | 0 | 29 |
| payment_type | str | 0 | 5 |
| payment_installments | int64 | 0 | 24 |
| payment_value | float64 | 0 | 29,077 |

## order_reviews

Candidate primary key `review_id, order_id` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| review_id | string | 0 | 98,410 |
| order_id | string | 0 | 98,673 |
| review_score | int64 | 0 | 5 |
| review_comment_title | str | 87,656 | 4,527 |
| review_comment_message | str | 58,247 | 36,159 |
| review_creation_date | str | 0 | 636 |
| review_answer_timestamp | str | 0 | 98,248 |

## products

Candidate primary key `product_id` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| product_id | string | 0 | 32,951 |
| product_category_name | str | 610 | 73 |
| product_name_lenght | float64 | 610 | 66 |
| product_description_lenght | float64 | 610 | 2,960 |
| product_photos_qty | float64 | 610 | 19 |
| product_weight_g | float64 | 2 | 2,204 |
| product_length_cm | float64 | 2 | 99 |
| product_height_cm | float64 | 2 | 102 |
| product_width_cm | float64 | 2 | 95 |

## sellers

Candidate primary key `seller_id` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| seller_id | string | 0 | 3,095 |
| seller_zip_code_prefix | string | 0 | 2,246 |
| seller_city | str | 0 | 611 |
| seller_state | str | 0 | 23 |

## category_translation

Candidate primary key `product_category_name` — Pass. 0 incomplete rows and 0 repeats after the first.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| product_category_name | str | 0 | 71 |
| product_category_name_english | str | 0 | 71 |

## geolocation

No natural primary key proposed. Use a generated row ID if needed.

| Column | pandas type | Missing | Distinct nonblank |
|---|---|---:|---:|
| geolocation_zip_code_prefix | string | 0 | 19,015 |
| geolocation_lat | float64 | 0 | 717,372 |
| geolocation_lng | float64 | 0 | 717,615 |
| geolocation_city | str | 0 | 8,011 |
| geolocation_state | str | 0 | 27 |
