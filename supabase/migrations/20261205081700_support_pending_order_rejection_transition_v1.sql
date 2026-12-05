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
     OR NEW.size IS DISTINCT FROM OLD.size
     OR NEW.leverage IS DISTINCT FROM OLD.leverage
     OR NEW.client_request_id IS DISTINCT FROM OLD.client_request_id THEN
    RAISE EXCEPTION 'Order identity and execution terms are immutable';
  END IF;

  IF OLD.status='open' AND NEW.status='open' THEN
    IF NEW.pending_price IS DISTINCT FROM OLD.pending_price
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

