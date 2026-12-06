-- Read-only verification of the Supabase-owned financial workflow cutover.
-- Run after migration 20261206112321_supabase_direct_financial_and_order_intents.
-- This script performs no data or schema mutations.

DO $audit$
DECLARE
    v_oid oid;
    v_count integer;
    v_constraint text;
    v_def text;
BEGIN
    -- Retired Engine queue/apply RPCs must not be executable by any API role.
    FOREACH v_oid IN ARRAY ARRAY[
        'public.engine_claim_financial_events_v1(text,integer,integer)'::regprocedure::oid,
        'public.engine_complete_financial_event_v1(uuid,text,text,text,bigint,jsonb)'::regprocedure::oid,
        'public.engine_fail_financial_event_v1(uuid,text,text,integer)'::regprocedure::oid,
        'public.engine_renew_financial_event_v1(uuid,text,integer)'::regprocedure::oid,
        'public.engine_apply_financial_event_v1(uuid,text,bigint,text)'::regprocedure::oid
    ] LOOP
        IF has_function_privilege('service_role',v_oid,'EXECUTE')
           OR has_function_privilege('authenticated',v_oid,'EXECUTE')
           OR has_function_privilege('anon',v_oid,'EXECUTE') THEN
            RAISE EXCEPTION 'A retired Engine financial RPC still has API-role execute access';
        END IF;
    END LOOP;

    -- The internal synchronous apply helper is not an external RPC.
    v_oid := 'private.apply_financial_event_now_v1(uuid,bigint)'::regprocedure::oid;
    IF has_function_privilege('service_role',v_oid,'EXECUTE')
       OR has_function_privilege('authenticated',v_oid,'EXECUTE')
       OR has_function_privilege('anon',v_oid,'EXECUTE') THEN
        RAISE EXCEPTION 'Internal financial apply helper is externally executable';
    END IF;

    -- Engine retains only bootstrap, trading sync, and order-intent operations.
    FOREACH v_oid IN ARRAY ARRAY[
        'public.engine_register_order_intent_v1(jsonb)'::regprocedure::oid,
        'public.engine_reject_order_intent_v1(uuid,uuid,text)'::regprocedure::oid,
        'public.engine_bootstrap_account_v1(uuid)'::regprocedure::oid,
        'public.sync_engine_order_result_v1(jsonb)'::regprocedure::oid,
        'public.sync_engine_pending_fill_v1(jsonb)'::regprocedure::oid,
        'public.sync_engine_liquidation_result_v1(jsonb)'::regprocedure::oid
    ] LOOP
        IF NOT has_function_privilege('service_role',v_oid,'EXECUTE') THEN
            RAISE EXCEPTION 'A required Engine trading/bootstrap RPC is not executable';
        END IF;
    END LOOP;

    -- User and Admin financial RPCs remain authenticated entry points.
    FOREACH v_oid IN ARRAY ARRAY[
        'public.request_deposit_v1(uuid,numeric,uuid,text)'::regprocedure::oid,
        'public.request_withdrawal_v1(uuid,numeric,text,text)'::regprocedure::oid,
        'public.admin_review_transaction_v1(uuid,text,uuid,text)'::regprocedure::oid,
        'public.admin_enqueue_balance_adjustment_v1(uuid,numeric,text,uuid)'::regprocedure::oid,
        'public.admin_retry_failed_financial_event_v1(uuid)'::regprocedure::oid
    ] LOOP
        IF NOT has_function_privilege('authenticated',v_oid,'EXECUTE')
           OR has_function_privilege('anon',v_oid,'EXECUTE') THEN
            RAISE EXCEPTION 'A required authenticated financial RPC has unexpected grants';
        END IF;
    END LOOP;

    -- Public financial entry points apply synchronously through Supabase.
    FOREACH v_oid IN ARRAY ARRAY[
        'private.request_withdrawal_v1(uuid,numeric,text,text)'::regprocedure::oid,
        'private.admin_review_transaction_v1(uuid,text,uuid,text)'::regprocedure::oid,
        'private.admin_enqueue_balance_adjustment_v1(uuid,numeric,text,uuid)'::regprocedure::oid,
        'private.admin_retry_failed_financial_event_v1(uuid)'::regprocedure::oid
    ] LOOP
        IF pg_catalog.strpos(
            pg_catalog.pg_get_functiondef(v_oid),
            'private.apply_financial_event_now_v1'
        )=0 THEN
            RAISE EXCEPTION 'A financial RPC still depends on Engine processing';
        END IF;
    END LOOP;

    -- Legacy failed withdrawal requests must be revalidated as flat-account
    -- operations before an Admin can retry them.
    v_def := pg_catalog.pg_get_functiondef(
        'private.admin_retry_failed_financial_event_v1(uuid)'::regprocedure
    );
    IF position('withdrawal_request' in v_def)=0
       OR position('withdrawal_rejection' in v_def)=0
       OR position('Withdrawal request no longer meets balance and flat-account requirements' in v_def)=0 THEN
        RAISE EXCEPTION 'Withdrawal retry guard verification failed';
    END IF;

    -- Order synchronization compares the text client_request_id to a UUID string.
    v_def := pg_catalog.pg_get_functiondef(
        'public.sync_engine_order_result_v1(jsonb)'::regprocedure
    );
    IF (
        pg_catalog.length(v_def)
        - pg_catalog.length(pg_catalog.replace(
            v_def,'v_order.client_request_id=v_request_id::text',''
        ))
    ) / pg_catalog.length('v_order.client_request_id=v_request_id::text') <> 2 THEN
        RAISE EXCEPTION 'Order sync client request ID type guard is missing';
    END IF;

    -- Financial history remains; no replacement financial table is introduced.
    IF to_regclass('public.financial_events') IS NULL
       OR to_regclass('public.transactions') IS NULL
       OR to_regclass('public.balance_history') IS NULL THEN
        RAISE EXCEPTION 'A required financial history table is missing';
    END IF;

    SELECT count(*) INTO v_count
    FROM pg_catalog.pg_tables
    WHERE schemaname='public';
    IF v_count<>10 THEN
        RAISE EXCEPTION 'Unexpected public table count after financial cutover: %',v_count;
    END IF;

    SELECT pg_catalog.pg_get_constraintdef(oid) INTO v_constraint
    FROM pg_catalog.pg_constraint
    WHERE conrelid='public.order_events'::regclass
      AND conname='order_events_status_check';
    IF v_constraint IS NULL
       OR position('pending' in v_constraint)=0
       OR position('completed' in v_constraint)=0
       OR position('rejected' in v_constraint)=0 THEN
        RAISE EXCEPTION 'Order intent receipt statuses are not enabled';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_indexes
        WHERE schemaname='public'
          AND tablename='order_events'
          AND indexname='order_events_pending_place_order_user_idx'
    ) THEN
        RAISE EXCEPTION 'Pending place-order intent index is missing';
    END IF;
END;
$audit$;

SELECT
    'PASS' AS financial_cutover_audit,
    (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
     WHERE n.nspname='public' AND p.proname LIKE 'engine_%financial_event%') AS legacy_financial_rpc_count,
    (SELECT count(*) FROM pg_tables WHERE schemaname='public') AS public_table_count,
    (SELECT count(*) FROM pg_indexes WHERE schemaname='public' AND tablename='order_events') AS order_event_indexes;
