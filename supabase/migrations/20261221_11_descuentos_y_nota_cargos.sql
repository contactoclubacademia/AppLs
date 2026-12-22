-- =============================================================================
-- MIGRACIÓN: BECAS / DESCUENTOS POR JUGADOR Y NOTA EN LOS CARGOS
-- =============================================================================
-- Descripción:
--   · dim_jugador.descuento_pct: porcentaje de beca/descuento (0-100) que se
--     aplica a la mensualidad al EMITIR cada cargo nuevo. No re-valora cargos ya
--     emitidos (cada cargo congela su monto); para eso se ajusta el cargo puntual.
--   · fact_cargos.nota: explicación libre de un ajuste de monto (beca puntual,
--     descuento por hermano, etc.). El motivo de una ANULACIÓN sigue yendo en
--     motivo_anulacion.
--
-- Idempotente: se puede volver a ejecutar sin romper nada.
-- Fecha: 2026-12-21
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

ALTER TABLE public.dim_jugador
    ADD COLUMN IF NOT EXISTS descuento_pct numeric NOT NULL DEFAULT 0;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'public.dim_jugador'::regclass
           AND conname  = 'chk_jugador_descuento_pct'
    ) THEN
        ALTER TABLE public.dim_jugador
            ADD CONSTRAINT chk_jugador_descuento_pct
            CHECK (descuento_pct >= 0 AND descuento_pct <= 100);
    END IF;
END $$;

COMMENT ON COLUMN public.dim_jugador.descuento_pct IS
    'Beca/descuento (0-100 %) aplicado a la mensualidad al emitir cargos nuevos.';

ALTER TABLE public.fact_cargos
    ADD COLUMN IF NOT EXISTS nota text;

COMMENT ON COLUMN public.fact_cargos.nota IS
    'Motivo del ajuste manual del monto del cargo (beca puntual, descuento, etc.).';

COMMIT;

-- Que PostgREST (API de Supabase) reconozca las columnas nuevas de inmediato
NOTIFY pgrst, 'reload schema';

-- =============================================================================
-- VERIFICACIÓN
-- =============================================================================
-- SELECT column_name, data_type, column_default
--   FROM information_schema.columns
--  WHERE (table_name = 'dim_jugador' AND column_name = 'descuento_pct')
--     OR (table_name = 'fact_cargos' AND column_name = 'nota');
-- SELECT COUNT(*) AS jugadores_con_descuento
--   FROM public.dim_jugador WHERE descuento_pct > 0;
