-- Replace the remaining undeclared local identifier in the financial completion RPC.
DO $migration$
DECLARE
    v_definition text;
    v_old text := 'v_request_id';
    v_new text := 'p_request_id';
    v_occurrences integer;
BEGIN
    SELECT pg_catalog.pg_get_functiondef(
        'public.engine_complete_financial_event_v1(uuid,text,text,text,bigint,jsonb)'::regprocedure
    ) INTO v_definition;

    v_occurrences := (
        pg_catalog.length(v_definition)
        - pg_catalog.length(pg_catalog.replace(v_definition, v_old, ''))
    ) / pg_catalog.length(v_old);

    IF v_occurrences <> 1 THEN
        RAISE EXCEPTION
            'Expected exactly one remaining undeclared request-id reference, found %',
            v_occurrences;
    END IF;

    v_definition := pg_catalog.replace(v_definition, v_old, v_new);
    EXECUTE v_definition;
END;
$migration$;
