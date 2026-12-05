-- Supabase becomes the authority for financial balance mutation.
-- The Engine still claims events and serializes them against local-first orders,
-- but it no longer submits a caller-computed balance/account snapshot.
CREATE OR REPLACE FUNCTION public.engine_apply_financial_event_v1(
    p_request_id uuid,
    p_worker_id text,
    p_expected_account_version bigint,
    p_reject_reason text DEFAULT NULL
)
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
          AND role IN ('admin', 'deputy')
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
              AND role IN ('admin', 'deputy')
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
$function$;

REVOKE ALL ON FUNCTION public.engine_apply_financial_event_v1(uuid, text, bigint, text)
FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.engine_apply_financial_event_v1(uuid, text, bigint, text)
TO service_role;

COMMENT ON FUNCTION public.engine_apply_financial_event_v1(uuid, text, bigint, text)
IS 'Atomically applies financial balance mutations in Supabase; the Engine supplies only event identity, lease owner, account version, and a local-first withdrawal rejection reason.';
