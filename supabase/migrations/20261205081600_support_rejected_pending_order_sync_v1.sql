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
        IF v_event.user_id = v_user_id AND v_event.event_type = v_event_type
           AND v_event.order_id = v_order_id AND v_event.payload = p_sync_payload
           AND v_event.status = 'completed' THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different synchronized data';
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
        IF v_event.user_id = v_user_id AND v_event.event_type = v_event_type
           AND v_event.order_id = v_order_id AND v_event.payload = p_sync_payload
           AND v_event.status = 'completed' THEN
            RETURN v_event.result || pg_catalog.jsonb_build_object('idempotent', true);
        END IF;
        RAISE EXCEPTION 'Request ID already used with different synchronized data';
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
           OR v_order.size IS DISTINCT FROM v_old_order.size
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
                IF v_order.pending_price IS DISTINCT FROM v_old_order.pending_price
                   OR v_order.margin IS DISTINCT FROM v_old_order.margin THEN
                    RAISE EXCEPTION 'Open-order modification cannot change pending price or margin';
                END IF;
                v_expected_used_margin := v_account.used_margin;
                v_expected_pending_margin := v_account.pending_margin;
            ELSE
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
            status=v_order.status,pending_price=v_order.pending_price,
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

    INSERT INTO public.order_events(
        request_id,user_id,order_id,event_type,payload,status,attempts,max_attempts,
        result,created_at,updated_at,completed_at
    ) VALUES (
        v_request_id,v_user_id,v_order_id,v_event_type,p_sync_payload,'completed',
        1,1,v_result,pg_catalog.now(),pg_catalog.now(),pg_catalog.now()
    );
    RETURN v_result;
END;
$function$

