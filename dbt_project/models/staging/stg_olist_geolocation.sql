select
    geolocation_id,
    geolocation_zip_code_prefix,
    geolocation_lat as latitude,
    geolocation_lng as longitude,
    lower(trim(geolocation_city)) as geolocation_city,
    upper(trim(geolocation_state)) as geolocation_state
from {{ source('olist', 'geolocation') }}
