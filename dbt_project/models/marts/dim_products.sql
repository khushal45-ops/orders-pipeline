select
    product_id,
    product_category_name,
    product_category_name_english,
    category_label,
    product_name_length,
    product_description_length,
    product_photo_count,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm
from {{ ref('int_products_enriched') }}
