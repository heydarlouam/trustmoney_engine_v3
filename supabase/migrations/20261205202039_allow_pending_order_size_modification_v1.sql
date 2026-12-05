-- Permit Engine-authorized size and entry-price changes only while an order is pending.
DO $migration$
DECLARE
    v_definition text;
    v_old text;
    v_new text;
    v_count integer;
BEGIN
    SELECT pg_catalog.pg_get_functiondef(
        'public.sync_engine_order_result_v1(jsonb)'::regprocedure
    ) INTO v_definition;

    v_old := E'OR v_order.size IS DISTINCT FROM v_old_order.size\n           OR v_order.leverage';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one immutable-size guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,'OR v_order.leverage');

    v_old := E'IF v_old_order.status = ''open'' THEN\n                IF v_order.pending_price';
    v_new := E'IF v_old_order.status = ''open'' THEN\n                IF v_order.size IS DISTINCT FROM v_old_order.size THEN\n                    RAISE EXCEPTION ''Open-order modification cannot change size'';\n                END IF;\n                IF v_order.pending_price';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one open-order modification guard, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := E'ELSE\n                IF v_order.pending_price IS NULL THEN';
    v_new := E'ELSE\n                IF v_order.size < v_instrument.min_size\n                   OR v_order.size > v_instrument.max_size\n                   OR pg_catalog.mod(v_order.size-v_instrument.min_size,v_instrument.step_size) <> 0 THEN\n                    RAISE EXCEPTION ''Modified pending-order size violates instrument limits'';\n                END IF;\n                IF v_order.pending_price IS NULL THEN';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one pending-order modification branch, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    v_old := 'status=v_order.status,pending_price=v_order.pending_price,';
    v_new := 'status=v_order.status,size=v_order.size,pending_price=v_order.pending_price,';
    v_count := (
        pg_catalog.length(v_definition)-pg_catalog.length(pg_catalog.replace(v_definition,v_old,''))
    ) / pg_catalog.length(v_old);
    IF v_count <> 1 THEN
        RAISE EXCEPTION 'Expected one order update statement, found %', v_count;
    END IF;
    v_definition := pg_catalog.replace(v_definition,v_old,v_new);

    EXECUTE v_definition;
END;
$migration$;
