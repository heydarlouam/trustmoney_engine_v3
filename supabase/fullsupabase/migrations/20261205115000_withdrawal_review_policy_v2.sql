-- Withdrawal policy V2: reject active exposure at request time, allow
-- trading during review, and require a flat account only when the admin rejects.
-- No tables are added. Account -> Transaction -> Event lock order is preserved.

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

    -- The account row lock serializes this check with Engine order-sync RPCs.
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

    RETURN jsonb_build_object(
        'transaction_id',v_transaction_id,'request_id',p_request_id,
        'status','pending','engine_processing_required',true,'idempotent',false
    );
END;
$function$;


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
BEGIN
    IF v_admin_id IS NULL OR p_transaction_id IS NULL OR p_request_id IS NULL
       OR p_decision IS NULL OR p_decision NOT IN ('approve','reject') THEN
        RAISE EXCEPTION 'Admin review parameters are invalid';
    END IF;

    SELECT role INTO v_admin_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_admin_role IS NULL OR v_admin_role NOT IN ('admin','deputy') THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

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

    IF v_tx.type='withdraw' AND v_tx.applied_at IS NULL THEN
        RAISE EXCEPTION 'Withdrawal must be processed by Engine before admin review';
    END IF;

    IF v_tx.type='withdraw' AND p_decision='reject' AND EXISTS (
        SELECT 1 FROM public.orders
        WHERE account_id=v_account.id AND user_id=v_tx.user_id
          AND status IN ('open','pending')
    ) THEN
        RAISE EXCEPTION 'A withdrawal can be rejected only when the account has no open positions or pending orders.';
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

    RETURN jsonb_build_object(
        'transaction_id',v_tx.id,'request_id',p_request_id,
        'event_type',v_event_type,'status','queued_for_engine'
    );
END;
$function$;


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
BEGIN
    IF v_admin_id IS NULL OR p_request_id IS NULL THEN
        RAISE EXCEPTION 'Admin retry parameters are invalid';
    END IF;

    SELECT role INTO v_role FROM public.profiles
    WHERE id=v_admin_id AND is_active=true;
    IF v_role IS NULL OR v_role NOT IN ('admin','deputy') THEN
        RAISE EXCEPTION 'Active admin role is required';
    END IF;

    -- For withdrawal rejection retries, preserve the same Account -> Transaction
    -- -> Event lock order as admin review and Engine completion.
    SELECT * INTO v_event FROM public.financial_events
    WHERE request_id=p_request_id;
    IF NOT FOUND OR v_event.status <> 'failed' THEN
        RAISE EXCEPTION 'Only failed financial events can be retried';
    END IF;

    IF v_event.event_type='withdrawal_rejection' THEN
        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id;
        IF NOT FOUND OR v_tx.type <> 'withdraw' OR v_tx.status <> 'pending' OR v_tx.applied_at IS NULL THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;

        SELECT * INTO v_account FROM public.trading_accounts
        WHERE user_id=v_tx.user_id FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Withdrawal trading account is unavailable';
        END IF;

        IF EXISTS (
            SELECT 1 FROM public.orders
            WHERE account_id=v_account.id AND user_id=v_tx.user_id
              AND status IN ('open','pending')
        ) THEN
            RAISE EXCEPTION 'A withdrawal can be rejected only when the account has no open positions or pending orders.';
        END IF;

        SELECT * INTO v_tx FROM public.transactions
        WHERE id=v_event.transaction_id FOR UPDATE;
        IF NOT FOUND OR v_tx.status <> 'pending' OR v_tx.applied_at IS NULL THEN
            RAISE EXCEPTION 'Withdrawal transaction is not awaiting rejection';
        END IF;
    END IF;

    SELECT * INTO v_event FROM public.financial_events
    WHERE id=v_event.id FOR UPDATE;
    IF NOT FOUND OR v_event.status <> 'failed' THEN
        RAISE EXCEPTION 'Only failed financial events can be retried';
    END IF;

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
END;
$function$;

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
            v_event.requested_by,'engine_financial_'||v_event.event_type,NULL,v_request_id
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
        'request_id',v_request_id,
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
$function$;
