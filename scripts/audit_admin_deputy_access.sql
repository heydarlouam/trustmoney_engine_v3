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

  RAISE NOTICE 'Admin/Deputy catalog security contract checks passed';
END
$audit$;
