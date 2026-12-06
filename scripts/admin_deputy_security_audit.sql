-- Read-only verification of the live Admin / Deputy authorization boundary.
-- Run with a database role that can inspect catalog metadata.
-- This script performs no INSERT, UPDATE, DELETE, DDL, or RPC mutations.

DO $audit$
DECLARE
    v_def text;
    v_policy text;
    v_count integer;
    v_oid oid;
BEGIN
    -- Admin-only financial mutations: no Deputy branch or exception.
    FOREACH v_def IN ARRAY ARRAY[
        pg_catalog.pg_get_functiondef('private.admin_enqueue_balance_adjustment_v1(uuid,numeric,text,uuid)'::regprocedure),
        pg_catalog.pg_get_functiondef('private.admin_retry_failed_financial_event_v1(uuid)'::regprocedure),
        pg_catalog.pg_get_functiondef('private.admin_review_transaction_v1(uuid,text,uuid,text)'::regprocedure)
    ] LOOP
        IF position('role <> ''admin''' in v_def)=0
           OR position('deputy' in lower(v_def))>0 THEN
            RAISE EXCEPTION 'Admin financial mutation RPC is not restricted to Admin';
        END IF;
    END LOOP;

    -- Engine may apply an admin-approved financial event, never a Deputy event.
    v_def := pg_catalog.pg_get_functiondef(
        'public.engine_apply_financial_event_v1(uuid,text,bigint,text)'::regprocedure
    );
    IF position('role = ''admin''' in v_def)=0
       OR position('deputy' in lower(v_def))>0 THEN
        RAISE EXCEPTION 'Engine financial apply does not enforce Admin requester';
    END IF;

    -- Deputy must not initiate deposits or withdrawals.
    FOREACH v_def IN ARRAY ARRAY[
        pg_catalog.pg_get_functiondef('private.request_deposit_v1(uuid,numeric,uuid,text)'::regprocedure),
        pg_catalog.pg_get_functiondef('private.request_withdrawal_v1(uuid,numeric,text,text)'::regprocedure)
    ] LOOP
        IF position('Deputy role is read-only' in v_def)=0 THEN
            RAISE EXCEPTION 'Deputy self-service financial mutation guard is missing';
        END IF;
    END LOOP;

    -- Deputy must not be eligible to trade through Engine bootstrap.
    v_def := pg_catalog.pg_get_functiondef('public.engine_bootstrap_account_v1(uuid)'::regprocedure);
    IF position('p.role <> ''deputy''' in v_def)=0 THEN
        RAISE EXCEPTION 'Deputy trading eligibility guard is missing';
    END IF;

    -- Deputy may view the global transaction management surface.
    SELECT qual INTO v_policy
    FROM pg_catalog.pg_policies
    WHERE schemaname='public' AND tablename='transactions'
      AND policyname='transactions_select_own_or_admin' AND cmd='SELECT';
    IF v_policy IS NULL
       OR position('deputy' in lower(v_policy))=0
       OR position('admin' in lower(v_policy))=0 THEN
        RAISE EXCEPTION 'Admin / Deputy transaction read policy is missing';
    END IF;

    -- Every public base table must have RLS enabled.
    SELECT count(*) INTO v_count
    FROM pg_catalog.pg_tables
    WHERE schemaname='public' AND rowsecurity=false;
    IF v_count<>0 THEN
        RAISE EXCEPTION 'Public tables without RLS detected: %',v_count;
    END IF;

    -- Authenticated / anon must not have direct write grants on public tables.
    SELECT count(*) INTO v_count
    FROM information_schema.role_table_grants
    WHERE table_schema='public'
      AND grantee IN ('anon','authenticated')
      AND privilege_type IN ('INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER');
    IF v_count<>0 THEN
        RAISE EXCEPTION 'Direct public-table write grants detected: %',v_count;
    END IF;

    -- Private mutation RPCs are callable by authenticated only because their
    -- SECURITY DEFINER bodies enforce the active Admin role.
    FOREACH v_oid IN ARRAY ARRAY[
        'private.admin_enqueue_balance_adjustment_v1(uuid,numeric,text,uuid)'::regprocedure::oid,
        'private.admin_retry_failed_financial_event_v1(uuid)'::regprocedure::oid,
        'private.admin_review_transaction_v1(uuid,text,uuid,text)'::regprocedure::oid
    ] LOOP
        IF NOT has_function_privilege('authenticated',v_oid,'EXECUTE')
           OR has_function_privilege('anon',v_oid,'EXECUTE') THEN
            RAISE EXCEPTION 'Unexpected execute grants on private Admin RPC';
        END IF;
    END LOOP;

    -- The RLS auto-enable DDL event trigger must remain active.
    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_event_trigger
        WHERE evtname='ensure_rls' AND evtenabled='O'
    ) THEN
        RAISE EXCEPTION 'ensure_rls event trigger is missing or disabled';
    END IF;
END;
$audit$;

SELECT
    'PASS' AS audit_result,
    (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
     WHERE n.nspname IN ('public','private') AND p.prokind='f') AS audited_functions,
    (SELECT count(*) FROM pg_policies WHERE schemaname='public') AS public_policies,
    (SELECT count(*) FROM pg_tables WHERE schemaname='public' AND rowsecurity) AS rls_enabled_tables,
    (SELECT count(*) FROM information_schema.role_table_grants
     WHERE table_schema='public' AND grantee='authenticated'
       AND privilege_type='SELECT') AS authenticated_select_grants;
