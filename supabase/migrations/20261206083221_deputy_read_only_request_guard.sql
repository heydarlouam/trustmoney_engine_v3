-- Deputy is a read-only management role: block self-service financial
-- mutations and prevent Engine trading eligibility for Deputy accounts.
DO $migration$
DECLARE
    v_definition text;
    v_old text;
    v_new text;
BEGIN
    v_old := $old$
    IF NOT FOUND OR NOT v_profile.is_active THEN
        RAISE EXCEPTION 'User profile is unavailable';
    END IF;
$old$;
    v_new := $new$
    IF NOT FOUND OR NOT v_profile.is_active THEN
        RAISE EXCEPTION 'User profile is unavailable';
    END IF;
    IF v_profile.role = 'deputy' THEN
        RAISE EXCEPTION 'Deputy role is read-only';
    END IF;
$new$;

    v_definition := pg_catalog.pg_get_functiondef(
        'private.request_deposit_v1(uuid,numeric,uuid,text)'::regprocedure
    );
    IF pg_catalog.strpos(v_definition, v_old) = 0 THEN
        RAISE EXCEPTION 'Unexpected deposit-request authorization definition';
    END IF;
    EXECUTE pg_catalog.replace(v_definition, v_old, v_new);

    v_definition := pg_catalog.pg_get_functiondef(
        'private.request_withdrawal_v1(uuid,numeric,text,text)'::regprocedure
    );
    IF pg_catalog.strpos(v_definition, v_old) = 0 THEN
        RAISE EXCEPTION 'Unexpected withdrawal-request authorization definition';
    END IF;
    EXECUTE pg_catalog.replace(v_definition, v_old, v_new);

    v_old := $old$
        AND COALESCE((SELECT a.liquidation_status = 'active' FROM account_row AS a), false)
$old$;
    v_new := $new$
        AND COALESCE((SELECT a.liquidation_status = 'active' FROM account_row AS a), false)
        AND COALESCE((SELECT p.role <> 'deputy' FROM profile_row AS p), false)
$new$;

    v_definition := pg_catalog.pg_get_functiondef(
        'public.engine_bootstrap_account_v1(uuid)'::regprocedure
    );
    IF pg_catalog.strpos(v_definition, v_old) = 0 THEN
        RAISE EXCEPTION 'Unexpected Engine bootstrap trading-eligibility definition';
    END IF;
    EXECUTE pg_catalog.replace(v_definition, v_old, v_new);
END;
$migration$;

DO $verification$
DECLARE
    v_definition text;
BEGIN
    v_definition := pg_catalog.pg_get_functiondef(
        'private.request_deposit_v1(uuid,numeric,uuid,text)'::regprocedure
    );
    IF pg_catalog.strpos(v_definition, 'Deputy role is read-only') = 0 THEN
        RAISE EXCEPTION 'Deputy deposit-request guard was not installed';
    END IF;

    v_definition := pg_catalog.pg_get_functiondef(
        'private.request_withdrawal_v1(uuid,numeric,text,text)'::regprocedure
    );
    IF pg_catalog.strpos(v_definition, 'Deputy role is read-only') = 0 THEN
        RAISE EXCEPTION 'Deputy withdrawal-request guard was not installed';
    END IF;

    v_definition := pg_catalog.pg_get_functiondef(
        'public.engine_bootstrap_account_v1(uuid)'::regprocedure
    );
    IF pg_catalog.strpos(v_definition, 'p.role <> ''deputy''') = 0 THEN
        RAISE EXCEPTION 'Deputy trading-eligibility guard was not installed';
    END IF;
END;
$verification$;
