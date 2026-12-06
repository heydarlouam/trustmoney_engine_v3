-- Move financial event application into Supabase RPC transactions.
-- Reserve local-first place_order intents in the existing order_events table.
-- No new tables are created.

-- The Engine no longer claims, applies, completes, fails, or renews financial
-- events. Keep the legacy RPC definitions for controlled rollback/history,
-- but remove service_role execution. The private synchronous Supabase helper
-- calls engine_apply as its SECURITY DEFINER owner.
REVOKE ALL ON FUNCTION public.engine_claim_financial_events_v1(text,integer,integer)
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.engine_complete_financial_event_v1(uuid,text,text,text,bigint,jsonb)
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.engine_fail_financial_event_v1(uuid,text,text,integer)
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.engine_renew_financial_event_v1(uuid,text,integer)
    FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.engine_apply_financial_event_v1(uuid,text,bigint,text)
    FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE public.order_events
    DROP CONSTRAINT IF EXISTS order_events_status_check;
ALTER TABLE public.order_events
    ADD CONSTRAINT order_events_status_check
    CHECK (status IN ('pending','completed','rejected'));

CREATE INDEX IF NOT EXISTS order_events_pending_place_order_user_idx
    ON public.order_events(user_id,created_at)
    WHERE event_type='place_order' AND status='pending';

CREATE OR REPLACE FUNCTION private.apply_financial_event_now_v1(
    p_request_id uuid,
    p_expected_account_version bigint
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO ''
AS $function$
BEGIN
    IF p_request_id IS NULL OR p_expected_account_version IS NULL
       OR p_expected_account_version < 1 THEN
        RAISE EXCEPTION 'Financial apply parameters are invalid';
    END IF;

    UPDATE public.financial_events
    SET status='processing',
        attempts=1,
        max_attempts=10,
        worker_id='supabase-direct',
        locked_at=pg_catalog.now(),
        lease_expires_at=pg_catalog.now()+interval '5 minutes',
        last_attempt_at=pg_catalog.now(),
        last_error=NULL,
        updated_at=pg_catalog.now()
    WHERE request_id=p_request_id AND status IN ('pending','failed');

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event is not available for direct processing';
    END IF;

    RETURN public.engine_apply_financial_event_v1(
        p_request_id,'supabase-direct',p_expected_account_version,NULL
    );
END;
$function$;

REVOKE ALL ON FUNCTION private.apply_financial_event_now_v1(uuid,bigint)
    FROM PUBLIC, anon, authenticated, service_role;

CREATE OR REPLACE FUNCTION public.engine_register_order_intent_v1(p_intent jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO ''
AS $function$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_role text;
    v_size numeric;
    v_event public.order_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
BEGIN
    IF p_intent IS NULL OR pg_catalog.jsonb_typeof(p_intent) <> 'object'
       OR NOT (p_intent ?& ARRAY[
           'request_id','user_id','account_id','operation',
           'symbol','side','order_type','size'
       ])
       OR p_intent->>'operation' <> 'place_order'
       OR pg_catalog.jsonb_typeof(p_intent->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'symbol') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'side') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'order_type') <> 'string'
       OR pg_catalog.jsonb_typeof(p_intent->'size') <> 'string' THEN
        RAISE EXCEPTION 'Order intent payload is invalid';
    END IF;

    v_request_id := (p_intent->>'request_id')::uuid;
    v_user_id := (p_intent->>'user_id')::uuid;
    v_account_id := (p_intent->>'account_id')::uuid;
    v_size := (p_intent->>'size')::numeric;

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR pg_catalog.btrim(p_intent->>'symbol') = ''
       OR p_intent->>'side' NOT IN ('buy','sell')
       OR p_intent->>'order_type' NOT IN ('market','limit','stop')
       OR v_size::text IN ('NaN','Infinity','-Infinity') OR v_size <= 0 THEN
        RAISE EXCEPTION 'Order intent identity or terms are invalid';
    END IF;

    SELECT role INTO v_role
    FROM public.profiles
    WHERE id=v_user_id AND is_active=true;
    IF v_role IS NULL OR v_role NOT IN ('user','admin') THEN
        RAISE EXCEPTION 'Account is not eligible for trading';
    END IF;

    -- Serialize order-intent registration with withdrawal and financial writes.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id=v_account_id AND user_id=v_user_id
    FOR UPDATE;
    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status <> 'active' THEN
        RAISE EXCEPTION 'Trading account is unavailable for order intent';
    END IF;

    SELECT * INTO v_event
    FROM public.order_events
    WHERE request_id=v_request_id
    FOR UPDATE;

    IF FOUND THEN
        IF v_event.user_id <> v_user_id OR v_event.event_type <> 'place_order' THEN
            RAISE EXCEPTION 'Order intent request ID is already used';
        END IF;

        IF v_event.status='pending' AND v_event.payload=p_intent THEN
            RETURN pg_catalog.jsonb_build_object(
                'request_id',v_request_id,'status','pending','idempotent',true
            );
        END IF;

        IF v_event.status='rejected' AND v_event.payload=p_intent THEN
            UPDATE public.order_events
            SET status='pending',attempts=0,last_error=NULL,result='{}'::jsonb,
                updated_at=pg_catalog.now(),completed_at=NULL
            WHERE id=v_event.id;
            RETURN pg_catalog.jsonb_build_object(
                'request_id',v_request_id,'status','pending','idempotent',true
            );
        END IF;

        IF v_event.status='completed'
           AND v_event.payload->>'request_id'=v_request_id::text
           AND v_event.payload->>'user_id'=v_user_id::text
           AND v_event.payload->>'account_id'=v_account_id::text
           AND v_event.payload->>'event_type'='place_order'
           AND v_event.payload->'order'->>'client_request_id'=v_request_id::text
           AND v_event.payload->'order'->>'symbol'=p_intent->>'symbol'
           AND v_event.payload->'order'->>'side'=p_intent->>'side'
           AND v_event.payload->'order'->>'order_type'=p_intent->>'order_type'
           AND (v_event.payload->'order'->>'size')::numeric=v_size
           AND (v_event.payload->'order'->>'pending_price')::numeric
               IS NOT DISTINCT FROM (p_intent->>'pending_price')::numeric
           AND (v_event.payload->'order'->>'stop_loss')::numeric
               IS NOT DISTINCT FROM (p_intent->>'stop_loss')::numeric
           AND (v_event.payload->'order'->>'take_profit')::numeric
               IS NOT DISTINCT FROM (p_intent->>'take_profit')::numeric THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
        END IF;

        RAISE EXCEPTION 'Order intent request ID was reused with different data';
    END IF;

    INSERT INTO public.order_events(
        request_id,user_id,event_type,payload,status,attempts,max_attempts,
        result,created_at,updated_at
    ) VALUES (
        v_request_id,v_user_id,'place_order',p_intent,'pending',0,10,
        '{}'::jsonb,pg_catalog.now(),pg_catalog.now()
    );

    RETURN pg_catalog.jsonb_build_object(
        'request_id',v_request_id,'status','pending','idempotent',false
    );
END;
$function$;

REVOKE ALL ON FUNCTION public.engine_register_order_intent_v1(jsonb)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.engine_register_order_intent_v1(jsonb)
    TO service_role;

CREATE OR REPLACE FUNCTION public.engine_reject_order_intent_v1(
    p_request_id uuid,
    p_user_id uuid,
    p_error text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO ''
AS $function$
DECLARE
    v_event public.order_events%ROWTYPE;
    v_result jsonb;
BEGIN
    IF p_request_id IS NULL OR p_user_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_error,''))) < 1 THEN
        RAISE EXCEPTION 'Order intent rejection parameters are invalid';
    END IF;

    SELECT * INTO v_event
    FROM public.order_events
    WHERE request_id=p_request_id AND user_id=p_user_id
      AND event_type='place_order'
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Order intent does not exist';
    END IF;

    IF v_event.status='completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
    END IF;

    IF v_event.status='rejected' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
    END IF;

    IF v_event.status <> 'pending' THEN
        RAISE EXCEPTION 'Order intent cannot be rejected from its current state';
    END IF;

    v_result := pg_catalog.jsonb_build_object(
        'request_id',p_request_id,'user_id',p_user_id,
        'status','rejected','reason',pg_catalog.left(p_error,1000),
        'idempotent',false
    );

    UPDATE public.order_events
    SET status='rejected',last_error=pg_catalog.left(p_error,1000),
        result=v_result,updated_at=pg_catalog.now(),completed_at=NULL
    WHERE id=v_event.id;

    RETURN v_result;
END;
$function$;

REVOKE ALL ON FUNCTION public.engine_reject_order_intent_v1(uuid,uuid,text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.engine_reject_order_intent_v1(uuid,uuid,text)
    TO service_role;

-- Allow sync_engine_order_result_v1 to consume a previously registered local
-- place_order intent. Exact request/identity/terms matching is mandatory.
DO $order_sync$
DECLARE
    v_definition text;
    v_old text;
    v_new text;
BEGIN
    v_old := $old$
    IF FOUND THEN
        IF v_event.user_id = v_user_id AND v_event.event_type = v_event_type
           AND v_event.order_id = v_order_id AND v_event.payload = p_sync_payload
           AND v_event.status = 'completed' THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different synchronized data';
    END IF;
$old$;
    v_new := $new$
    IF FOUND THEN
        IF v_event.status='completed'
           AND v_event.user_id = v_user_id AND v_event.event_type = v_event_type
           AND v_event.order_id = v_order_id AND v_event.payload = p_sync_payload THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
        ELSIF v_event.status='pending'
           AND v_event.user_id=v_user_id
           AND v_event.event_type='place_order'
           AND v_event.order_id IS NULL
           AND v_event.payload->>'request_id'=v_request_id::text
           AND v_event.payload->>'user_id'=v_user_id::text
           AND v_event.payload->>'account_id'=v_account_id::text
           AND v_event.payload->>'operation'='place_order'
           AND v_event.payload->>'symbol'=v_order.symbol
           AND v_event.payload->>'side'=v_order.side
           AND v_event.payload->>'order_type'=v_order.order_type
           AND (v_event.payload->>'size')::numeric=v_order.size
           AND (v_event.payload->>'pending_price')::numeric IS NOT DISTINCT FROM v_order.pending_price
           AND (v_event.payload->>'stop_loss')::numeric IS NOT DISTINCT FROM v_order.stop_loss
           AND (v_event.payload->>'take_profit')::numeric IS NOT DISTINCT FROM v_order.take_profit
           AND v_order.client_request_id=v_request_id THEN
            NULL;
        ELSE
            RAISE EXCEPTION 'Request ID already used with different synchronized data';
        END IF;
    END IF;
$new$;

    v_definition := pg_catalog.pg_get_functiondef(
        'public.sync_engine_order_result_v1(jsonb)'::regprocedure
    );
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected order-event idempotency definition';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    INSERT INTO public.order_events(
        request_id,user_id,order_id,event_type,payload,status,attempts,max_attempts,
        result,created_at,updated_at,completed_at
    ) VALUES (
        v_request_id,v_user_id,v_order_id,v_event_type,p_sync_payload,'completed',
        1,1,v_result,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
    );
$old$;
    v_new := $new$
    UPDATE public.order_events
    SET order_id=v_order_id,event_type=v_event_type,payload=p_sync_payload,
        status='completed',attempts=1,max_attempts=1,result=v_result,
        updated_at=pg_catalog.now(),completed_at=pg_catalog.now(),last_error=NULL
    WHERE request_id=v_request_id AND user_id=v_user_id
      AND event_type='place_order' AND status='pending' AND order_id IS NULL;

    IF NOT FOUND THEN
        INSERT INTO public.order_events(
            request_id,user_id,order_id,event_type,payload,status,attempts,max_attempts,
            result,created_at,updated_at,completed_at
        ) VALUES (
            v_request_id,v_user_id,v_order_id,v_event_type,p_sync_payload,'completed',
            1,1,v_result,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
        );
    END IF;
$new$;

    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected order-event completion insert';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);
    EXECUTE v_definition;
END;
$order_sync$;

-- A withdrawal cannot pass an order intent that has been durably registered
-- by the Engine but has not yet been synchronized to the public orders table.
DO $financial$
DECLARE
    v_definition text;
    v_old text;
    v_new text;
BEGIN
    -- Admin transaction review: idempotency, Account -> Transaction lock,
    -- pending local order guard, then synchronous Supabase application.
    v_definition := pg_catalog.pg_get_functiondef(
        'private.admin_review_transaction_v1(uuid,text,uuid,text)'::regprocedure
    );

    v_old := $old$
    v_payload jsonb;
$old$;
    v_new := $new$
    v_payload jsonb;
    v_apply_result jsonb;
    v_existing_event public.financial_events%ROWTYPE;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected admin review variable declarations';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    -- Lock order is Account -> Transaction -> Financial Event.
    SELECT * INTO v_tx FROM public.transactions
    WHERE id=p_transaction_id;
    IF NOT FOUND OR v_tx.status <> 'pending' THEN
        RAISE EXCEPTION 'Transaction is not awaiting review';
    END IF;

    IF v_tx.type='withdraw' THEN
        SELECT * INTO v_account FROM public.trading_accounts
        WHERE user_id=v_tx.user_id FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Withdrawal trading account is unavailable';
        END IF;
    END IF;

    SELECT * INTO v_tx FROM public.transactions
    WHERE id=p_transaction_id FOR UPDATE;
    IF NOT FOUND OR v_tx.status <> 'pending' THEN
        RAISE EXCEPTION 'Transaction is not awaiting review';
    END IF;
$old$;
    v_new := $new$
    -- An exact replay returns the committed Supabase result.
    SELECT * INTO v_existing_event FROM public.financial_events
    WHERE request_id=p_request_id;
    IF FOUND THEN
        IF v_existing_event.status='completed'
           AND v_existing_event.transaction_id=p_transaction_id
           AND v_existing_event.requested_by=v_admin_id
           AND v_existing_event.payload->>'decision'=p_decision
           AND v_existing_event.payload->>'admin_note' IS NOT DISTINCT FROM p_admin_note THEN
            RETURN v_existing_event.result || pg_catalog.jsonb_build_object('status','completed','idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different transaction review data';
    END IF;

    -- Lock order is Account -> Transaction -> Financial Event.
    SELECT * INTO v_tx FROM public.transactions
    WHERE id=p_transaction_id;
    IF NOT FOUND OR v_tx.status <> 'pending' THEN
        RAISE EXCEPTION 'Transaction is not awaiting review';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_tx.user_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Transaction trading account is unavailable';
    END IF;

    SELECT * INTO v_tx FROM public.transactions
    WHERE id=p_transaction_id FOR UPDATE;
    IF NOT FOUND OR v_tx.status <> 'pending' THEN
        RAISE EXCEPTION 'Transaction is not awaiting review';
    END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected admin review account/transaction lock block';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    IF v_tx.type='withdraw' AND p_decision='reject' AND EXISTS (
        SELECT 1 FROM public.orders
        WHERE account_id=v_account.id AND user_id=v_tx.user_id
          AND status IN ('open','pending')
    ) THEN
        RAISE EXCEPTION 'A withdrawal can be rejected only when the account has no open positions or pending orders.';
    END IF;
$old$;
    v_new := $new$
    IF v_tx.type='withdraw' AND p_decision='reject' AND EXISTS (
        SELECT 1 FROM public.orders
        WHERE account_id=v_account.id AND user_id=v_tx.user_id
          AND status IN ('open','pending')
    ) THEN
        RAISE EXCEPTION 'A withdrawal can be rejected only when the account has no open positions or pending orders.';
    END IF;
    IF v_tx.type='withdraw' AND p_decision='reject' AND EXISTS (
        SELECT 1 FROM public.order_events
        WHERE user_id=v_tx.user_id AND event_type='place_order' AND status='pending'
    ) THEN
        RAISE EXCEPTION 'A pending order request must finish before withdrawal rejection';
    END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected admin review withdrawal order guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    IF v_tx.type='withdraw' AND v_tx.applied_at IS NULL THEN
        RAISE EXCEPTION 'Withdrawal must be processed by Engine before admin review';
    END IF;
$old$;
    v_new := $new$
    IF v_tx.type='withdraw' AND v_tx.applied_at IS NULL THEN
        RAISE EXCEPTION 'Withdrawal debit must be applied before admin review';
    END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected admin review withdrawal-applied guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    INSERT INTO public.financial_events(
        request_id,user_id,transaction_id,event_type,payload,status,
        attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,v_tx.user_id,v_tx.id,v_event_type,v_payload,
        'pending',0,10,v_admin_id
    );

    RETURN jsonb_build_object(
        'transaction_id',v_tx.id,'request_id',p_request_id,
        'event_type',v_event_type,'status','queued_for_engine'
    );
$old$;
    v_new := $new$
    INSERT INTO public.financial_events(
        request_id,user_id,transaction_id,event_type,payload,status,
        attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,v_tx.user_id,v_tx.id,v_event_type,v_payload,
        'pending',0,10,v_admin_id
    );

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN v_apply_result || pg_catalog.jsonb_build_object('status','completed');
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected admin review financial enqueue block';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);
    EXECUTE v_definition;

    -- Admin balance adjustment: lock the account and apply synchronously.
    v_definition := pg_catalog.pg_get_functiondef(
        'private.admin_enqueue_balance_adjustment_v1(uuid,numeric,text,uuid)'::regprocedure
    );

    v_old := $old$
    v_admin_role text;
$old$;
    v_new := $new$
    v_admin_role text;
    v_account public.trading_accounts%ROWTYPE;
    v_existing_event public.financial_events%ROWTYPE;
    v_apply_result jsonb;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected balance adjustment variable declarations';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    IF NOT EXISTS (SELECT 1 FROM public.trading_accounts WHERE user_id=p_user_id) THEN
        RAISE EXCEPTION 'Trading account does not exist';
    END IF;

    INSERT INTO public.financial_events(
        request_id,user_id,event_type,payload,status,attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,p_user_id,'balance_adjustment',
        jsonb_build_object('delta',p_delta,'reason',pg_catalog.btrim(p_reason)),
        'pending',0,10,v_admin_id
    );

    RETURN jsonb_build_object(
        'request_id',p_request_id,'user_id',p_user_id,
        'event_type','balance_adjustment','status','queued_for_engine'
    );
$old$;
    v_new := $new$
    SELECT * INTO v_existing_event FROM public.financial_events
    WHERE request_id=p_request_id;
    IF FOUND THEN
        IF v_existing_event.status='completed'
           AND v_existing_event.user_id=p_user_id
           AND v_existing_event.event_type='balance_adjustment'
           AND v_existing_event.requested_by=v_admin_id
           AND v_existing_event.payload=jsonb_build_object(
               'delta',p_delta,'reason',pg_catalog.btrim(p_reason)
           ) THEN
            RETURN v_existing_event.result || pg_catalog.jsonb_build_object('status','completed','idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different balance adjustment data';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=p_user_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Trading account does not exist';
    END IF;

    INSERT INTO public.financial_events(
        request_id,user_id,event_type,payload,status,attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,p_user_id,'balance_adjustment',
        jsonb_build_object('delta',p_delta,'reason',pg_catalog.btrim(p_reason)),
        'pending',0,10,v_admin_id
    );

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN v_apply_result || pg_catalog.jsonb_build_object('status','completed');
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected balance adjustment enqueue block';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);
    EXECUTE v_definition;

    -- Admin retries of legacy failed events are also applied in Supabase.
    v_definition := pg_catalog.pg_get_functiondef(
        'private.admin_retry_failed_financial_event_v1(uuid)'::regprocedure
    );

    v_old := $old$
    v_account public.trading_accounts%ROWTYPE;
$old$;
    v_new := $new$
    v_account public.trading_accounts%ROWTYPE;
    v_apply_result jsonb;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected retry variable declarations';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    IF NOT FOUND OR v_event.status <> 'failed' THEN
        RAISE EXCEPTION 'Only failed financial events can be retried';
    END IF;
$old$;
    v_new := $new$
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event does not exist';
    END IF;
    IF v_event.status='completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('status','completed','idempotent',true);
    END IF;
    IF v_event.status <> 'failed' THEN
        RAISE EXCEPTION 'Only failed financial events can be retried';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_event.user_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial trading account is unavailable';
    END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected failed-event retry status guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
        SELECT * INTO v_account FROM public.trading_accounts
        WHERE user_id=v_tx.user_id FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Withdrawal trading account is unavailable';
        END IF;
$old$;
    v_new := $new$
        IF v_tx.user_id <> v_event.user_id THEN
            RAISE EXCEPTION 'Withdrawal transaction identity is invalid';
        END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected retry withdrawal account lock';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    IF v_event.event_type='withdrawal_rejection' THEN
$old$;
    v_new := $new$
    IF v_event.event_type IN ('withdrawal_request','withdrawal_rejection') THEN
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected retry withdrawal event-type guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
        IF NOT FOUND OR v_tx.type <> 'withdraw' OR v_tx.status <> 'pending' OR v_tx.applied_at IS NULL THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;
$old$;
    v_new := $new$
        IF NOT FOUND OR v_tx.type <> 'withdraw' OR v_tx.status <> 'pending' THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting processing';
        END IF;
        IF v_event.event_type='withdrawal_rejection'
           AND (v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;
        IF v_event.event_type='withdrawal_request'
           AND (v_tx.applied_at IS NOT NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal request has already been applied';
        END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected retry withdrawal transaction state guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
        IF NOT FOUND OR v_tx.status <> 'pending' OR v_tx.applied_at IS NULL THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;
$old$;
    v_new := $new$
        IF NOT FOUND OR v_tx.status <> 'pending' THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting processing';
        END IF;
        IF v_event.event_type='withdrawal_rejection'
           AND (v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;
        IF v_event.event_type='withdrawal_request'
           AND (v_tx.applied_at IS NOT NULL OR v_tx.refunded_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Withdrawal request has already been applied';
        END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected retry locked withdrawal state guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
        IF EXISTS (
            SELECT 1 FROM public.orders
            WHERE account_id=v_account.id AND user_id=v_tx.user_id
              AND status IN ('open','pending')
        ) THEN
            RAISE EXCEPTION 'A withdrawal can be rejected only when the account has no open positions or pending orders.';
        END IF;
$old$;
    v_new := $new$
        IF EXISTS (
            SELECT 1 FROM public.orders
            WHERE account_id=v_account.id AND user_id=v_tx.user_id
              AND status IN ('open','pending')
        ) THEN
            RAISE EXCEPTION 'A withdrawal can be processed only when the account has no open positions or pending orders.';
        END IF;
        IF EXISTS (
            SELECT 1 FROM public.order_events
            WHERE user_id=v_tx.user_id AND event_type='place_order' AND status='pending'
        ) THEN
            RAISE EXCEPTION 'A pending order request must finish before withdrawal processing';
        END IF;
        IF v_event.event_type='withdrawal_request'
           AND (
               v_account.used_margin <> 0
               OR v_account.pending_margin <> 0
               OR v_account.floating_pnl <> 0
               OR v_tx.amount > v_account.balance
           ) THEN
            RAISE EXCEPTION 'Withdrawal request no longer meets balance and flat-account requirements';
        END IF;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected retry withdrawal order guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    UPDATE public.financial_events SET
        status='pending',
        attempts=0,
        worker_id=NULL,
        locked_at=NULL,
        lease_expires_at=NULL,
        last_error=NULL,
        next_attempt_at=pg_catalog.now(),
        created_at=CASE
            WHEN v_event.event_type='withdrawal_rejection' THEN pg_catalog.now()
            ELSE created_at
        END,
        updated_at=pg_catalog.now()
    WHERE id=v_event.id;

    RETURN jsonb_build_object(
        'request_id',p_request_id,
        'status','pending',
        'retried_by',v_admin_id
    );
$old$;
    v_new := $new$
    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN v_apply_result || pg_catalog.jsonb_build_object(
        'status','completed','retried_by',v_admin_id,'idempotent',false
    );
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected failed-event retry enqueue block';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);
    EXECUTE v_definition;

    -- Withdrawal requests are debited synchronously by Supabase.
    v_definition := pg_catalog.pg_get_functiondef(
        'private.request_withdrawal_v1(uuid,numeric,text,text)'::regprocedure
    );

    v_old := $old$
    v_existing public.transactions%ROWTYPE;
$old$;
    v_new := $new$
    v_existing public.transactions%ROWTYPE;
    v_apply_result jsonb;
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected withdrawal variable declarations';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    -- The account row lock serializes this check with Engine order-sync RPCs.
    IF EXISTS (
        SELECT 1 FROM public.orders
        WHERE account_id=v_account.id AND user_id=v_user_id
          AND status IN ('open','pending')
    ) THEN
$old$;
    v_new := $new$
    -- The account row lock serializes this check with order-intent registration
    -- and Engine order synchronization.
    IF EXISTS (
        SELECT 1 FROM public.order_events
        WHERE user_id=v_user_id AND event_type='place_order' AND status='pending'
    ) THEN
        RAISE EXCEPTION 'A pending order request must finish before submitting a withdrawal request';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.orders
        WHERE account_id=v_account.id AND user_id=v_user_id
          AND status IN ('open','pending')
    ) THEN
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected withdrawal order guard';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := $old$
    INSERT INTO public.financial_events(
        request_id,user_id,transaction_id,event_type,payload,status,
        attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,v_user_id,v_transaction_id,'withdrawal_request',
        jsonb_build_object(
            'amount',p_amount,'network',p_network,
            'destination_address',pg_catalog.btrim(p_destination_address)
        ),
        'pending',0,10,v_user_id
    );

    RETURN jsonb_build_object(
        'transaction_id',v_transaction_id,'request_id',p_request_id,
        'status','pending','engine_processing_required',true,'idempotent',false
    );
$old$;
    v_new := $new$
    INSERT INTO public.financial_events(
        request_id,user_id,transaction_id,event_type,payload,status,
        attempts,max_attempts,requested_by
    ) VALUES (
        p_request_id,v_user_id,v_transaction_id,'withdrawal_request',
        jsonb_build_object(
            'amount',p_amount,'network',p_network,
            'destination_address',pg_catalog.btrim(p_destination_address)
        ),
        'pending',0,10,v_user_id
    );

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN pg_catalog.jsonb_build_object(
        'transaction_id',v_transaction_id,
        'request_id',p_request_id,
        'status',CASE WHEN v_apply_result->>'outcome'='rejected' THEN 'rejected' ELSE 'pending' END,
        'engine_processing_required',false,
        'outcome',v_apply_result->>'outcome',
        'reason',v_apply_result->>'reason',
        'account_version',v_apply_result->'account_version',
        'account_snapshot',v_apply_result->'account_snapshot',
        'idempotent',false
    );
$new$;
    IF pg_catalog.strpos(v_definition,v_old)=0 THEN
        RAISE EXCEPTION 'Unexpected withdrawal financial enqueue block';
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);
    EXECUTE v_definition;
END;
$financial$;
