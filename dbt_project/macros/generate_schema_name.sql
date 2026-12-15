{# Both staging and intermediate share staging. Never concatenate schema names. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if node.resource_type == 'model' and custom_schema_name is not none -%}
        {{ exceptions.raise_compiler_error("Use the model folder to select staging or marts.") }}
    {%- elif node.resource_type == 'model' and node.fqn[1] == 'marts' -%}
        marts
    {%- else -%}
        staging
    {%- endif -%}
{%- endmacro %}
