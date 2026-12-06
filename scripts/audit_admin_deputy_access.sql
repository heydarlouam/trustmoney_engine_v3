-- Read-only schema contract checks for Admin / Deputy access.
-- Safe to run against production: this script performs catalog reads only.
DO $audit$
DECLARE
  v_count integer;
  v_bad text;
BEGIN
  SELECT count(*) INTO v_count
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public'
    AND c.relkind = 'r'
    AND c.relrowsecurity;
  IF v_count <> 10 THEN
    RAISE EXCEPTION 'Expected RLS on 10 public tables; found %', v_count;
  END IF;

  SELECT string_agg(c.relname, ', ' ORDER BY c.relname) INTO v_bad
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public'
    AND c.relkind = 'r'
    AND (
      has_table_privilege('authenticated', c.oid, 'INSERT')
      OR has_table_privilege('authenticated', c.oid, 'UPDATE')
      OR has_table_privilege('authenticated', c.oid, 'DELETE')
      OR has_table_privilege('anon', c.oid, 'SELECT')
    );
  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'Unexpected direct table privileges: %', v_bad;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename = 'transactions'
      AND policyname = 'transactions_select_own_or_admin'
      AND cmd = 'SELECT'
      AND qual ILIKE '%deputy%'
      AND qual ILIKE '%admin%'
  ) THEN
    RAISE EXCEPTION 'Transactions global read policy for Admin/Deputy is missing';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_event_trigger
    WHERE evtname = 'ensure_rls' AND evtenabled = 'O'
  ) THEN
    RAISE EXCEPTION 'ensure_rls event trigger is missing or disabled';
  END IF;

  -- Administrative RPC implementations must contain an explicit active-admin check.
  SELECT string_agg(x.function_name, ', ' ORDER BY x.function_name) INTO v_bad
  FROM (
    SELECT p.proname AS function_name, pg_get_functiondef(p.oid) AS body
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'private'
      AND p.proname IN (
        'admin_review_transaction_v1',
        'admin_retry_failed_financial_event_v1',
        'admin_enqueue_balance_adjustment_v1'
      )
  ) x
  WHERE x.body NOT ILIKE '%is_active=true%'
     OR x.body NOT ILIKE '%role%admin%'
     OR x.body NOT ILIKE '%Active admin role is required%';

  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'Admin RPC authorization check missing or changed: %', v_bad;
  END IF;

  -- User deposit/withdrawal RPCs must explicitly reject Deputy.
  SELECT string_agg(x.function_name, ', ' ORDER BY x.function_name) INTO v_bad
  FROM (
    SELECT p.proname AS function_name, pg_get_functiondef(p.oid) AS body
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'private'
      AND p.proname IN ('request_deposit_v1', 'request_withdrawal_v1')
  ) x
  WHERE x.body NOT ILIKE '%role = ''deputy''%'
     OR x.body NOT ILIKE '%Deputy role is read-only%';

  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'Deputy mutation guard missing or changed: %', v_bad;
  END IF;


  -- The read-only management predicate must be tightly scoped and hardened.
  IF NOT EXISTS (
    SELECT 1
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'private'
      AND p.proname = 'is_active_management_viewer_v1'
      AND p.prosecdef
      AND p.proconfig @> ARRAY['search_path=""', 'row_security=off']
      AND has_function_privilege('authenticated', p.oid, 'EXECUTE')
      AND NOT has_function_privilege('anon', p.oid, 'EXECUTE')
  ) THEN
    RAISE EXCEPTION 'Hardened management read predicate is missing or unsafe';
  END IF;

  -- Each management table must have the Deputy/Admin SELECT policy.
  SELECT string_agg(t.table_name, ', ' ORDER BY t.table_name) INTO v_bad
  FROM (VALUES
    ('profiles'), ('trading_accounts'), ('orders'), ('balance_history'),
    ('financial_events'), ('order_events'), ('liquidation_events')
  ) AS t(table_name)
  WHERE NOT EXISTS (
    SELECT 1 FROM pg_policies p
    WHERE p.schemaname = 'public'
      AND p.tablename = t.table_name
      AND p.policyname = t.table_name || '_select_management'
      AND p.cmd = 'SELECT'
      AND p.qual ILIKE '%is_active_management_viewer_v1%'
  );
  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'Missing management read policies: %', v_bad;
  END IF;

  -- Authenticated users need SELECT on event tables, but still no DML.
  IF NOT has_table_privilege('authenticated', 'public.financial_events', 'SELECT')
     OR NOT has_table_privilege('authenticated', 'public.order_events', 'SELECT')
     OR NOT has_table_privilege('authenticated', 'public.liquidation_events', 'SELECT') THEN
    RAISE EXCEPTION 'Authenticated SELECT grants for management event tables are missing';
  END IF;

  SELECT string_agg(c.relname, ', ' ORDER BY c.relname) INTO v_bad
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname = 'public'
    AND c.relname IN ('financial_events', 'order_events', 'liquidation_events')
    AND (
      has_table_privilege('authenticated', c.oid, 'INSERT')
      OR has_table_privilege('authenticated', c.oid, 'UPDATE')
      OR has_table_privilege('authenticated', c.oid, 'DELETE')
    );
  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'Management event tables have unexpected DML grants: %', v_bad;
  END IF;


  -- Financial processing has been cut over to synchronous Supabase RPCs.
  -- Never re-grant the legacy Engine financial queue endpoints to service_role.
  SELECT string_agg(x.function_name, ', ' ORDER BY x.function_name) INTO v_bad
  FROM (
    SELECT p.proname AS function_name, p.oid
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'
      AND (p.proname, pg_get_function_identity_arguments(p.oid)) IN (
        ('engine_claim_financial_events_v1', 'p_worker_id text, p_batch_size integer, p_lease_seconds integer'),
        ('engine_complete_financial_event_v1', 'p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb'),
        ('engine_fail_financial_event_v1', 'p_request_id uuid, p_worker_id text, p_error text, p_retry_delay_seconds integer'),
        ('engine_renew_financial_event_v1', 'p_request_id uuid, p_worker_id text, p_lease_seconds integer'),
        ('engine_apply_financial_event_v1', 'p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text')
      )
  ) x
  WHERE has_function_privilege('service_role', x.oid, 'EXECUTE')
     OR has_function_privilege('authenticated', x.oid, 'EXECUTE')
     OR has_function_privilege('anon', x.oid, 'EXECUTE');
  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'Legacy Engine financial RPCs must remain inaccessible: %', v_bad;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'private'
      AND p.proname = 'apply_financial_event_now_v1'
      AND p.prosecdef
      AND NOT has_function_privilege('service_role', p.oid, 'EXECUTE')
      AND NOT has_function_privilege('authenticated', p.oid, 'EXECUTE')
      AND NOT has_function_privilege('anon', p.oid, 'EXECUTE')
  ) THEN
    RAISE EXCEPTION 'Private synchronous financial apply helper is missing or externally executable';
  END IF;

  -- Engine retains only the service RPCs required for bootstrap, order intent,
  -- and trading result synchronization.
  SELECT count(*) INTO v_count
  FROM pg_proc p
  JOIN pg_namespace n ON n.oid = p.pronamespace
  WHERE n.nspname = 'public'
    AND p.proname IN (
      'engine_bootstrap_account_v1',
      'engine_register_order_intent_v1',
      'engine_reject_order_intent_v1',
      'sync_engine_order_result_v1',
      'sync_engine_pending_fill_v1',
      'sync_engine_liquidation_result_v1'
    );
  IF v_count <> 6 THEN
    RAISE EXCEPTION 'Expected 6 required Engine service RPCs; found %', v_count;
  END IF;

  SELECT string_agg(x.function_name, ', ' ORDER BY x.function_name) INTO v_bad
  FROM (
    SELECT p.proname AS function_name, p.oid
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'
      AND p.proname IN (
        'engine_bootstrap_account_v1',
        'engine_register_order_intent_v1',
        'engine_reject_order_intent_v1',
        'sync_engine_order_result_v1',
        'sync_engine_pending_fill_v1',
        'sync_engine_liquidation_result_v1'
      )
  ) x
  WHERE NOT has_function_privilege('service_role', x.oid, 'EXECUTE')
     OR has_function_privilege('authenticated', x.oid, 'EXECUTE')
     OR has_function_privilege('anon', x.oid, 'EXECUTE');
  IF v_bad IS NOT NULL THEN
    RAISE EXCEPTION 'Required Engine service RPC grants are missing or overexposed: %', v_bad;
  END IF;

  RAISE NOTICE 'Admin/Deputy catalog security contract checks passed';
END
$audit$;
