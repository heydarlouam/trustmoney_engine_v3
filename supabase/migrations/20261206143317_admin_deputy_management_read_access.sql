-- Admin and Deputy share management read visibility; Deputy remains read-only.
-- No table writes or financial mutation permissions are granted by this migration.

BEGIN;

CREATE OR REPLACE FUNCTION private.is_active_management_viewer_v1()
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
SET row_security = off
AS $function$
  SELECT EXISTS (
    SELECT 1
    FROM public.profiles AS p
    WHERE p.id = auth.uid()
      AND p.is_active = true
      AND p.role IN ('admin', 'deputy')
  );
$function$;

REVOKE ALL ON FUNCTION private.is_active_management_viewer_v1() FROM PUBLIC;
REVOKE ALL ON FUNCTION private.is_active_management_viewer_v1() FROM anon;
GRANT EXECUTE ON FUNCTION private.is_active_management_viewer_v1() TO authenticated;

-- Preserve each user's existing own-row visibility and extend read-only
-- visibility to active Admin and Deputy accounts.
DROP POLICY IF EXISTS profiles_select_management ON public.profiles;
CREATE POLICY profiles_select_management
ON public.profiles
FOR SELECT
TO authenticated
USING (private.is_active_management_viewer_v1());

DROP POLICY IF EXISTS trading_accounts_select_management ON public.trading_accounts;
CREATE POLICY trading_accounts_select_management
ON public.trading_accounts
FOR SELECT
TO authenticated
USING (private.is_active_management_viewer_v1());

DROP POLICY IF EXISTS orders_select_management ON public.orders;
CREATE POLICY orders_select_management
ON public.orders
FOR SELECT
TO authenticated
USING (private.is_active_management_viewer_v1());

DROP POLICY IF EXISTS balance_history_select_management ON public.balance_history;
CREATE POLICY balance_history_select_management
ON public.balance_history
FOR SELECT
TO authenticated
USING (private.is_active_management_viewer_v1());

-- Event queues/results are visible to Admin and Deputy, but not ordinary users.
GRANT SELECT ON TABLE public.financial_events TO authenticated;
GRANT SELECT ON TABLE public.order_events TO authenticated;
GRANT SELECT ON TABLE public.liquidation_events TO authenticated;

DROP POLICY IF EXISTS financial_events_select_management ON public.financial_events;
CREATE POLICY financial_events_select_management
ON public.financial_events
FOR SELECT
TO authenticated
USING (private.is_active_management_viewer_v1());

DROP POLICY IF EXISTS order_events_select_management ON public.order_events;
CREATE POLICY order_events_select_management
ON public.order_events
FOR SELECT
TO authenticated
USING (private.is_active_management_viewer_v1());

DROP POLICY IF EXISTS liquidation_events_select_management ON public.liquidation_events;
CREATE POLICY liquidation_events_select_management
ON public.liquidation_events
FOR SELECT
TO authenticated
USING (private.is_active_management_viewer_v1());

COMMIT;
