CREATE OR REPLACE FUNCTION public.engine_claim_financial_events_v1(
    p_worker_id text,
    p_batch_size integer DEFAULT 10,
    p_lease_seconds integer DEFAULT 60
)
RETURNS SETOF public.financial_events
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
$function$;

REVOKE ALL ON FUNCTION public.engine_claim_financial_events_v1(text, integer, integer)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.engine_claim_financial_events_v1(text, integer, integer)
    TO service_role;
