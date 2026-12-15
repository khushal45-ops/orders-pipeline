select
    review_id,
    order_id,
    review_score,
    case when review_comment_title ~ '[^[:space:]]' then review_comment_title end as review_comment_title,
    case when review_comment_message ~ '[^[:space:]]' then review_comment_message end as review_comment_message,
    review_creation_date as review_created_at,
    review_answer_timestamp as review_answered_at
from {{ source('olist', 'order_reviews') }}
