-- =============================================================================
-- Cobros saldados FUERA del sistema (p. ej. matrículas pagadas antes de usar la app)
--
-- Buenas prácticas:
--   * No se inventa un pago: fact_pagos sigue siendo solo dinero recibido y
--     registrado en el sistema, así los reportes de recaudación no se inflan.
--   * No se "anula" el cargo: anulado = exonerado (beca/retiro), que es otra cosa.
--   * Queda auditado: quién, cuándo y por qué. Es reversible.
--
-- v_estado_cargos: un cargo saldado fuera del sistema figura 'pagado' con saldo 0;
-- la columna `pagado` sigue sumando solo pagos reales. Se agrega la columna
-- saldado_fuera_sistema AL FINAL (CREATE OR REPLACE VIEW solo permite agregar).
-- =============================================================================

ALTER TABLE public.fact_cargos
  ADD COLUMN IF NOT EXISTS saldado_fuera_sistema boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS saldado_fuera_en      timestamptz,
  ADD COLUMN IF NOT EXISTS saldado_fuera_por     uuid REFERENCES public.dim_usuario(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS saldado_fuera_motivo  text;

COMMENT ON COLUMN public.fact_cargos.saldado_fuera_sistema IS
  'El cobro se pagó fuera del sistema (ej. matrícula pagada antes de usar la app). No genera ingreso en fact_pagos.';

CREATE OR REPLACE VIEW public.v_estado_cargos
WITH (security_invoker = true) AS
SELECT c.id AS cargo_id,
       c.jugador_id,
       c.concepto_id,
       c.fk_tiempo_periodo,
       c.monto,
       COALESCE(sum(p.monto), 0::numeric) AS pagado,
       CASE WHEN c.saldado_fuera_sistema THEN 0::numeric
            ELSE c.monto - COALESCE(sum(p.monto), 0::numeric) END AS saldo,
       CASE
         WHEN c.saldado_fuera_sistema THEN 'pagado'::text
         WHEN COALESCE(sum(p.monto), 0::numeric) >= c.monto THEN 'pagado'::text
         WHEN COALESCE(sum(p.monto), 0::numeric) > 0::numeric THEN 'parcial'::text
         ELSE 'pendiente'::text
       END AS estado,
       c.saldado_fuera_sistema
  FROM public.fact_cargos c
  LEFT JOIN public.fact_pagos p
         ON p.jugador_id = c.jugador_id
        AND p.concepto_id = c.concepto_id
        AND p.fk_tiempo_periodo = c.fk_tiempo_periodo
 WHERE NOT c.anulado
 GROUP BY c.id, c.jugador_id, c.concepto_id, c.fk_tiempo_periodo, c.monto, c.saldado_fuera_sistema;
