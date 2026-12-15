-- Run once through psql as postgres. Stop and roll back on any error.
\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
    IF current_database() <> 'orders_analytics' OR current_user <> 'postgres' THEN
        RAISE EXCEPTION 'Expected postgres on orders_analytics';
    END IF;
END $$;
CREATE ROLE orders_dbt LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT CONNECT ON DATABASE orders_analytics TO orders_dbt;
GRANT USAGE ON SCHEMA raw TO orders_dbt;
GRANT SELECT ON raw.customers, raw.sellers, raw.products, raw.category_translation,
    raw.orders, raw.order_items, raw.order_payments, raw.order_reviews, raw.geolocation
    TO orders_dbt;
CREATE SCHEMA staging;
CREATE SCHEMA marts;
GRANT USAGE, CREATE ON SCHEMA staging, marts TO orders_dbt;
DO $$
BEGIN
    IF has_database_privilege('orders_dbt', current_database(), 'CREATE,TEMP')
       OR EXISTS (
           SELECT FROM pg_namespace
           WHERE nspname NOT IN ('staging', 'marts')
             AND has_schema_privilege('orders_dbt', oid, 'CREATE')
       )
       OR EXISTS (
           SELECT FROM pg_class
           WHERE relnamespace = 'raw'::regnamespace AND relkind IN ('r', 'p')
             AND has_table_privilege('orders_dbt', oid,
                 'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
       ) THEN
        RAISE EXCEPTION 'Unexpected inherited privileges. Review public grants.';
    END IF;
END $$;
SET LOCAL password_encryption = 'scram-sha-256';
\password orders_dbt
DO $$
BEGIN
    IF (SELECT rolpassword IS NULL FROM pg_authid WHERE rolname = 'orders_dbt') THEN
        RAISE EXCEPTION 'Password was not set';
    END IF;
END $$;
COMMIT;
