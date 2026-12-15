{% test order_group_count(model, source_table) %}
    select 1 as mismatched_order_groups
    where (select count(*) from {{ model }})
       <> (select count(distinct order_id) from {{ source('olist', source_table) }})
{% endtest %}
