-- Static instrument reference data only.
-- No user, account, order, transaction, wallet, event, or secret data is seeded.
INSERT INTO public.instruments
  (symbol, display_name, kind, min_size, max_size, step_size, price_precision, contract_size, enabled)
VALUES
  ('XAUUSD', 'Gold',       'metal',  0.01, 1.00, 0.01, 2, 100,  true),
  ('XAGUSD', 'Silver',     'metal',  0.01, 1.00, 0.01, 3, 100,  true),
  ('BTCUSD', 'Bitcoin',    'crypto', 0.01, 1.00, 0.01, 2, 1,    true),
  ('ETHUSD', 'Ethereum',   'crypto', 0.01, 1.00, 0.01, 2, 1,    true),
  ('UKOIL',  'UK Oil',     'oil',    0.01, 1.00, 0.01, 3, 1000, true),
  ('USOIL',  'US Oil',     'oil',    0.01, 1.00, 0.01, 3, 1000, true),
  ('US30',   'Dow Jones 30','index', 0.01, 1.00, 0.01, 2, 1,    true)
ON CONFLICT (symbol) DO UPDATE SET
  display_name = EXCLUDED.display_name,
  kind = EXCLUDED.kind,
  min_size = EXCLUDED.min_size,
  max_size = EXCLUDED.max_size,
  step_size = EXCLUDED.step_size,
  price_precision = EXCLUDED.price_precision,
  contract_size = EXCLUDED.contract_size,
  enabled = EXCLUDED.enabled;
