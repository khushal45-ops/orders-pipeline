select
    p.product_id,
    p.product_category_name,
    t.product_category_name_english,
    coalesce(t.product_category_name_english, p.product_category_name, 'Unknown') as category_label,
    p.product_name_length,
    p.product_description_length,
    p.product_photo_count,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm
from {{ ref('stg_olist_products') }} p
left join {{ ref('stg_olist_category_translation') }} t using (product_category_name)
