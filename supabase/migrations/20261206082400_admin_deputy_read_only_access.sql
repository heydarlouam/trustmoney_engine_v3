-- Enforce the TrustMoney Admin / Deputy authorization boundary.
-- Admin may mutate; Deputy may only read transactions through the existing
-- management read surface. No table or column is added.

DO $migration$
DECLARE
    v_definition text;
BEGIN
    v_definition := pg_catalog.pg_get_functiondef(
        'private.admin_enqueue_balance_adjustment_v1(uuid,numeric,text,uuid)'::regprocedure
    );
    IF pg_catalog.position('v_admin_role NOT IN (''admin'',''deputy'')' IN v_definition) = 0 THEN
        RAISE EXCEPTION 'Unexpected balance-adjustment authorization definition';
    END IF;
    v_definition := pg_catalog.replace(
        v_definition,
        'v_admin_role NOT IN (''admin'',''deputy'')',
        'v_admin_role <> ''admin'''
    );
    EXECUTE v_definition;

    v_definition := pg_catalog.pg_get_functiondef(
        'private.admin_retry_failed_financial_event_v1(uuid)'::regprocedure
    );
    IF pg_catalog.position('v_role NOT IN (''admin'',''deputy'')' IN v_definition) = 0 THEN
        RAISE EXCEPTION 'Unexpected financial-event retry authorization definition';
    END IF;
    v_definition := pg_catalog.replace(
        v_definition,
        'v_role NOT IN (''admin'',''deputy'')',
        'v_role <> ''admin'''
    );
    EXECUTE v_definition;

    v_definition := pg_catalog.pg_get_functiondef(
        'private.admin_review_transaction_v1(uuid,text,uuid,text)'::regprocedure
    );
    IF pg_catalog.position('v_admin_role NOT IN (''admin'',''deputy'')' IN v_definition) = 0 THEN
        RAISE EXCEPTION 'Unexpected transaction-review authorization definition';
    END IF;
    v_definition := pg_catalog.replace(
        v_definition,
        'v_admin_role NOT IN (''admin'',''deputy'')',
        'v_admin_role <> ''admin'''
    );
    EXECUTE v_definition;

    v_definition := pg_catalog.pg_get_functiondef(
        'public.engine_apply_financial_event_v1(uuid,text,bigint,text)'::regprocedure
    );
    IF pg_catalog.position('role IN (''admin'', ''deputy'')' IN v_definition) = 0 THEN
        RAISE EXCEPTION 'Unexpected Engine financial-apply authorization definition';
    END IF;
    v_definition := pg_catalog.replace(
        v_definition,
        'role IN (''admin'', ''deputy'')',
        'role = ''admin'''
    );
    EXECUTE v_definition;
END;
$migration$;

-- Preserve user-owned transaction visibility and grant the same global
-- transaction read surface to active Admin and Deputy management users.
DROP POLICY IF EXISTS transactions_select_own_or_admin ON public.transactions;

CREATE POLICY transactions_select_own_or_admin
ON public.transactions
FOR SELECT
TO authenticated
USING (
    user_id = (SELECT auth.uid())
    OR EXISTS (
        SELECT 1
        FROM public.profiles AS p
        WHERE p.id = (SELECT auth.uid())
          AND p.is_active = true
          AND p.role IN ('admin', 'deputy')
    )
);

-- Fail the migration if any targeted privileged path still admits Deputy.
DO $verification$
DECLARE
    v_definition text;
BEGIN
    FOREACH v_definition IN ARRAY ARRAY[
        pg_catalog.pg_get_functiondef(
            'private.admin_enqueue_balance_adjustment_v1(uuid,numeric,text,uuid)'::regprocedure
        ),
        pg_catalog.pg_get_functiondef(
            'private.admin_retry_failed_financial_event_v1(uuid)'::regprocedure
        ),
        pg_catalog.pg_get_functiondef(
            'private.admin_review_transaction_v1(uuid,text,uuid,text)'::regprocedure
        ),
        pg_catalog.pg_get_functiondef(
            'public.engine_apply_financial_event_v1(uuid,text,bigint,text)'::regprocedure
        )
    ]
    LOOP
        IF pg_catalog.position('deputy' IN pg_catalog.lower(v_definition)) > 0 THEN
            RAISE EXCEPTION 'Deputy authorization remains in a financial mutation path';
        END IF;
    END LOOP;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_catalog.pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'transactions'
          AND policyname = 'transactions_select_own_or_admin'
          AND cmd = 'SELECT'
          AND qual ILIKE '%deputy%'
          AND qual ILIKE '%admin%'
    ) THEN
        RAISE EXCEPTION 'Admin / Deputy transaction read policy was not installed';
    END IF;
END;
$verification$;
