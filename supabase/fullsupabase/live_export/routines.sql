-- private.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid)
CREATE OR REPLACE FUNCTION private.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_admin_id uuid := auth.uid();
    v_admin_role text;
    v_account public.trading_accounts%ROWTYPE;
    v_existing_event public.financial_events%ROWTYPE;
    v_apply_result jsonb;
BEGIN
    IF v_admin_id IS NULL OR p_user_id IS NULL OR p_request_id IS NULL
       OR p_delta IS NULL OR p_delta::text IN ('NaN','Infinity','-Infinity')
       OR p_delta=0
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_reason,''))) < 3 THEN
        RAISE EXCEPTION 'Balance adjustment parameters are invalid';
    END IF;

    SELECT role INTO v_admin_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_admin_role IS NULL OR v_admin_role <> 'admin' THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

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
END;
$function$
;

-- private.admin_retry_failed_financial_event_v1(p_request_id uuid)
CREATE OR REPLACE FUNCTION private.admin_retry_failed_financial_event_v1(p_request_id uuid)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_admin_id uuid := auth.uid();
    v_role text;
    v_event public.financial_events%ROWTYPE;
    v_tx public.transactions%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_apply_result jsonb;
BEGIN
    IF v_admin_id IS NULL OR p_request_id IS NULL THEN
        RAISE EXCEPTION 'Admin retry parameters are invalid';
    END IF;

    SELECT role INTO v_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_role IS NULL OR v_role <> 'admin' THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

    -- For withdrawal rejection retries, preserve the same Account -> Transaction
    -- -> Event lock order as admin review and Engine completion.
    SELECT * INTO v_event FROM public.financial_events
    WHERE request_id=p_request_id;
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

    IF v_event.event_type IN ('withdrawal_request','withdrawal_rejection') THEN
        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id;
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

        IF v_tx.user_id <> v_event.user_id THEN
            RAISE EXCEPTION 'Withdrawal transaction identity is invalid';
        END IF;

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

        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id FOR UPDATE;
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
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE id=v_event.id FOR UPDATE;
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

    v_apply_result := private.apply_financial_event_now_v1(
        p_request_id,v_account.account_version
    );

    RETURN v_apply_result || pg_catalog.jsonb_build_object(
        'status','completed','retried_by',v_admin_id,'idempotent',false
    );
END;
$function$
;

-- private.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text)
CREATE OR REPLACE FUNCTION private.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_admin_id uuid := auth.uid();
    v_admin_role text;
    v_tx public.transactions%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_event_type text;
    v_payload jsonb;
    v_apply_result jsonb;
    v_existing_event public.financial_events%ROWTYPE;
BEGIN
    IF v_admin_id IS NULL OR p_transaction_id IS NULL OR p_request_id IS NULL
       OR p_decision IS NULL OR p_decision NOT IN ('approve','reject') THEN
        RAISE EXCEPTION 'Admin review parameters are invalid';
    END IF;

    SELECT role INTO v_admin_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_admin_role IS NULL OR v_admin_role <> 'admin' THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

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

    IF v_tx.type='withdraw' AND v_tx.applied_at IS NULL THEN
        RAISE EXCEPTION 'Withdrawal debit must be applied before admin review';
    END IF;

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

    IF v_tx.type='deposit' THEN
        v_event_type := CASE WHEN p_decision='approve'
            THEN 'deposit_approval' ELSE 'deposit_rejection' END;
    ELSE
        v_event_type := CASE WHEN p_decision='approve'
            THEN 'withdrawal_approval' ELSE 'withdrawal_rejection' END;
    END IF;

    v_payload := jsonb_build_object(
        'amount',v_tx.amount,'decision',p_decision,
        'admin_note',p_admin_note,'transaction_type',v_tx.type
    );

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
END;
$function$
;

-- private.apply_financial_event_now_v1(p_request_id uuid, p_expected_account_version bigint)
CREATE OR REPLACE FUNCTION private.apply_financial_event_now_v1(p_request_id uuid, p_expected_account_version bigint)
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
$function$
;

-- private.is_active_management_viewer_v1()
CREATE OR REPLACE FUNCTION private.is_active_management_viewer_v1()
 RETURNS boolean
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO ''
 SET row_security TO 'off'
AS $function$
  SELECT EXISTS (
    SELECT 1
    FROM public.profiles AS p
    WHERE p.id = auth.uid()
      AND p.is_active = true
      AND p.role IN ('admin', 'deputy')
  );
$function$
;

-- private.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text)
CREATE OR REPLACE FUNCTION private.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_user_id uuid := auth.uid();
    v_profile public.profiles%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_wallet public.wallets%ROWTYPE;
    v_transaction_id uuid := gen_random_uuid();
    v_existing public.transactions%ROWTYPE;
BEGIN
    IF v_user_id IS NULL OR p_request_id IS NULL OR p_amount IS NULL
       OR p_amount::text IN ('NaN','Infinity','-Infinity')
       OR p_amount <= 0 OR p_wallet_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_transaction_hash,''))) < 8 THEN
        RAISE EXCEPTION 'Deposit request parameters are invalid';
    END IF;

    SELECT * INTO v_profile FROM public.profiles WHERE id=v_user_id;
    IF NOT FOUND OR NOT v_profile.is_active THEN
        RAISE EXCEPTION 'User profile is unavailable';
    END IF;
    IF v_profile.role = 'deputy' THEN
        RAISE EXCEPTION 'Deputy role is read-only';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts WHERE user_id=v_user_id;
    IF NOT FOUND OR NOT v_account.is_active THEN
        RAISE EXCEPTION 'Trading account is unavailable';
    END IF;

    SELECT * INTO v_existing FROM public.transactions
    WHERE balance_request_id=p_request_id;
    IF FOUND THEN
        IF v_existing.user_id=v_user_id AND v_existing.type='deposit'
           AND v_existing.amount=p_amount AND v_existing.wallet_id=p_wallet_id
           AND v_existing.transaction_hash=pg_catalog.btrim(p_transaction_hash) THEN
            RETURN jsonb_build_object('transaction_id',v_existing.id,'status',v_existing.status,'idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different deposit data';
    END IF;

    SELECT * INTO v_wallet FROM public.wallets
    WHERE id=p_wallet_id AND is_active=true;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Deposit wallet is unavailable';
    END IF;

    INSERT INTO public.transactions(
        id,user_id,user_email,type,amount,balance_at_request,currency,network,
        status,description,transaction_hash,deposit_wallet_address,
        balance_request_id,wallet_id
    ) VALUES (
        v_transaction_id,v_user_id,COALESCE(v_profile.email,''),
        'deposit',p_amount,v_account.balance,'USDT',v_wallet.network,
        'pending','Deposit request',pg_catalog.btrim(p_transaction_hash),
        v_wallet.wallet_address,p_request_id,v_wallet.id
    );

    RETURN jsonb_build_object(
        'transaction_id',v_transaction_id,'request_id',p_request_id,
        'status','pending','idempotent',false
    );
END;
$function$
;

-- private.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text)
CREATE OR REPLACE FUNCTION private.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_user_id uuid := auth.uid();
    v_profile public.profiles%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_transaction_id uuid := gen_random_uuid();
    v_existing public.transactions%ROWTYPE;
    v_apply_result jsonb;
BEGIN
    IF v_user_id IS NULL OR p_request_id IS NULL OR p_amount IS NULL
       OR p_amount::text IN ('NaN','Infinity','-Infinity')
       OR p_amount <= 0 OR p_network IS NULL
       OR p_network NOT IN ('TRC20','BEP20')
       OR pg_catalog.length(pg_catalog.btrim(COALESCE(p_destination_address,''))) < 8 THEN
        RAISE EXCEPTION 'Withdrawal request parameters are invalid';
    END IF;

    SELECT * INTO v_profile FROM public.profiles WHERE id=v_user_id;
    IF NOT FOUND OR NOT v_profile.is_active THEN
        RAISE EXCEPTION 'User profile is unavailable';
    END IF;
    IF v_profile.role = 'deputy' THEN
        RAISE EXCEPTION 'Deputy role is read-only';
    END IF;

    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_user_id FOR UPDATE;
    IF NOT FOUND OR NOT v_account.is_active THEN
        RAISE EXCEPTION 'Trading account is unavailable for withdrawal';
    END IF;

    -- Idempotency is checked before current-balance validation because the
    -- original request may already have been applied by the Engine.
    SELECT * INTO v_existing FROM public.transactions
    WHERE balance_request_id=p_request_id;
    IF FOUND THEN
        IF v_existing.user_id=v_user_id AND v_existing.type='withdraw'
           AND v_existing.amount=p_amount AND v_existing.network=p_network
           AND v_existing.destination_address=pg_catalog.btrim(p_destination_address) THEN
            RETURN jsonb_build_object('transaction_id',v_existing.id,'status',v_existing.status,'idempotent',true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different withdrawal data';
    END IF;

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
        RAISE EXCEPTION 'Close all open positions and pending orders before submitting a withdrawal request.';
    END IF;
    IF v_account.used_margin <> 0 OR v_account.pending_margin <> 0
       OR v_account.floating_pnl <> 0 THEN
        RAISE EXCEPTION 'A withdrawal request requires an account with no open positions or pending orders.';
    END IF;

    IF p_amount > v_account.balance THEN
        RAISE EXCEPTION 'Withdrawal amount exceeds current account balance';
    END IF;

    INSERT INTO public.transactions(
        id,user_id,user_email,type,amount,balance_at_request,currency,network,
        status,description,destination_address,balance_request_id
    ) VALUES (
        v_transaction_id,v_user_id,COALESCE(v_profile.email,''),
        'withdraw',p_amount,v_account.balance,'USDT',p_network,
        'pending','Withdrawal request',pg_catalog.btrim(p_destination_address),p_request_id
    );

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
END;
$function$
;

-- public.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid)
CREATE OR REPLACE FUNCTION public.admin_enqueue_balance_adjustment_v1(p_user_id uuid, p_delta numeric, p_reason text, p_request_id uuid)
 RETURNS jsonb
 LANGUAGE sql
 SET search_path TO ''
AS $function$
    SELECT private.admin_enqueue_balance_adjustment_v1($1,$2,$3,$4);
$function$
;

-- public.admin_retry_failed_financial_event_v1(p_request_id uuid)
CREATE OR REPLACE FUNCTION public.admin_retry_failed_financial_event_v1(p_request_id uuid)
 RETURNS jsonb
 LANGUAGE sql
 SET search_path TO ''
AS $function$
    SELECT private.admin_retry_failed_financial_event_v1($1);
$function$
;

-- public.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text)
CREATE OR REPLACE FUNCTION public.admin_review_transaction_v1(p_transaction_id uuid, p_decision text, p_request_id uuid, p_admin_note text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE sql
 SET search_path TO ''
AS $function$
    SELECT private.admin_review_transaction_v1($1,$2,$3,$4);
$function$
;

-- public.engine_apply_financial_event_v1(p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text)
CREATE OR REPLACE FUNCTION public.engine_apply_financial_event_v1(p_request_id uuid, p_worker_id text, p_expected_account_version bigint, p_reject_reason text DEFAULT NULL::text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_event public.financial_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_tx public.transactions%ROWTYPE;
    v_amount numeric(24,8) := 0;
    v_delta numeric(24,8) := 0;
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_free_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_account_version bigint;
    v_balance_changed boolean := false;
    v_outcome text := 'applied';
    v_reason text;
    v_snapshot jsonb;
    v_result jsonb;
BEGIN
    IF p_request_id IS NULL
       OR p_worker_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR pg_catalog.length(p_worker_id) > 128
       OR p_expected_account_version IS NULL
       OR p_expected_account_version < 1 THEN
        RAISE EXCEPTION 'Financial apply parameters are invalid';
    END IF;

    SELECT * INTO v_event
    FROM public.financial_events
    WHERE request_id = p_request_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event does not exist';
    END IF;

    -- A response may be lost after commit. Replay the durable result exactly.
    IF v_event.status = 'completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
    END IF;

    -- Global lock order: Account -> Transaction -> Financial Event.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE user_id = v_event.user_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial trading account does not exist';
    END IF;

    IF v_account.account_version <> p_expected_account_version THEN
        RAISE EXCEPTION 'Financial account version conflict';
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        SELECT * INTO v_tx
        FROM public.transactions
        WHERE id = v_event.transaction_id
          AND user_id = v_event.user_id
        FOR UPDATE;

        IF NOT FOUND THEN
            RAISE EXCEPTION 'Financial transaction does not exist';
        END IF;
    END IF;

    SELECT * INTO v_event
    FROM public.financial_events
    WHERE id = v_event.id
    FOR UPDATE;

    IF v_event.status <> 'processing'
       OR v_event.worker_id IS DISTINCT FROM p_worker_id
       OR v_event.lease_expires_at IS NULL
       OR v_event.lease_expires_at <= pg_catalog.now() THEN
        RAISE EXCEPTION 'Financial event lease is invalid or expired';
    END IF;

    v_amount := COALESCE((v_event.payload ->> 'amount')::numeric, 0);
    v_delta := COALESCE((v_event.payload ->> 'delta')::numeric, 0);

    IF v_amount::text IN ('NaN', 'Infinity', '-Infinity')
       OR v_delta::text IN ('NaN', 'Infinity', '-Infinity') THEN
        RAISE EXCEPTION 'Financial event amount is invalid';
    END IF;

    IF v_event.event_type IN (
        'deposit_approval', 'deposit_rejection',
        'withdrawal_approval', 'withdrawal_rejection', 'balance_adjustment'
    ) AND NOT EXISTS (
        SELECT 1 FROM public.profiles
        WHERE id = v_event.requested_by
          AND is_active = true
          AND role = 'admin'
    ) THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

    IF v_event.event_type = 'withdrawal_request'
       AND v_event.requested_by IS DISTINCT FROM v_event.user_id THEN
        RAISE EXCEPTION 'Withdrawal requester identity is invalid';
    END IF;

    v_balance := v_account.balance;

    CASE v_event.event_type
      WHEN 'deposit_approval' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'deposit'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'deposit'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'approve'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Deposit approval state is invalid';
        END IF;
        v_balance := v_account.balance + v_tx.amount;
        v_balance_changed := true;

      WHEN 'deposit_rejection' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'deposit'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'deposit'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'reject'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Deposit rejection state is invalid';
        END IF;

      WHEN 'withdrawal_request' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'withdraw'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'network' IS DISTINCT FROM v_tx.network
           OR v_event.payload ->> 'destination_address' IS DISTINCT FROM v_tx.destination_address
           OR v_amount <= 0 THEN
            RAISE EXCEPTION 'Withdrawal request state is invalid';
        END IF;

        IF p_reject_reason IS NOT NULL
           AND p_reject_reason <> 'withdrawal_active_orders' THEN
            RAISE EXCEPTION 'Withdrawal rejection reason is invalid';
        END IF;

        IF p_reject_reason IS NOT NULL THEN
            v_outcome := 'rejected';
            v_reason := p_reject_reason;
        ELSIF v_amount > v_account.balance THEN
            v_outcome := 'rejected';
            v_reason := 'insufficient_balance';
        ELSE
            -- The authenticated request RPC already checked persisted orders
            -- under this account lock. The Engine additionally checks local-first
            -- order intents accepted before the request. Later orders are allowed.
            v_balance := v_account.balance - v_tx.amount;
            v_balance_changed := true;
        END IF;

      WHEN 'withdrawal_approval' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'withdraw'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'withdraw'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'approve'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Withdrawal approval state is invalid';
        END IF;
        -- Approval is status-only: no second debit and no account-version bump.

      WHEN 'withdrawal_rejection' THEN
        IF v_event.transaction_id IS NULL
           OR v_tx.type IS DISTINCT FROM 'withdraw'
           OR v_tx.status IS DISTINCT FROM 'pending'
           OR v_tx.applied_at IS NULL OR v_tx.refunded_at IS NOT NULL
           OR v_tx.amount IS DISTINCT FROM v_amount
           OR v_event.payload ->> 'transaction_type' IS DISTINCT FROM 'withdraw'
           OR v_event.payload ->> 'decision' IS DISTINCT FROM 'reject'
           OR v_amount <= 0 OR p_reject_reason IS NOT NULL THEN
            RAISE EXCEPTION 'Withdrawal rejection state is invalid';
        END IF;
        v_balance := v_account.balance + v_amount;
        v_balance_changed := true;

      WHEN 'balance_adjustment' THEN
        IF v_event.transaction_id IS NOT NULL OR v_delta = 0
           OR p_reject_reason IS NOT NULL
           OR v_event.requested_by IS NULL
           OR pg_catalog.length(pg_catalog.btrim(COALESCE(v_event.payload ->> 'reason', ''))) < 3 THEN
            RAISE EXCEPTION 'Balance adjustment event is invalid';
        END IF;

        IF NOT EXISTS (
            SELECT 1 FROM public.profiles
            WHERE id = v_event.requested_by
              AND is_active = true
              AND role = 'admin'
        ) THEN
            RAISE EXCEPTION 'Active admin role is required';
        END IF;

        v_balance := v_account.balance + v_delta;
        v_balance_changed := true;

      ELSE
        RAISE EXCEPTION 'Unsupported financial event type';
    END CASE;

    IF v_balance < 0 THEN
        RAISE EXCEPTION 'Negative balance is permitted only through account liquidation';
    END IF;

    IF v_balance_changed THEN
        v_equity := v_balance + v_account.floating_pnl;
        v_free_margin := v_equity - v_account.used_margin - v_account.pending_margin;

        IF v_account.used_margin = 0 THEN
            v_margin_level := NULL;
        ELSE
            v_margin_level := pg_catalog.round(
                v_equity / v_account.used_margin * 100, 8
            );
        END IF;

        UPDATE public.trading_accounts
        SET balance = v_balance,
            equity = v_equity,
            floating_pnl = v_account.floating_pnl,
            used_margin = v_account.used_margin,
            free_margin = v_free_margin,
            pending_margin = v_account.pending_margin,
            margin_level = v_margin_level,
            account_version = account_version + 1,
            updated_at = pg_catalog.now()
        WHERE id = v_account.id
        RETURNING account_version INTO v_account_version;

        INSERT INTO public.balance_history(
            user_id, account_id, old_balance, new_balance,
            changed_by, reason, order_id, request_id
        ) VALUES (
            v_account.user_id, v_account.id, v_account.balance, v_balance,
            v_event.requested_by,
            'supabase_financial_' || v_event.event_type,
            NULL, p_request_id
        );
    ELSE
        v_equity := v_account.equity;
        v_free_margin := v_account.free_margin;
        v_margin_level := v_account.margin_level;
        v_account_version := v_account.account_version;
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        CASE v_event.event_type
          WHEN 'deposit_approval' THEN
            UPDATE public.transactions
            SET status = 'completed',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                applied_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;

          WHEN 'deposit_rejection' THEN
            UPDATE public.transactions
            SET status = 'rejected',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;

          WHEN 'withdrawal_request' THEN
            IF v_outcome = 'applied' THEN
                UPDATE public.transactions
                SET applied_at = pg_catalog.now(),
                    updated_at = pg_catalog.now()
                WHERE id = v_tx.id;
            ELSE
                UPDATE public.transactions
                SET status = 'rejected',
                    admin_note = CASE
                        WHEN v_reason = 'withdrawal_active_orders'
                        THEN 'Close all open positions and pending orders before submitting a withdrawal request.'
                        ELSE 'Withdrawal amount exceeds current account balance.'
                    END,
                    updated_at = pg_catalog.now()
                WHERE id = v_tx.id;
            END IF;

          WHEN 'withdrawal_approval' THEN
            UPDATE public.transactions
            SET status = 'completed',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;

          WHEN 'withdrawal_rejection' THEN
            UPDATE public.transactions
            SET status = 'rejected',
                reviewed_by = v_event.requested_by,
                reviewed_at = pg_catalog.now(),
                refunded_at = pg_catalog.now(),
                admin_note = v_event.payload ->> 'admin_note',
                updated_at = pg_catalog.now()
            WHERE id = v_tx.id;
        END CASE;
    END IF;

    v_snapshot := pg_catalog.jsonb_build_object(
        'balance', v_balance,
        'equity', v_equity,
        'floating_pnl', v_account.floating_pnl,
        'used_margin', v_account.used_margin,
        'free_margin', v_free_margin,
        'pending_margin', v_account.pending_margin,
        'margin_level', v_margin_level,
        'withdrawal_review_pending', false
    );

    v_result := pg_catalog.jsonb_build_object(
        'request_id', p_request_id,
        'event_type', v_event.event_type,
        'transaction_id', v_event.transaction_id,
        'account_version', v_account_version,
        'account_snapshot', v_snapshot,
        'outcome', v_outcome,
        'reason', v_reason,
        'idempotent', false
    );

    UPDATE public.financial_events
    SET status = 'completed',
        result = v_result,
        worker_id = NULL,
        locked_at = NULL,
        lease_expires_at = NULL,
        last_error = NULL,
        completed_at = pg_catalog.now(),
        updated_at = pg_catalog.now()
    WHERE id = v_event.id;

    RETURN v_result;
END;
$function$
;

-- public.engine_bootstrap_account_v1(p_user_id uuid)
CREATE OR REPLACE FUNCTION public.engine_bootstrap_account_v1(p_user_id uuid)
 RETURNS jsonb
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO ''
AS $function$
WITH profile_row AS (
    SELECT p.id, p.email, p.role, p.is_active
    FROM public.profiles AS p
    WHERE p.id = p_user_id
),
account_row AS (
    SELECT
        a.id, a.user_id, a.balance, a.equity, a.floating_pnl,
        a.used_margin, a.free_margin, a.pending_margin, a.margin_level,
        a.leverage, a.account_version, a.liquidation_status,
        a.liquidated_at, a.liquidation_id, a.is_active, a.updated_at
    FROM public.trading_accounts AS a
    WHERE a.user_id = p_user_id
),
active_orders AS (
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'id', o.id,
                'account_id', o.account_id,
                'user_id', o.user_id,
                'symbol', o.symbol,
                'side', o.side,
                'order_type', o.order_type,
                'size', o.size,
                'status', o.status,
                'pending_price', o.pending_price,
                'entry_price', o.entry_price,
                'exit_price', o.exit_price,
                'take_profit', o.take_profit,
                'stop_loss', o.stop_loss,
                'leverage', o.leverage,
                'margin', o.margin,
                'commission', o.commission,
                'pnl', o.pnl,
                'close_reason', o.close_reason,
                'cancel_reason', o.cancel_reason,
                'reject_reason', o.reject_reason,
                'client_request_id', o.client_request_id,
                'version', o.version,
                'liquidation_id', o.liquidation_id,
                'created_at', o.created_at,
                'updated_at', o.updated_at,
                'filled_at', o.filled_at,
                'closed_at', o.closed_at,
                'execution_request_id', o.execution_request_id
            )
            ORDER BY o.created_at, o.id
        ),
        '[]'::jsonb
    ) AS items
    FROM public.orders AS o
    JOIN account_row AS a ON a.id = o.account_id
    WHERE o.user_id = p_user_id
      AND o.status IN ('open', 'pending')
),
unresolved_financial_events AS (
    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'id', e.id,
                'request_id', e.request_id,
                'user_id', e.user_id,
                'transaction_id', e.transaction_id,
                'event_type', e.event_type,
                'payload', e.payload,
                'status', e.status,
                'created_at', e.created_at
            )
            ORDER BY e.created_at, e.id
        ),
        '[]'::jsonb
    ) AS items
    FROM public.financial_events AS e
    WHERE e.user_id = p_user_id
      AND e.status IN ('pending', 'processing', 'failed')
)
SELECT jsonb_build_object(
    'schema_contract', 'engine_first_v1',
    'user_id', p_user_id,
    'profile', (SELECT to_jsonb(p) FROM profile_row AS p),
    'account', (SELECT to_jsonb(a) FROM account_row AS a),
    'active_orders', (SELECT items FROM active_orders),
    'unresolved_financial_events', (SELECT items FROM unresolved_financial_events),
    'account_exists', EXISTS (SELECT 1 FROM account_row),
    'profile_exists', EXISTS (SELECT 1 FROM profile_row),
    'has_active_orders', jsonb_array_length((SELECT items FROM active_orders)) > 0,
    'can_trade',
        COALESCE((SELECT p.is_active FROM profile_row AS p), false)
        AND COALESCE((SELECT a.is_active FROM account_row AS a), false)
        AND COALESCE((SELECT a.liquidation_status = 'active' FROM account_row AS a), false)
        AND COALESCE((SELECT p.role <> 'deputy' FROM profile_row AS p), false)
);
$function$
;

-- public.engine_claim_financial_events_v1(p_worker_id text, p_batch_size integer, p_lease_seconds integer)
CREATE OR REPLACE FUNCTION public.engine_claim_financial_events_v1(p_worker_id text, p_batch_size integer DEFAULT 10, p_lease_seconds integer DEFAULT 60)
 RETURNS SETOF financial_events
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
BEGIN
    IF p_worker_id IS NULL OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR pg_catalog.length(p_worker_id) > 128
       OR p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 50
       OR p_lease_seconds IS NULL OR p_lease_seconds < 10 OR p_lease_seconds > 300 THEN
        RAISE EXCEPTION 'Financial event claim parameters are invalid';
    END IF;

    -- Exhausted pending events fail immediately. Exhausted processing events
    -- fail only after their lease expires, so a live worker is never pre-empted.
    UPDATE public.financial_events AS e
    SET status = 'failed',
        worker_id = NULL,
        locked_at = NULL,
        lease_expires_at = NULL,
        last_error = COALESCE(
            e.last_error,
            'Maximum delivery attempts exhausted; processing lease expired or event was never claimable'
        ),
        updated_at = pg_catalog.now()
    WHERE e.attempts >= e.max_attempts
      AND (
          e.status = 'pending'
          OR (
              e.status = 'processing'
              AND e.lease_expires_at <= pg_catalog.now()
          )
      );

    RETURN QUERY
    WITH candidates AS (
        SELECT e.id
        FROM public.financial_events AS e
        WHERE e.attempts < e.max_attempts
          AND e.next_attempt_at <= pg_catalog.now()
          AND (
              e.status = 'pending'
              OR (e.status = 'processing' AND e.lease_expires_at <= pg_catalog.now())
          )
          AND NOT EXISTS (
              SELECT 1
              FROM public.financial_events AS earlier
              WHERE earlier.user_id = e.user_id
                AND (earlier.created_at, earlier.id) < (e.created_at, e.id)
                AND earlier.status <> 'completed'
          )
        ORDER BY e.created_at, e.id
        LIMIT p_batch_size
        FOR UPDATE SKIP LOCKED
    )
    UPDATE public.financial_events AS e
    SET status = 'processing',
        attempts = e.attempts + 1,
        worker_id = p_worker_id,
        locked_at = pg_catalog.now(),
        lease_expires_at = pg_catalog.now() + pg_catalog.make_interval(secs => p_lease_seconds),
        last_attempt_at = pg_catalog.now(),
        updated_at = pg_catalog.now()
    FROM candidates AS c
    WHERE e.id = c.id
    RETURNING e.*;
END;
$function$
;

-- public.engine_complete_financial_event_v1(p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb)
CREATE OR REPLACE FUNCTION public.engine_complete_financial_event_v1(p_request_id uuid, p_worker_id text, p_outcome text, p_reason text, p_expected_account_version bigint, p_account_snapshot jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_event public.financial_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_tx public.transactions%ROWTYPE;
    v_amount numeric(24,8);
    v_delta numeric(24,8);
    v_expected_balance numeric(24,8);
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_expected_equity numeric(24,8);
    v_expected_free_margin numeric(24,8);
    v_expected_margin_level numeric(24,8);
    v_result jsonb;
BEGIN
    IF p_request_id IS NULL OR p_worker_id IS NULL
       OR p_outcome IS NULL OR p_outcome NOT IN ('applied','rejected')
       OR p_expected_account_version IS NULL OR p_expected_account_version < 1
       OR p_account_snapshot IS NULL
       OR pg_catalog.jsonb_typeof(p_account_snapshot) <> 'object'
       OR NOT (p_account_snapshot ?& ARRAY[
           'balance','equity','floating_pnl','used_margin',
           'free_margin','pending_margin','margin_level'
       ]) THEN
        RAISE EXCEPTION 'Financial completion payload is invalid';
    END IF;

    IF p_outcome='rejected' AND pg_catalog.length(pg_catalog.btrim(COALESCE(p_reason,''))) < 3 THEN
        RAISE EXCEPTION 'A rejected financial event requires a reason';
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE request_id=p_request_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event does not exist';
    END IF;

    IF v_event.status='completed' THEN
        RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent',true);
    END IF;

    -- Global lock order: Account -> Transaction -> Financial Event.
    SELECT * INTO v_account FROM public.trading_accounts
    WHERE user_id=v_event.user_id FOR UPDATE;

    IF NOT FOUND OR v_account.account_version <> p_expected_account_version THEN
        RAISE EXCEPTION 'Financial account version conflict or missing account';
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id AND user_id=v_event.user_id
        FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Financial transaction does not exist';
        END IF;
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE id=v_event.id FOR UPDATE;

    IF v_event.status <> 'processing'
       OR v_event.worker_id IS DISTINCT FROM p_worker_id
       OR v_event.lease_expires_at IS NULL
       OR v_event.lease_expires_at <= pg_catalog.now() THEN
        RAISE EXCEPTION 'Financial event lease is invalid or expired';
    END IF;

    v_amount := COALESCE((v_event.payload->>'amount')::numeric,0);
    v_delta := COALESCE((v_event.payload->>'delta')::numeric,0);
    v_expected_balance := v_account.balance;

    CASE v_event.event_type
      WHEN 'deposit_approval' THEN
        IF v_tx.type <> 'deposit' OR v_tx.status <> 'pending' OR p_outcome <> 'applied'
           OR v_amount <= 0 THEN
            RAISE EXCEPTION 'Deposit approval state is invalid';
        END IF;
        v_expected_balance := v_account.balance+v_amount;

      WHEN 'deposit_rejection' THEN
        IF v_tx.type <> 'deposit' OR v_tx.status <> 'pending' OR p_outcome <> 'applied' THEN
            RAISE EXCEPTION 'Deposit rejection state is invalid';
        END IF;

      WHEN 'withdrawal_request' THEN
        IF v_tx.type <> 'withdraw' OR v_tx.status <> 'pending' OR v_amount <= 0 THEN
            RAISE EXCEPTION 'Withdrawal request state is invalid';
        END IF;
        IF p_outcome='applied' THEN
            -- Flatness is enforced atomically by request_withdrawal_v1 at the
            -- instant the user registers the request. New orders after that
            -- point are allowed and must not invalidate this debit.
            IF v_amount > v_account.balance THEN
                RAISE EXCEPTION 'Withdrawal amount is not available';
            END IF;
            v_expected_balance := v_account.balance-v_amount;
        END IF;

      WHEN 'withdrawal_approval' THEN
        IF v_tx.type <> 'withdraw' OR v_tx.status <> 'pending'
           OR v_tx.applied_at IS NULL OR p_outcome <> 'applied' THEN
            RAISE EXCEPTION 'Withdrawal approval state is invalid';
        END IF;

      WHEN 'withdrawal_rejection' THEN
        IF v_tx.type <> 'withdraw' OR v_tx.status <> 'pending'
           OR v_tx.applied_at IS NULL OR p_outcome <> 'applied' THEN
            RAISE EXCEPTION 'Withdrawal rejection state is invalid';
        END IF;
        v_expected_balance := v_account.balance+v_amount;

      WHEN 'balance_adjustment' THEN
        IF v_event.transaction_id IS NOT NULL OR p_outcome <> 'applied'
           OR v_delta=0 THEN
            RAISE EXCEPTION 'Balance adjustment event is invalid';
        END IF;
        v_expected_balance := v_account.balance+v_delta;

      ELSE
        RAISE EXCEPTION 'Unsupported financial event type';
    END CASE;

    IF v_expected_balance < 0 THEN
        RAISE EXCEPTION 'Negative balance is permitted only through account liquidation';
    END IF;

    IF pg_catalog.jsonb_typeof(p_account_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(p_account_snapshot->'margin_level') NOT IN ('number','null') THEN
        RAISE EXCEPTION 'Financial account snapshot contains invalid values';
    END IF;

    v_balance := (p_account_snapshot->>'balance')::numeric;
    v_equity := (p_account_snapshot->>'equity')::numeric;
    v_floating_pnl := (p_account_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (p_account_snapshot->>'used_margin')::numeric;
    v_free_margin := (p_account_snapshot->>'free_margin')::numeric;
    v_pending_margin := (p_account_snapshot->>'pending_margin')::numeric;

    IF p_account_snapshot->'margin_level'='null'::jsonb THEN
        v_margin_level := NULL;
    ELSE
        v_margin_level := (p_account_snapshot->>'margin_level')::numeric;
    END IF;

    IF v_balance IS DISTINCT FROM v_expected_balance
       OR v_used_margin < 0 OR v_pending_margin < 0 THEN
        RAISE EXCEPTION 'Financial account balance or margin delta is invalid';
    END IF;

    IF v_event.event_type IN (
        'withdrawal_request','withdrawal_approval','withdrawal_rejection'
    ) THEN
        -- All three withdrawal events preserve positions and margin. The
        -- request-time flatness check belongs to the authenticated request RPC;
        -- approval/rejection never close or rewrite orders.
        IF v_used_margin IS DISTINCT FROM v_account.used_margin
           OR v_pending_margin IS DISTINCT FROM v_account.pending_margin THEN
            RAISE EXCEPTION 'Withdrawal processing cannot alter trading margins';
        END IF;
    ELSE
        IF v_used_margin IS DISTINCT FROM v_account.used_margin
           OR v_pending_margin IS DISTINCT FROM v_account.pending_margin THEN
            RAISE EXCEPTION 'Non-withdrawal financial event cannot alter trading margins';
        END IF;
    END IF;

    v_expected_equity := v_balance+v_floating_pnl;
    v_expected_free_margin := v_expected_equity-v_used_margin-v_pending_margin;

    IF v_equity IS DISTINCT FROM v_expected_equity
       OR v_free_margin IS DISTINCT FROM v_expected_free_margin THEN
        RAISE EXCEPTION 'Financial equity or free-margin calculation is invalid';
    END IF;

    IF v_used_margin=0 THEN
        IF v_margin_level IS NOT NULL THEN
            RAISE EXCEPTION 'Margin level must be NULL when used margin is zero';
        END IF;
    ELSE
        v_expected_margin_level := pg_catalog.round(v_equity/v_used_margin*100,8);
        IF v_margin_level IS DISTINCT FROM v_expected_margin_level THEN
            RAISE EXCEPTION 'Financial margin-level calculation is invalid';
        END IF;
    END IF;

    IF v_event.event_type <> 'withdrawal_approval' THEN
        UPDATE public.trading_accounts SET
            balance=v_balance,equity=v_equity,floating_pnl=v_floating_pnl,
            used_margin=v_used_margin,free_margin=v_free_margin,
            pending_margin=v_pending_margin,margin_level=v_margin_level,
            account_version=account_version+1
        WHERE id=v_account.id;
    END IF;

    IF v_account.balance IS DISTINCT FROM v_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_account.user_id,v_account.id,v_account.balance,v_balance,
            v_event.requested_by,'engine_financial_'||v_event.event_type,NULL,p_request_id
        );
    END IF;

    IF v_event.transaction_id IS NOT NULL THEN
        IF v_event.event_type='deposit_approval' THEN
            UPDATE public.transactions SET
                status='completed',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),applied_at=pg_catalog.now(),
                admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='deposit_rejection' THEN
            UPDATE public.transactions SET
                status='rejected',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_request' AND p_outcome='applied' THEN
            UPDATE public.transactions SET applied_at=pg_catalog.now()
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_request' AND p_outcome='rejected' THEN
            UPDATE public.transactions SET
                status='rejected',
                admin_note=CASE
                    WHEN p_reason='withdrawal_active_orders'
                    THEN 'Close all open positions and pending orders before submitting a withdrawal request.'
                    ELSE COALESCE(p_reason,'engine_rejected_withdrawal')
                END
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_approval' THEN
            UPDATE public.transactions SET
                status='completed',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),
                admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        ELSIF v_event.event_type='withdrawal_rejection' THEN
            UPDATE public.transactions SET
                status='rejected',reviewed_by=v_event.requested_by,
                reviewed_at=pg_catalog.now(),refunded_at=pg_catalog.now(),
                admin_note=v_event.payload->>'admin_note'
            WHERE id=v_tx.id;
        END IF;
    END IF;

    v_result := jsonb_build_object(
        'request_id',p_request_id,
        'event_type',v_event.event_type,
        'transaction_id',v_event.transaction_id,
        'account_version',CASE
            WHEN v_event.event_type='withdrawal_approval'
            THEN v_account.account_version
            ELSE v_account.account_version+1
        END,
        'account_snapshot',p_account_snapshot,
        'outcome',p_outcome,
        'idempotent',false
    );

    UPDATE public.financial_events SET
        status='completed',result=v_result,
        worker_id=NULL,locked_at=NULL,lease_expires_at=NULL,
        last_error=NULL,completed_at=pg_catalog.now(),updated_at=pg_catalog.now()
    WHERE id=v_event.id;

    RETURN v_result;
END;
$function$
;

-- public.engine_fail_financial_event_v1(p_request_id uuid, p_worker_id text, p_error text, p_retry_delay_seconds integer)
CREATE OR REPLACE FUNCTION public.engine_fail_financial_event_v1(p_request_id uuid, p_worker_id text, p_error text, p_retry_delay_seconds integer DEFAULT 5)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_event public.financial_events%ROWTYPE;
    v_new_status text;
BEGIN
    IF p_request_id IS NULL OR p_worker_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR p_retry_delay_seconds < 1 OR p_retry_delay_seconds > 3600 THEN
        RAISE EXCEPTION 'Financial event failure parameters are invalid';
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE request_id=p_request_id FOR UPDATE;

    IF NOT FOUND OR v_event.status <> 'processing'
       OR v_event.worker_id IS DISTINCT FROM p_worker_id THEN
        RAISE EXCEPTION 'Financial event lease is not owned by this worker';
    END IF;

    v_new_status := CASE WHEN v_event.attempts >= v_event.max_attempts
        THEN 'failed' ELSE 'pending' END;

    UPDATE public.financial_events SET
        status=v_new_status,
        worker_id=NULL,locked_at=NULL,lease_expires_at=NULL,
        last_error=pg_catalog.left(COALESCE(p_error,'unknown engine error'),2000),
        next_attempt_at=pg_catalog.now()
            + pg_catalog.make_interval(secs=>LEAST(p_retry_delay_seconds,300)),
        updated_at=pg_catalog.now()
    WHERE id=v_event.id;

    RETURN jsonb_build_object(
        'request_id',p_request_id,'status',v_new_status,
        'attempts',v_event.attempts
    );
END;
$function$
;

-- public.engine_register_order_intent_v1(p_intent jsonb)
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
$function$
;

-- public.engine_reject_order_intent_v1(p_request_id uuid, p_user_id uuid, p_error text)
CREATE OR REPLACE FUNCTION public.engine_reject_order_intent_v1(p_request_id uuid, p_user_id uuid, p_error text)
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
$function$
;

-- public.engine_renew_financial_event_v1(p_request_id uuid, p_worker_id text, p_lease_seconds integer)
CREATE OR REPLACE FUNCTION public.engine_renew_financial_event_v1(p_request_id uuid, p_worker_id text, p_lease_seconds integer DEFAULT 60)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_event public.financial_events%ROWTYPE;
BEGIN
    IF p_request_id IS NULL OR p_worker_id IS NULL
       OR pg_catalog.length(pg_catalog.btrim(p_worker_id)) < 1
       OR pg_catalog.length(p_worker_id) > 128
       OR p_lease_seconds IS NULL OR p_lease_seconds < 10 OR p_lease_seconds > 300 THEN
        RAISE EXCEPTION 'Financial event renewal parameters are invalid';
    END IF;

    UPDATE public.financial_events SET
        lease_expires_at=pg_catalog.now()+pg_catalog.make_interval(secs=>p_lease_seconds),
        updated_at=pg_catalog.now()
    WHERE request_id=p_request_id
      AND status='processing'
      AND worker_id=p_worker_id
      AND lease_expires_at > pg_catalog.now()
    RETURNING * INTO v_event;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Financial event lease cannot be renewed';
    END IF;

    RETURN jsonb_build_object(
        'request_id',p_request_id,
        'lease_expires_at',v_event.lease_expires_at,
        'worker_id',v_event.worker_id
    );
END;
$function$
;

-- public.handle_new_user_v2()
CREATE OR REPLACE FUNCTION public.handle_new_user_v2()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
begin
  insert into public.profiles(id,full_name,email,role)
  values (
    new.id,
    coalesce(nullif(new.raw_user_meta_data->>'full_name',''),
             pg_catalog.split_part(coalesce(new.email,''),'@',1)),
    new.email,
    'user'
  );
  insert into public.trading_accounts(user_id) values (new.id);
  return new;
end;
$function$
;

-- public.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text)
CREATE OR REPLACE FUNCTION public.request_deposit_v1(p_request_id uuid, p_amount numeric, p_wallet_id uuid, p_transaction_hash text)
 RETURNS jsonb
 LANGUAGE sql
 SET search_path TO ''
AS $function$
    SELECT private.request_deposit_v1($1,$2,$3,$4);
$function$
;

-- public.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text)
CREATE OR REPLACE FUNCTION public.request_withdrawal_v1(p_request_id uuid, p_amount numeric, p_network text, p_destination_address text)
 RETURNS jsonb
 LANGUAGE sql
 SET search_path TO ''
AS $function$
    SELECT private.request_withdrawal_v1($1,$2,$3,$4);
$function$
;

-- public.rls_auto_enable()
CREATE OR REPLACE FUNCTION public.rls_auto_enable()
 RETURNS event_trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog'
AS $function$
DECLARE
  cmd record;
  tbl name;
BEGIN
  FOR cmd IN
    SELECT *
    FROM pg_event_trigger_ddl_commands()
    WHERE command_tag IN ('CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO')
      AND object_type IN ('table','partitioned table')
  LOOP
     IF cmd.schema_name IS NOT NULL AND cmd.schema_name IN ('public') AND cmd.schema_name NOT IN ('pg_catalog','information_schema') AND cmd.schema_name NOT LIKE 'pg_toast%' AND cmd.schema_name NOT LIKE 'pg_temp%' THEN
      BEGIN
        SELECT c.relname INTO tbl FROM pg_catalog.pg_class c WHERE c.oid = cmd.objid;
        EXECUTE format('alter table if exists %I.%I enable row level security', cmd.schema_name, tbl);
        RAISE LOG 'rls_auto_enable: enabled RLS on %', cmd.object_identity;
      EXCEPTION
        WHEN OTHERS THEN
          RAISE LOG 'rls_auto_enable: failed to enable RLS on %', cmd.object_identity;
      END;
     ELSE
        RAISE LOG 'rls_auto_enable: skip % (either system schema or not in enforced list: %.)', cmd.object_identity, cmd.schema_name;
     END IF;
  END LOOP;
END;
$function$
;

-- public.set_updated_at()
CREATE OR REPLACE FUNCTION public.set_updated_at()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
begin
  new.updated_at = pg_catalog.now();
  return new;
end;
$function$
;

-- public.sync_engine_liquidation_result_v1(p_sync_payload jsonb)
CREATE OR REPLACE FUNCTION public.sync_engine_liquidation_result_v1(p_sync_payload jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_liquidation_id uuid;
    v_expected_account_version bigint;
    v_orders jsonb;
    v_snapshot jsonb;
    v_account public.trading_accounts%ROWTYPE;
    v_receipt public.liquidation_events%ROWTYPE;
    v_item jsonb;
    v_old_order public.orders%ROWTYPE;
    v_order public.orders%ROWTYPE;
    v_instrument public.instruments%ROWTYPE;
    v_expected_balance numeric(24,8);
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_open_margin numeric(24,8) := 0;
    v_pending_margin_total numeric(24,8) := 0;
    v_realized_pnl numeric(24,8) := 0;
    v_active_count integer;
    v_payload_count integer;
    v_result jsonb;
BEGIN
    IF p_sync_payload IS NULL OR pg_catalog.jsonb_typeof(p_sync_payload) <> 'object'
       OR NOT (p_sync_payload ?& ARRAY[
           'request_id','user_id','account_id','expected_account_version',
           'liquidation_id','orders','account_snapshot'
       ]) THEN
        RAISE EXCEPTION 'Liquidation sync payload is incomplete';
    END IF;

    IF pg_catalog.jsonb_typeof(p_sync_payload->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'expected_account_version') <> 'number'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'liquidation_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'orders') <> 'array'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_snapshot') <> 'object' THEN
        RAISE EXCEPTION 'Liquidation sync payload has invalid field types';
    END IF;

    v_request_id := (p_sync_payload->>'request_id')::uuid;
    v_user_id := (p_sync_payload->>'user_id')::uuid;
    v_account_id := (p_sync_payload->>'account_id')::uuid;
    v_expected_account_version := (p_sync_payload->>'expected_account_version')::bigint;
    v_liquidation_id := (p_sync_payload->>'liquidation_id')::uuid;
    v_orders := p_sync_payload->'orders';
    v_snapshot := p_sync_payload->'account_snapshot';

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR v_liquidation_id IS NULL OR v_expected_account_version < 1
       OR NOT (v_snapshot ?& ARRAY[
           'balance','equity','floating_pnl','used_margin',
           'free_margin','pending_margin','margin_level'
       ]) THEN
        RAISE EXCEPTION 'Liquidation sync identity or snapshot is incomplete';
    END IF;

    IF pg_catalog.jsonb_typeof(v_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'margin_level') <> 'null' THEN
        RAISE EXCEPTION 'Liquidation snapshot has invalid values';
    END IF;

    v_balance := (v_snapshot->>'balance')::numeric;
    v_equity := (v_snapshot->>'equity')::numeric;
    v_floating_pnl := (v_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (v_snapshot->>'used_margin')::numeric;
    v_free_margin := (v_snapshot->>'free_margin')::numeric;
    v_pending_margin := (v_snapshot->>'pending_margin')::numeric;
    v_margin_level := NULL;

    SELECT * INTO v_receipt
    FROM public.liquidation_events
    WHERE request_id = v_request_id;

    IF FOUND THEN
        IF v_receipt.user_id = v_user_id
           AND v_receipt.account_id = v_account_id
           AND v_receipt.payload = p_sync_payload
           AND v_receipt.status = 'completed' THEN
            RETURN v_receipt.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Liquidation request ID already used with different data';
    END IF;

    -- Global account-level lock; no per-order liquidation fan-out.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id = v_account_id AND user_id = v_user_id
    FOR UPDATE;

    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status NOT IN ('active','liquidating') THEN
        RAISE EXCEPTION 'Account is unavailable for liquidation synchronization';
    END IF;

    SELECT * INTO v_receipt
    FROM public.liquidation_events
    WHERE request_id = v_request_id;

    IF FOUND THEN
        IF v_receipt.user_id = v_user_id
           AND v_receipt.account_id = v_account_id
           AND v_receipt.payload = p_sync_payload
           AND v_receipt.status = 'completed' THEN
            RETURN v_receipt.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Liquidation request ID already used with different data';
    END IF;

    IF v_account.account_version <> v_expected_account_version THEN
        RAISE EXCEPTION 'Account version conflict: expected %, current %',
            v_expected_account_version, v_account.account_version;
    END IF;

    SELECT count(*) INTO v_active_count
    FROM public.orders
    WHERE account_id = v_account_id AND user_id = v_user_id
      AND status IN ('open','pending');

    v_payload_count := jsonb_array_length(v_orders);
    IF v_active_count <> v_payload_count THEN
        RAISE EXCEPTION 'Liquidation payload must contain every active order exactly once';
    END IF;

    -- Lock all active orders in deterministic order before validating/updating them.
    PERFORM 1
    FROM public.orders
    WHERE account_id = v_account_id AND user_id = v_user_id
      AND status IN ('open','pending')
    ORDER BY id
    FOR UPDATE;

    FOR v_item IN SELECT value FROM jsonb_array_elements(v_orders)
    LOOP
        IF pg_catalog.jsonb_typeof(v_item) <> 'object'
           OR NOT (v_item ?& ARRAY[
               'id','account_id','user_id','symbol','side','order_type','size',
               'status','leverage','margin','commission','pnl','version',
               'liquidation_id'
           ]) THEN
            RAISE EXCEPTION 'Liquidation order item is incomplete';
        END IF;

        v_order := pg_catalog.jsonb_populate_record(NULL::public.orders, v_item);

        IF v_order.account_id IS DISTINCT FROM v_account_id
           OR v_order.user_id IS DISTINCT FROM v_user_id
           OR v_order.liquidation_id IS DISTINCT FROM v_liquidation_id THEN
            RAISE EXCEPTION 'Liquidation order identity is invalid';
        END IF;

        SELECT * INTO v_old_order
        FROM public.orders
        WHERE id = v_order.id
          AND account_id = v_account_id
          AND user_id = v_user_id
        FOR UPDATE;

        IF NOT FOUND OR v_old_order.status NOT IN ('open','pending')
           OR v_order.version <> v_old_order.version+1 THEN
            RAISE EXCEPTION 'Liquidation order state or version conflict';
        END IF;

        IF v_order.symbol IS DISTINCT FROM v_old_order.symbol
           OR v_order.side IS DISTINCT FROM v_old_order.side
           OR v_order.order_type IS DISTINCT FROM v_old_order.order_type
           OR v_order.size IS DISTINCT FROM v_old_order.size
           OR v_order.leverage IS DISTINCT FROM v_old_order.leverage
           OR v_order.client_request_id IS DISTINCT FROM v_old_order.client_request_id
           OR v_order.margin IS DISTINCT FROM v_old_order.margin
           OR v_order.commission IS DISTINCT FROM v_old_order.commission THEN
            RAISE EXCEPTION 'Liquidation changed immutable order terms';
        END IF;

        IF v_old_order.status = 'open' THEN
            IF v_order.status <> 'closed'
               OR v_order.close_reason <> 'liquidation'
               OR v_order.exit_price IS NULL OR v_order.exit_price <= 0
               OR v_order.closed_at IS NULL
               OR v_order.entry_price IS DISTINCT FROM v_old_order.entry_price
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
               OR v_order.take_profit IS DISTINCT FROM v_old_order.take_profit
               OR v_order.stop_loss IS DISTINCT FROM v_old_order.stop_loss
               OR v_order.cancel_reason IS NOT NULL
               OR v_order.reject_reason IS NOT NULL THEN
                RAISE EXCEPTION 'Open liquidation close result is incomplete';
            END IF;

            SELECT * INTO v_instrument
            FROM public.instruments WHERE symbol = v_old_order.symbol;

            IF NOT FOUND OR v_order.exit_price <>
               pg_catalog.round(v_order.exit_price,v_instrument.price_precision) THEN
                RAISE EXCEPTION 'Liquidation exit price violates instrument precision';
            END IF;

            IF v_order.pnl IS DISTINCT FROM pg_catalog.round(
                (CASE WHEN v_old_order.side='buy'
                    THEN v_order.exit_price-v_old_order.entry_price
                    ELSE v_old_order.entry_price-v_order.exit_price
                 END) * v_old_order.size * v_instrument.contract_size,8) THEN
                RAISE EXCEPTION 'Liquidation realized PnL is invalid';
            END IF;

            v_realized_pnl := v_realized_pnl+v_order.pnl;
            v_open_margin := v_open_margin+v_old_order.margin;

            UPDATE public.orders SET
                status='closed',
                exit_price=v_order.exit_price,
                pnl=v_order.pnl,
                close_reason='liquidation',
                cancel_reason=NULL,
                reject_reason=NULL,
                liquidation_id=v_liquidation_id,
                version=v_order.version,
                closed_at=v_order.closed_at,
                execution_request_id=v_order.execution_request_id
            WHERE id=v_order.id;
        ELSE
            IF v_order.status <> 'cancelled'
               OR v_order.cancel_reason <> 'liquidation'
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
               OR v_order.entry_price IS DISTINCT FROM v_old_order.entry_price
               OR v_order.exit_price IS NOT NULL
               OR v_order.take_profit IS DISTINCT FROM v_old_order.take_profit
               OR v_order.stop_loss IS DISTINCT FROM v_old_order.stop_loss
               OR v_order.pnl <> 0
               OR v_order.close_reason IS NOT NULL
               OR v_order.reject_reason IS NOT NULL
               OR v_order.closed_at IS NOT NULL THEN
                RAISE EXCEPTION 'Pending liquidation cancellation is incomplete';
            END IF;

            v_pending_margin_total := v_pending_margin_total+v_old_order.margin;

            UPDATE public.orders SET
                status='cancelled',
                cancel_reason='liquidation',
                liquidation_id=v_liquidation_id,
                version=v_order.version,
                execution_request_id=v_order.execution_request_id
            WHERE id=v_order.id;
        END IF;
    END LOOP;

    v_expected_balance := v_account.balance+v_realized_pnl;

    IF v_balance IS DISTINCT FROM v_expected_balance
       OR v_equity IS DISTINCT FROM v_balance
       OR v_floating_pnl <> 0
       OR v_used_margin <> 0
       OR v_pending_margin <> 0
       OR v_free_margin IS DISTINCT FROM v_balance
       OR v_margin_level IS NOT NULL THEN
        RAISE EXCEPTION 'Liquidation account snapshot does not match atomic close/cancel results';
    END IF;

    IF v_account.used_margin IS DISTINCT FROM v_open_margin
       OR v_account.pending_margin IS DISTINCT FROM v_pending_margin_total THEN
        RAISE EXCEPTION 'Liquidation released margins do not match the account ledger';
    END IF;

    UPDATE public.trading_accounts SET
        balance=v_balance,
        equity=v_equity,
        floating_pnl=0,
        used_margin=0,
        free_margin=v_free_margin,
        pending_margin=0,
        margin_level=NULL,
        liquidation_status='liquidated',
        liquidated_at=pg_catalog.now(),
        liquidation_id=v_liquidation_id,
        account_version=account_version+1
    WHERE id=v_account_id;

    IF v_account.balance IS DISTINCT FROM v_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_user_id,v_account_id,v_account.balance,v_balance,NULL,
            'engine_account_liquidation',NULL,v_request_id
        );
    END IF;

    v_result := pg_catalog.jsonb_build_object(
        'request_id',v_request_id,
        'account_id',v_account_id,
        'liquidation_id',v_liquidation_id,
        'event_type','liquidation',
        'account_status','liquidated',
        'account_version',v_account.account_version+1,
        'closed_open_orders',v_active_count - (
            SELECT count(*) FROM public.orders
            WHERE account_id=v_account_id AND user_id=v_user_id
              AND status='cancelled' AND liquidation_id=v_liquidation_id
              AND version > 1
        ),
        'account_snapshot',v_snapshot,
        'idempotent',false
    );

    INSERT INTO public.liquidation_events(
        request_id,user_id,account_id,status,reason,payload,result,
        attempts,max_attempts,created_at,updated_at,completed_at
    ) VALUES (
        v_request_id,v_user_id,v_account_id,'completed','equity_below_zero',
        p_sync_payload,v_result,1,1,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
    );

    RETURN v_result;
END;
$function$
;

-- public.sync_engine_order_result_v1(p_sync_payload jsonb)
CREATE OR REPLACE FUNCTION public.sync_engine_order_result_v1(p_sync_payload jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_expected_account_version bigint;
    v_event_type text;
    v_order_data jsonb;
    v_snapshot jsonb;
    v_order public.orders%ROWTYPE;
    v_old_order public.orders%ROWTYPE;
    v_event public.order_events%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_instrument public.instruments%ROWTYPE;
    v_order_id uuid;
    v_new_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_expected_balance numeric(24,8);
    v_expected_used_margin numeric(24,8);
    v_expected_pending_margin numeric(24,8);
    v_expected_equity numeric(24,8);
    v_expected_free_margin numeric(24,8);
    v_expected_margin_level numeric(24,8);
    v_expected_order_margin numeric(24,8);
    v_expected_commission numeric(24,8);
    v_new_account_version bigint;
    v_result jsonb;
BEGIN
    IF p_sync_payload IS NULL OR pg_catalog.jsonb_typeof(p_sync_payload) <> 'object' THEN
        RAISE EXCEPTION 'Sync payload must be a JSON object';
    END IF;
    IF NOT (p_sync_payload ?& ARRAY[
        'request_id','user_id','account_id','expected_account_version',
        'event_type','order','account_snapshot'
    ]) THEN
        RAISE EXCEPTION 'Sync payload is incomplete';
    END IF;
    IF pg_catalog.jsonb_typeof(p_sync_payload->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'expected_account_version') <> 'number'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'event_type') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'order') <> 'object'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_snapshot') <> 'object' THEN
        RAISE EXCEPTION 'Sync payload has invalid field types';
    END IF;

    v_request_id := (p_sync_payload->>'request_id')::uuid;
    v_user_id := (p_sync_payload->>'user_id')::uuid;
    v_account_id := (p_sync_payload->>'account_id')::uuid;
    v_expected_account_version := (p_sync_payload->>'expected_account_version')::bigint;
    v_event_type := p_sync_payload->>'event_type';
    v_order_data := p_sync_payload->'order';
    v_snapshot := p_sync_payload->'account_snapshot';

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR v_expected_account_version < 1 THEN
        RAISE EXCEPTION 'Sync identity or account version is invalid';
    END IF;
    IF v_event_type NOT IN ('place_order','modify_order','cancel_order','close_order','reject_pending_order') THEN
        RAISE EXCEPTION 'Unsupported synchronized order event type';
    END IF;
    IF NOT (v_order_data ?& ARRAY[
        'id','account_id','user_id','symbol','side','order_type','size','status',
        'leverage','margin','commission','pnl','version'
    ]) THEN
        RAISE EXCEPTION 'Synchronized order is incomplete';
    END IF;

    v_order := pg_catalog.jsonb_populate_record(NULL::public.orders, v_order_data);
    v_order_id := v_order.id;
    IF v_order_id IS NULL OR v_order.account_id IS DISTINCT FROM v_account_id
       OR v_order.user_id IS DISTINCT FROM v_user_id OR v_order.version < 1 THEN
        RAISE EXCEPTION 'Synchronized order identity or version is invalid';
    END IF;

    IF NOT (v_snapshot ?& ARRAY[
        'balance','equity','floating_pnl','used_margin',
        'free_margin','pending_margin','margin_level'
    ]) THEN
        RAISE EXCEPTION 'Account snapshot is incomplete';
    END IF;
    IF pg_catalog.jsonb_typeof(v_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'margin_level') NOT IN ('number','null') THEN
        RAISE EXCEPTION 'Account snapshot contains invalid values';
    END IF;

    v_new_balance := (v_snapshot->>'balance')::numeric;
    v_equity := (v_snapshot->>'equity')::numeric;
    v_floating_pnl := (v_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (v_snapshot->>'used_margin')::numeric;
    v_free_margin := (v_snapshot->>'free_margin')::numeric;
    v_pending_margin := (v_snapshot->>'pending_margin')::numeric;
    IF v_snapshot->'margin_level' = 'null'::jsonb THEN
        v_margin_level := NULL;
    ELSE
        v_margin_level := (v_snapshot->>'margin_level')::numeric;
    END IF;

    SELECT * INTO v_event FROM public.order_events WHERE request_id = v_request_id;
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
           AND v_order.client_request_id=v_request_id::text THEN
            NULL;
        ELSE
            RAISE EXCEPTION 'Request ID already used with different synchronized data';
        END IF;
    END IF;

    -- Lock order is Account -> Order -> Event.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id = v_account_id AND user_id = v_user_id
    FOR UPDATE;
    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status <> 'active' THEN
        RAISE EXCEPTION 'Trading account is unavailable for order synchronization';
    END IF;

    SELECT * INTO v_event FROM public.order_events WHERE request_id = v_request_id;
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
           AND v_order.client_request_id=v_request_id::text THEN
            NULL;
        ELSE
            RAISE EXCEPTION 'Request ID already used with different synchronized data';
        END IF;
    END IF;

    IF v_account.account_version <> v_expected_account_version THEN
        RAISE EXCEPTION 'Account version conflict: expected %, current %',
            v_expected_account_version, v_account.account_version;
    END IF;
    IF v_order.leverage <> v_account.leverage OR v_order.margin < 0
       OR v_order.commission < 0 OR v_order.size <= 0 THEN
        RAISE EXCEPTION 'Synchronized order financial fields are invalid';
    END IF;

    SELECT * INTO v_instrument FROM public.instruments WHERE symbol = v_order.symbol;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Synchronized order instrument does not exist';
    END IF;

    IF (v_order.pending_price IS NOT NULL AND
        v_order.pending_price <> pg_catalog.round(v_order.pending_price,v_instrument.price_precision))
       OR (v_order.entry_price IS NOT NULL AND
        v_order.entry_price <> pg_catalog.round(v_order.entry_price,v_instrument.price_precision))
       OR (v_order.exit_price IS NOT NULL AND
        v_order.exit_price <> pg_catalog.round(v_order.exit_price,v_instrument.price_precision))
       OR (v_order.take_profit IS NOT NULL AND
        v_order.take_profit <> pg_catalog.round(v_order.take_profit,v_instrument.price_precision))
       OR (v_order.stop_loss IS NOT NULL AND
        v_order.stop_loss <> pg_catalog.round(v_order.stop_loss,v_instrument.price_precision)) THEN
        RAISE EXCEPTION 'Order price violates instrument precision';
    END IF;

    IF v_event_type = 'place_order' THEN
        IF EXISTS (SELECT 1 FROM public.orders WHERE id = v_order_id) THEN
            RAISE EXCEPTION 'New order id already exists';
        END IF;
        IF v_order.version <> 1 OR v_order.status NOT IN ('open','pending','rejected') THEN
            RAISE EXCEPTION 'New order has an invalid initial status or version';
        END IF;
        IF NOT v_instrument.enabled THEN
            RAISE EXCEPTION 'Instrument is disabled';
        END IF;
        IF v_order.size < v_instrument.min_size OR v_order.size > v_instrument.max_size
           OR pg_catalog.mod(v_order.size-v_instrument.min_size,v_instrument.step_size) <> 0 THEN
            RAISE EXCEPTION 'Order size violates instrument limits';
        END IF;

        IF v_order.status = 'open' THEN
            IF v_order.order_type <> 'market' OR v_order.entry_price IS NULL THEN
                RAISE EXCEPTION 'Only a market order with an entry price can open immediately';
            END IF;
            v_expected_order_margin := pg_catalog.round(
                v_order.size*v_instrument.contract_size*v_order.entry_price/v_order.leverage,8);
            v_expected_commission := pg_catalog.round(
                (v_order.size/v_instrument.step_size)*0.40,8);
            v_expected_balance := v_account.balance-v_expected_commission;
            v_expected_used_margin := v_account.used_margin+v_expected_order_margin;
            v_expected_pending_margin := v_account.pending_margin;
        ELSIF v_order.status = 'pending' THEN
            IF v_order.order_type NOT IN ('limit','stop') OR v_order.pending_price IS NULL THEN
                RAISE EXCEPTION 'Pending order requires a limit/stop type and pending price';
            END IF;
            v_expected_order_margin := pg_catalog.round(
                v_order.size*v_instrument.contract_size*v_order.pending_price/v_order.leverage,8);
            v_expected_commission := 0;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin+v_expected_order_margin;
        ELSE
            IF v_order.reject_reason IS NULL THEN
                RAISE EXCEPTION 'Rejected order requires a reject reason';
            END IF;
            v_expected_order_margin := 0;
            v_expected_commission := 0;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin;
        END IF;
        IF v_order.margin IS DISTINCT FROM v_expected_order_margin
           OR v_order.commission IS DISTINCT FROM v_expected_commission THEN
            RAISE EXCEPTION 'Order margin or commission does not match the trading contract';
        END IF;

        INSERT INTO public.orders(
            id,account_id,user_id,symbol,side,order_type,size,status,
            pending_price,entry_price,exit_price,take_profit,stop_loss,
            leverage,margin,commission,pnl,close_reason,cancel_reason,reject_reason,
            client_request_id,version,liquidation_id,filled_at,closed_at,execution_request_id
        ) VALUES (
            v_order.id,v_order.account_id,v_order.user_id,v_order.symbol,v_order.side,
            v_order.order_type,v_order.size,v_order.status,v_order.pending_price,
            v_order.entry_price,v_order.exit_price,v_order.take_profit,v_order.stop_loss,
            v_order.leverage,v_order.margin,v_order.commission,v_order.pnl,
            v_order.close_reason,v_order.cancel_reason,v_order.reject_reason,
            v_order.client_request_id,v_order.version,v_order.liquidation_id,
            v_order.filled_at,v_order.closed_at,v_order.execution_request_id
        );
    ELSE
        SELECT * INTO v_old_order FROM public.orders
        WHERE id=v_order_id AND account_id=v_account_id AND user_id=v_user_id
        FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Target order does not exist for this account';
        END IF;
        IF v_order.version <> v_old_order.version+1 THEN
            RAISE EXCEPTION 'Order version conflict';
        END IF;
        IF v_order.account_id IS DISTINCT FROM v_old_order.account_id
           OR v_order.user_id IS DISTINCT FROM v_old_order.user_id
           OR v_order.symbol IS DISTINCT FROM v_old_order.symbol
           OR v_order.side IS DISTINCT FROM v_old_order.side
           OR v_order.order_type IS DISTINCT FROM v_old_order.order_type
           OR v_order.leverage IS DISTINCT FROM v_old_order.leverage
           OR v_order.client_request_id IS DISTINCT FROM v_old_order.client_request_id THEN
            RAISE EXCEPTION 'Order identity and execution terms are immutable';
        END IF;

        IF v_event_type = 'modify_order' THEN
            IF NOT v_instrument.enabled OR v_old_order.status NOT IN ('open','pending')
               OR v_order.status IS DISTINCT FROM v_old_order.status THEN
                RAISE EXCEPTION 'Only enabled active orders can be modified';
            END IF;
            IF v_order.entry_price IS DISTINCT FROM v_old_order.entry_price
               OR v_order.exit_price IS DISTINCT FROM v_old_order.exit_price
               OR v_order.pnl IS DISTINCT FROM v_old_order.pnl
               OR v_order.commission IS DISTINCT FROM v_old_order.commission
               OR v_order.filled_at IS DISTINCT FROM v_old_order.filled_at
               OR v_order.closed_at IS DISTINCT FROM v_old_order.closed_at THEN
                RAISE EXCEPTION 'Modify operation changed execution fields';
            END IF;
            IF v_old_order.status = 'open' THEN
                IF v_order.size IS DISTINCT FROM v_old_order.size THEN
                    RAISE EXCEPTION 'Open-order modification cannot change size';
                END IF;
                IF v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
                   OR v_order.margin IS DISTINCT FROM v_old_order.margin THEN
                    RAISE EXCEPTION 'Open-order modification cannot change pending price or margin';
                END IF;
                v_expected_used_margin := v_account.used_margin;
                v_expected_pending_margin := v_account.pending_margin;
            ELSE
                IF v_order.size < v_instrument.min_size
                   OR v_order.size > v_instrument.max_size
                   OR pg_catalog.mod(v_order.size-v_instrument.min_size,v_instrument.step_size) <> 0 THEN
                    RAISE EXCEPTION 'Modified pending-order size violates instrument limits';
                END IF;
                IF v_order.pending_price IS NULL THEN
                    RAISE EXCEPTION 'Pending-order modification requires pending price';
                END IF;
                v_expected_order_margin := pg_catalog.round(
                    v_order.size*v_instrument.contract_size*v_order.pending_price/v_order.leverage,8);
                IF v_order.margin IS DISTINCT FROM v_expected_order_margin THEN
                    RAISE EXCEPTION 'Modified pending-order margin is invalid';
                END IF;
                v_expected_used_margin := v_account.used_margin;
                v_expected_pending_margin := v_account.pending_margin-v_old_order.margin+v_order.margin;
            END IF;
            v_expected_balance := v_account.balance;
        ELSIF v_event_type = 'cancel_order' THEN
            IF v_old_order.status <> 'pending' OR v_order.status <> 'cancelled'
               OR v_order.cancel_reason IS NULL THEN
                RAISE EXCEPTION 'Only a pending order with a cancel reason can be cancelled';
            END IF;
            IF v_order.margin IS DISTINCT FROM v_old_order.margin
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price THEN
                RAISE EXCEPTION 'Cancellation cannot rewrite the original order terms';
            END IF;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin-v_old_order.margin;
        ELSIF v_event_type = 'reject_pending_order' THEN
            IF v_old_order.status <> 'pending' OR v_order.status <> 'rejected'
               OR v_order.reject_reason IS DISTINCT FROM 'insufficient_margin'
               OR v_order.margin IS DISTINCT FROM v_old_order.margin
               OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
               OR v_order.exit_price IS NOT NULL
               OR v_order.close_reason IS NOT NULL
               OR v_order.cancel_reason IS NOT NULL
               OR v_order.closed_at IS NOT NULL
               OR v_order.pnl <> 0 THEN
                RAISE EXCEPTION 'Pending order rejection result is incomplete or invalid';
            END IF;
            v_expected_balance := v_account.balance;
            v_expected_used_margin := v_account.used_margin;
            v_expected_pending_margin := v_account.pending_margin-v_old_order.margin;
        ELSE
            IF v_old_order.status <> 'open' OR v_order.status <> 'closed'
               OR v_order.exit_price IS NULL OR v_order.exit_price <= 0
               OR v_order.closed_at IS NULL OR v_order.close_reason IS NULL
               OR v_order.close_reason NOT IN ('manual','take_profit','stop_loss') THEN
                RAISE EXCEPTION 'Close result is incomplete or invalid';
            END IF;
            IF v_order.margin IS DISTINCT FROM v_old_order.margin THEN
                RAISE EXCEPTION 'Close cannot rewrite the original order margin';
            END IF;
            v_expected_balance := v_account.balance+v_order.pnl;
            v_expected_used_margin := v_account.used_margin-v_old_order.margin;
            v_expected_pending_margin := v_account.pending_margin;
        END IF;

        UPDATE public.orders SET
            status=v_order.status,size=v_order.size,pending_price=v_order.pending_price,
            entry_price=v_order.entry_price,exit_price=v_order.exit_price,
            take_profit=v_order.take_profit,stop_loss=v_order.stop_loss,
            margin=v_order.margin,commission=v_order.commission,pnl=v_order.pnl,
            close_reason=v_order.close_reason,cancel_reason=v_order.cancel_reason,
            reject_reason=v_order.reject_reason,version=v_order.version,
            liquidation_id=v_order.liquidation_id,filled_at=v_order.filled_at,
            closed_at=v_order.closed_at,execution_request_id=v_order.execution_request_id
        WHERE id=v_order_id;
    END IF;

    IF v_new_balance IS DISTINCT FROM v_expected_balance
       OR v_used_margin IS DISTINCT FROM v_expected_used_margin
       OR v_pending_margin IS DISTINCT FROM v_expected_pending_margin THEN
        RAISE EXCEPTION 'Account snapshot does not match expected order financial changes';
    END IF;
    IF v_new_balance < 0 OR v_used_margin < 0 OR v_pending_margin < 0 THEN
        RAISE EXCEPTION 'Invalid account snapshot amounts';
    END IF;

    v_expected_equity := v_new_balance+v_floating_pnl;
    v_expected_free_margin := v_expected_equity-v_used_margin-v_pending_margin;
    IF v_equity IS DISTINCT FROM v_expected_equity
       OR v_free_margin IS DISTINCT FROM v_expected_free_margin THEN
        RAISE EXCEPTION 'Invalid equity or free-margin calculation';
    END IF;
    IF v_used_margin = 0 THEN
        IF v_margin_level IS NOT NULL THEN
            RAISE EXCEPTION 'Margin level must be NULL when used margin is zero';
        END IF;
    ELSE
        v_expected_margin_level := pg_catalog.round(v_equity/v_used_margin*100,8);
        IF v_margin_level IS DISTINCT FROM v_expected_margin_level THEN
            RAISE EXCEPTION 'Invalid margin-level calculation';
        END IF;
    END IF;

    UPDATE public.trading_accounts SET
        balance=v_new_balance,equity=v_equity,floating_pnl=v_floating_pnl,
        used_margin=v_used_margin,free_margin=v_free_margin,
        pending_margin=v_pending_margin,margin_level=v_margin_level,
        account_version=account_version+1
    WHERE id=v_account_id;

    IF v_account.balance IS DISTINCT FROM v_new_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_user_id,v_account_id,v_account.balance,v_new_balance,NULL,
            'engine_order_'||v_event_type,v_order_id,v_request_id
        );
    END IF;

    v_new_account_version := v_account.account_version+1;
    v_result := pg_catalog.jsonb_build_object(
        'request_id',v_request_id,'order_id',v_order_id,'event_type',v_event_type,
        'order_status',v_order.status,'account_version',v_new_account_version,
        'account_snapshot',v_snapshot,'idempotent',false
    );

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
    RETURN v_result;
END;
$function$
;

-- public.sync_engine_pending_fill_v1(p_sync_payload jsonb)
CREATE OR REPLACE FUNCTION public.sync_engine_pending_fill_v1(p_sync_payload jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
DECLARE
    v_request_id uuid;
    v_user_id uuid;
    v_account_id uuid;
    v_expected_account_version bigint;
    v_order_data jsonb;
    v_snapshot jsonb;
    v_order public.orders%ROWTYPE;
    v_old_order public.orders%ROWTYPE;
    v_account public.trading_accounts%ROWTYPE;
    v_instrument public.instruments%ROWTYPE;
    v_receipt public.order_events%ROWTYPE;
    v_balance numeric(24,8);
    v_equity numeric(24,8);
    v_floating_pnl numeric(24,8);
    v_used_margin numeric(24,8);
    v_free_margin numeric(24,8);
    v_pending_margin numeric(24,8);
    v_margin_level numeric(24,8);
    v_expected_balance numeric(24,8);
    v_expected_used_margin numeric(24,8);
    v_expected_pending_margin numeric(24,8);
    v_expected_equity numeric(24,8);
    v_expected_free_margin numeric(24,8);
    v_expected_margin_level numeric(24,8);
    v_expected_order_margin numeric(24,8);
    v_expected_commission numeric(24,8);
    v_result jsonb;
BEGIN
    IF p_sync_payload IS NULL OR pg_catalog.jsonb_typeof(p_sync_payload) <> 'object'
       OR NOT (p_sync_payload ?& ARRAY[
           'request_id','user_id','account_id','expected_account_version',
           'order','account_snapshot'
       ]) THEN
        RAISE EXCEPTION 'Pending-fill sync payload is incomplete';
    END IF;

    IF pg_catalog.jsonb_typeof(p_sync_payload->'request_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'user_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_id') <> 'string'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'expected_account_version') <> 'number'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'order') <> 'object'
       OR pg_catalog.jsonb_typeof(p_sync_payload->'account_snapshot') <> 'object' THEN
        RAISE EXCEPTION 'Pending-fill sync payload has invalid field types';
    END IF;

    v_request_id := (p_sync_payload->>'request_id')::uuid;
    v_user_id := (p_sync_payload->>'user_id')::uuid;
    v_account_id := (p_sync_payload->>'account_id')::uuid;
    v_expected_account_version := (p_sync_payload->>'expected_account_version')::bigint;
    v_order_data := p_sync_payload->'order';
    v_snapshot := p_sync_payload->'account_snapshot';

    IF v_request_id IS NULL OR v_user_id IS NULL OR v_account_id IS NULL
       OR v_expected_account_version < 1
       OR NOT (v_order_data ?& ARRAY[
           'id','account_id','user_id','symbol','side','order_type','size',
           'status','pending_price','entry_price','take_profit','stop_loss',
           'leverage','margin','commission','pnl','version','filled_at'
       ])
       OR NOT (v_snapshot ?& ARRAY[
           'balance','equity','floating_pnl','used_margin',
           'free_margin','pending_margin','margin_level'
       ]) THEN
        RAISE EXCEPTION 'Pending-fill sync identity or required fields are invalid';
    END IF;

    IF pg_catalog.jsonb_typeof(v_snapshot->'balance') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'equity') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'floating_pnl') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'used_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'free_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'pending_margin') <> 'number'
       OR pg_catalog.jsonb_typeof(v_snapshot->'margin_level') NOT IN ('number','null') THEN
        RAISE EXCEPTION 'Pending-fill account snapshot contains invalid values';
    END IF;

    v_order := pg_catalog.jsonb_populate_record(NULL::public.orders, v_order_data);
    IF v_order.id IS NULL OR v_order.account_id IS DISTINCT FROM v_account_id
       OR v_order.user_id IS DISTINCT FROM v_user_id THEN
        RAISE EXCEPTION 'Pending-fill order identity is invalid';
    END IF;

    v_balance := (v_snapshot->>'balance')::numeric;
    v_equity := (v_snapshot->>'equity')::numeric;
    v_floating_pnl := (v_snapshot->>'floating_pnl')::numeric;
    v_used_margin := (v_snapshot->>'used_margin')::numeric;
    v_free_margin := (v_snapshot->>'free_margin')::numeric;
    v_pending_margin := (v_snapshot->>'pending_margin')::numeric;
    IF v_snapshot->'margin_level' = 'null'::jsonb THEN
        v_margin_level := NULL;
    ELSE
        v_margin_level := (v_snapshot->>'margin_level')::numeric;
    END IF;

    -- Idempotency receipt lookup. This table is not an order-ingress queue.
    SELECT * INTO v_receipt
    FROM public.order_events
    WHERE request_id = v_request_id;

    IF FOUND THEN
        IF v_receipt.user_id = v_user_id
           AND v_receipt.order_id = v_order.id
           AND v_receipt.event_type = 'pending_fill'
           AND v_receipt.payload = p_sync_payload
           AND v_receipt.status = 'completed' THEN
            RETURN v_receipt.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different sync data';
    END IF;

    -- Global lock order: Account -> Order -> Receipt.
    SELECT * INTO v_account
    FROM public.trading_accounts
    WHERE id = v_account_id AND user_id = v_user_id
    FOR UPDATE;

    IF NOT FOUND OR NOT v_account.is_active
       OR v_account.liquidation_status <> 'active' THEN
        RAISE EXCEPTION 'Trading account is unavailable for pending fill';
    END IF;

    IF v_account.account_version <> v_expected_account_version THEN
        RAISE EXCEPTION 'Account version conflict: expected %, current %',
            v_expected_account_version, v_account.account_version;
    END IF;

    SELECT * INTO v_old_order
    FROM public.orders
    WHERE id = v_order.id
      AND account_id = v_account_id
      AND user_id = v_user_id
    FOR UPDATE;

    IF NOT FOUND OR v_old_order.status <> 'pending'
       OR v_order.status <> 'open'
       OR v_order.version <> v_old_order.version + 1 THEN
        RAISE EXCEPTION 'Pending-fill order transition or version is invalid';
    END IF;

    IF v_order.symbol IS DISTINCT FROM v_old_order.symbol
       OR v_order.side IS DISTINCT FROM v_old_order.side
       OR v_order.order_type IS DISTINCT FROM v_old_order.order_type
       OR v_order.size IS DISTINCT FROM v_old_order.size
       OR v_order.leverage IS DISTINCT FROM v_old_order.leverage
       OR v_order.client_request_id IS DISTINCT FROM v_old_order.client_request_id
       OR v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
       OR v_order.take_profit IS DISTINCT FROM v_old_order.take_profit
       OR v_order.stop_loss IS DISTINCT FROM v_old_order.stop_loss
       OR v_order.exit_price IS NOT NULL
       OR v_order.closed_at IS NOT NULL
       OR v_order.close_reason IS NOT NULL
       OR v_order.cancel_reason IS NOT NULL
       OR v_order.reject_reason IS NOT NULL
       OR v_order.liquidation_id IS DISTINCT FROM v_old_order.liquidation_id
       OR v_order.execution_request_id IS NULL
       OR v_order.filled_at IS NULL
       OR v_order.entry_price IS NULL
       OR v_order.entry_price <= 0
       OR v_order.pnl <> 0 THEN
        RAISE EXCEPTION 'Pending-fill result changed immutable fields or is incomplete';
    END IF;

    SELECT * INTO v_instrument
    FROM public.instruments
    WHERE symbol = v_order.symbol;

    IF NOT FOUND OR NOT v_instrument.enabled THEN
        RAISE EXCEPTION 'Pending-fill instrument is missing or disabled';
    END IF;

    IF v_order.size < v_instrument.min_size
       OR v_order.size > v_instrument.max_size
       OR pg_catalog.mod(v_order.size-v_instrument.min_size,v_instrument.step_size) <> 0
       OR v_order.leverage <> v_account.leverage THEN
        RAISE EXCEPTION 'Pending-fill size or leverage is invalid';
    END IF;

    IF v_order.entry_price <> pg_catalog.round(v_order.entry_price,v_instrument.price_precision) THEN
        RAISE EXCEPTION 'Pending-fill entry price violates instrument precision';
    END IF;

    v_expected_order_margin := pg_catalog.round(
        v_order.size*v_instrument.contract_size*v_order.entry_price/v_order.leverage,8);
    v_expected_commission := pg_catalog.round(
        (v_order.size/v_instrument.step_size)*0.40,8);

    IF v_order.margin IS DISTINCT FROM v_expected_order_margin
       OR v_order.commission IS DISTINCT FROM v_expected_commission THEN
        RAISE EXCEPTION 'Pending-fill margin or commission is invalid';
    END IF;

    v_expected_balance := v_account.balance-v_expected_commission;
    v_expected_used_margin := v_account.used_margin+v_expected_order_margin;
    v_expected_pending_margin := v_account.pending_margin-v_old_order.margin;

    IF v_expected_pending_margin < 0
       OR v_balance IS DISTINCT FROM v_expected_balance
       OR v_used_margin IS DISTINCT FROM v_expected_used_margin
       OR v_pending_margin IS DISTINCT FROM v_expected_pending_margin THEN
        RAISE EXCEPTION 'Pending-fill account deltas do not match the order transition';
    END IF;

    IF v_balance < 0 OR v_used_margin < 0 OR v_pending_margin < 0 THEN
        RAISE EXCEPTION 'Pending-fill account amounts cannot be negative';
    END IF;

    v_expected_equity := v_balance+v_floating_pnl;
    v_expected_free_margin := v_expected_equity-v_used_margin-v_pending_margin;

    IF v_equity IS DISTINCT FROM v_expected_equity
       OR v_free_margin IS DISTINCT FROM v_expected_free_margin THEN
        RAISE EXCEPTION 'Pending-fill equity or free margin is invalid';
    END IF;

    IF v_used_margin = 0 THEN
        IF v_margin_level IS NOT NULL THEN
            RAISE EXCEPTION 'Margin level must be NULL when used margin is zero';
        END IF;
    ELSE
        v_expected_margin_level := pg_catalog.round(v_equity/v_used_margin*100,8);
        IF v_margin_level IS DISTINCT FROM v_expected_margin_level THEN
            RAISE EXCEPTION 'Pending-fill margin level is invalid';
        END IF;
    END IF;

    UPDATE public.orders SET
        status='open',
        entry_price=v_order.entry_price,
        margin=v_order.margin,
        commission=v_order.commission,
        pnl=0,
        version=v_order.version,
        filled_at=v_order.filled_at,
        execution_request_id=v_order.execution_request_id
    WHERE id=v_order.id;

    UPDATE public.trading_accounts SET
        balance=v_balance,
        equity=v_equity,
        floating_pnl=v_floating_pnl,
        used_margin=v_used_margin,
        free_margin=v_free_margin,
        pending_margin=v_pending_margin,
        margin_level=v_margin_level,
        account_version=account_version+1
    WHERE id=v_account_id;

    IF v_account.balance IS DISTINCT FROM v_balance THEN
        INSERT INTO public.balance_history(
            user_id,account_id,old_balance,new_balance,changed_by,reason,order_id,request_id
        ) VALUES (
            v_user_id,v_account_id,v_account.balance,v_balance,NULL,
            'engine_order_pending_fill',v_order.id,v_request_id
        );
    END IF;

    v_result := pg_catalog.jsonb_build_object(
        'request_id',v_request_id,
        'order_id',v_order.id,
        'event_type','pending_fill',
        'order_status','open',
        'account_version',v_account.account_version+1,
        'account_snapshot',v_snapshot,
        'idempotent',false
    );

    INSERT INTO public.order_events(
        request_id,user_id,order_id,event_type,payload,status,attempts,max_attempts,
        result,created_at,updated_at,completed_at
    ) VALUES (
        v_request_id,v_user_id,v_order.id,'pending_fill',p_sync_payload,'completed',
        1,1,v_result,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
    );

    RETURN v_result;
END;
$function$
;

-- public.sync_profile_email_v2()
CREATE OR REPLACE FUNCTION public.sync_profile_email_v2()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
begin
  update public.profiles set email=new.email
  where id=new.id and email is distinct from new.email;
  return new;
end;
$function$
;

-- public.validate_local_first_order_transition_v1()
CREATE OR REPLACE FUNCTION public.validate_local_first_order_transition_v1()
 RETURNS trigger
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
DECLARE
  v_contract_size numeric(20,4);
  v_step_size numeric(12,4);
  v_min_size numeric(12,4);
  v_max_size numeric(12,4);
  v_precision smallint;
  v_expected_margin numeric(24,8);
  v_expected_commission numeric(24,8);
  v_expected_pnl numeric(24,8);
BEGIN
  SELECT contract_size,step_size,min_size,max_size,price_precision
    INTO v_contract_size,v_step_size,v_min_size,v_max_size,v_precision
  FROM public.instruments WHERE symbol=NEW.symbol;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Order instrument does not exist';
  END IF;

  IF NEW.size < v_min_size OR NEW.size > v_max_size
     OR pg_catalog.mod(NEW.size-v_min_size,v_step_size) <> 0 THEN
    RAISE EXCEPTION 'Order size violates instrument limits';
  END IF;

  IF (NEW.pending_price IS NOT NULL AND NEW.pending_price <> pg_catalog.round(NEW.pending_price,v_precision))
     OR (NEW.entry_price IS NOT NULL AND NEW.entry_price <> pg_catalog.round(NEW.entry_price,v_precision))
     OR (NEW.exit_price IS NOT NULL AND NEW.exit_price <> pg_catalog.round(NEW.exit_price,v_precision))
     OR (NEW.take_profit IS NOT NULL AND NEW.take_profit <> pg_catalog.round(NEW.take_profit,v_precision))
     OR (NEW.stop_loss IS NOT NULL AND NEW.stop_loss <> pg_catalog.round(NEW.stop_loss,v_precision)) THEN
    RAISE EXCEPTION 'Order price violates instrument precision';
  END IF;

  IF TG_OP='INSERT' THEN
    IF NEW.version <> 1 THEN
      RAISE EXCEPTION 'New order version must be 1';
    END IF;
    IF NEW.status='open' THEN
      IF NEW.order_type <> 'market' OR NEW.entry_price IS NULL THEN
        RAISE EXCEPTION 'An immediately open order must be a market order with entry price';
      END IF;
      v_expected_margin := pg_catalog.round(
        NEW.size*v_contract_size*NEW.entry_price/NEW.leverage,8);
      v_expected_commission := pg_catalog.round((NEW.size/v_step_size)*0.40,8);
    ELSIF NEW.status='pending' THEN
      IF NEW.order_type NOT IN ('limit','stop') OR NEW.pending_price IS NULL
         OR NEW.entry_price IS NOT NULL THEN
        RAISE EXCEPTION 'Pending order requires a limit/stop type and pending price';
      END IF;
      v_expected_margin := pg_catalog.round(
        NEW.size*v_contract_size*NEW.pending_price/NEW.leverage,8);
      v_expected_commission := 0;
    ELSIF NEW.status='rejected' THEN
      IF NEW.reject_reason IS NULL THEN
        RAISE EXCEPTION 'Rejected order requires reject reason';
      END IF;
      v_expected_margin := 0;
      v_expected_commission := 0;
    ELSE
      RAISE EXCEPTION 'A new order cannot start in a terminal state';
    END IF;
    IF NEW.margin IS DISTINCT FROM v_expected_margin
       OR NEW.commission IS DISTINCT FROM v_expected_commission THEN
      RAISE EXCEPTION 'New order margin or commission violates trading contract';
    END IF;
    RETURN NEW;
  END IF;

  IF NEW.version <> OLD.version+1 THEN
    RAISE EXCEPTION 'Order version must increase by exactly one';
  END IF;
  IF NEW.id IS DISTINCT FROM OLD.id
     OR NEW.account_id IS DISTINCT FROM OLD.account_id
     OR NEW.user_id IS DISTINCT FROM OLD.user_id
     OR NEW.symbol IS DISTINCT FROM OLD.symbol
     OR NEW.side IS DISTINCT FROM OLD.side
     OR NEW.order_type IS DISTINCT FROM OLD.order_type
     OR NEW.leverage IS DISTINCT FROM OLD.leverage
     OR NEW.client_request_id IS DISTINCT FROM OLD.client_request_id THEN
    RAISE EXCEPTION 'Order identity and execution terms are immutable';
  END IF;

  IF OLD.status='open' AND NEW.status='open' THEN
    IF NEW.size IS DISTINCT FROM OLD.size
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS DISTINCT FROM OLD.exit_price
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl IS DISTINCT FROM OLD.pnl
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS DISTINCT FROM OLD.closed_at
       OR NEW.close_reason IS DISTINCT FROM OLD.close_reason
       OR NEW.cancel_reason IS DISTINCT FROM OLD.cancel_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason
       OR NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Open-order modification may change only SL/TP';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='pending' THEN
    IF NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS DISTINCT FROM OLD.exit_price
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl IS DISTINCT FROM OLD.pnl
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS DISTINCT FROM OLD.closed_at
       OR NEW.close_reason IS DISTINCT FROM OLD.close_reason
       OR NEW.cancel_reason IS DISTINCT FROM OLD.cancel_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason
       OR NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Pending-order modification changed immutable execution fields';
    END IF;
    v_expected_margin := pg_catalog.round(
      NEW.size*v_contract_size*NEW.pending_price/NEW.leverage,8);
    IF NEW.margin IS DISTINCT FROM v_expected_margin OR NEW.commission <> 0 THEN
      RAISE EXCEPTION 'Modified pending-order margin or commission is invalid';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='cancelled' THEN
    IF NEW.cancel_reason IS NULL
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS DISTINCT FROM OLD.exit_price
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl IS DISTINCT FROM OLD.pnl
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS DISTINCT FROM OLD.closed_at
       OR NEW.close_reason IS DISTINCT FROM OLD.close_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Cancellation changed immutable pending-order fields';
    END IF;
    IF NEW.cancel_reason <> 'liquidation'
       AND NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id THEN
      RAISE EXCEPTION 'Normal cancellation cannot change liquidation id';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='rejected' THEN
    IF NEW.reject_reason IS DISTINCT FROM 'insufficient_margin'
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.exit_price IS NOT NULL
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.pnl <> 0
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.closed_at IS NOT NULL
       OR NEW.close_reason IS NOT NULL
       OR NEW.cancel_reason IS NOT NULL
       OR NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id
       OR NEW.execution_request_id IS DISTINCT FROM OLD.execution_request_id THEN
      RAISE EXCEPTION 'Rejected pending order changed immutable execution fields';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='open' AND NEW.status='closed' THEN
    IF NEW.exit_price IS NULL OR NEW.closed_at IS NULL
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.close_reason IS NULL
       OR NEW.close_reason NOT IN ('manual','take_profit','stop_loss','liquidation')
       OR NEW.entry_price IS DISTINCT FROM OLD.entry_price
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.margin IS DISTINCT FROM OLD.margin
       OR NEW.commission IS DISTINCT FROM OLD.commission
       OR NEW.filled_at IS DISTINCT FROM OLD.filled_at
       OR NEW.cancel_reason IS DISTINCT FROM OLD.cancel_reason
       OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason THEN
      RAISE EXCEPTION 'Close changed immutable open-order fields';
    END IF;
    v_expected_pnl := pg_catalog.round(
      (CASE WHEN OLD.side='buy'
        THEN NEW.exit_price-OLD.entry_price
        ELSE OLD.entry_price-NEW.exit_price
      END) * OLD.size * v_contract_size,8);
    IF NEW.pnl IS DISTINCT FROM v_expected_pnl THEN
      RAISE EXCEPTION 'Realized PnL does not match the trading contract';
    END IF;
    IF NEW.close_reason <> 'liquidation'
       AND NEW.liquidation_id IS DISTINCT FROM OLD.liquidation_id THEN
      RAISE EXCEPTION 'Normal close cannot change liquidation id';
    END IF;
    RETURN NEW;

  ELSIF OLD.status='pending' AND NEW.status='open' THEN
    IF NEW.entry_price IS NULL OR NEW.filled_at IS NULL
       OR NEW.size IS DISTINCT FROM OLD.size
       OR NEW.exit_price IS NOT NULL OR NEW.closed_at IS NOT NULL
       OR NEW.pending_price IS DISTINCT FROM OLD.pending_price
       OR NEW.take_profit IS DISTINCT FROM OLD.take_profit
       OR NEW.stop_loss IS DISTINCT FROM OLD.stop_loss
       OR NEW.pnl <> 0 OR NEW.close_reason IS NOT NULL
       OR NEW.cancel_reason IS NOT NULL OR NEW.reject_reason IS NOT NULL THEN
      RAISE EXCEPTION 'Pending fill result is incomplete or invalid';
    END IF;
    v_expected_margin := pg_catalog.round(
      NEW.size*v_contract_size*NEW.entry_price/NEW.leverage,8);
    v_expected_commission := pg_catalog.round((NEW.size/v_step_size)*0.40,8);
    IF NEW.margin IS DISTINCT FROM v_expected_margin
       OR NEW.commission IS DISTINCT FROM v_expected_commission THEN
      RAISE EXCEPTION 'Pending fill margin or commission is invalid';
    END IF;
    RETURN NEW;
  END IF;

  RAISE EXCEPTION 'Unsupported order state transition: % -> %',OLD.status,NEW.status;
END;
$function$
;
