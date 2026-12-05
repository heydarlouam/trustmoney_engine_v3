-- Allow size changes only for pending -> pending modifications in the local-first order guard.
DO $migration$
DECLARE
    v_definition text;
    v_old text;
    v_new text;
    v_count integer;
BEGIN
    SELECT pg_catalog.pg_get_functiondef(
        'public.validate_local_first_order_transition_v1()'::regprocedure
    ) INTO v_definition;

    v_old := E'OR NEW.order_type IS DISTINCT FROM OLD.order_type\n     OR NEW.size IS DISTINCT FROM OLD.size\n     OR NEW.leverage';
    v_new := E'OR NEW.order_type IS DISTINCT FROM OLD.order_type\n     OR NEW.leverage';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one global size immutability guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := E'IF OLD.status=''open'' AND NEW.status=''open'' THEN\n    IF NEW.pending_price';
    v_new := E'IF OLD.status=''open'' AND NEW.status=''open'' THEN\n    IF NEW.size IS DISTINCT FROM OLD.size\n       OR NEW.pending_price';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one open-order guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := E'IF NEW.cancel_reason IS NULL\n       OR NEW.pending_price';
    v_new := E'IF NEW.cancel_reason IS NULL\n       OR NEW.size IS DISTINCT FROM OLD.size\n       OR NEW.pending_price';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one pending-cancel guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := E'IF NEW.reject_reason IS DISTINCT FROM ''insufficient_margin''\n       OR NEW.pending_price';
    v_new := E'IF NEW.reject_reason IS DISTINCT FROM ''insufficient_margin''\n       OR NEW.size IS DISTINCT FROM OLD.size\n       OR NEW.pending_price';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one pending-reject guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := E'IF NEW.exit_price IS NULL OR NEW.closed_at IS NULL\n       OR NEW.close_reason IS NULL';
    v_new := E'IF NEW.exit_price IS NULL OR NEW.closed_at IS NULL\n       OR NEW.size IS DISTINCT FROM OLD.size\n       OR NEW.close_reason IS NULL';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one open-close guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := E'IF NEW.entry_price IS NULL OR NEW.filled_at IS NULL\n       OR NEW.exit_price IS NOT NULL';
    v_new := E'IF NEW.entry_price IS NULL OR NEW.filled_at IS NULL\n       OR NEW.size IS DISTINCT FROM OLD.size\n       OR NEW.exit_price IS NOT NULL';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one pending-fill guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    EXECUTE v_definition;
END;
$migration$;
