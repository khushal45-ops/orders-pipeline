{% test same_row_count(model, source_table) %}
    select 1 as row_count_mismatch
    where (select count(*) from {{ model }})
       <> (select count(*) from {{ source('olist', source_table) }})
{% endtest %}
