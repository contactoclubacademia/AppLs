-- =============================================================================
-- MIGRACIÓN: UN NÚMERO DE OPERACIÓN BANCARIA SOLO PUEDE APROBARSE UNA VEZ
-- =============================================================================
-- Descripción: El mismo comprobante bancario (mismo número de operación) podía
--              aprobarse para dos meses o dos jugadores distintos. La app ya lo
--              bloquea (backend/database.py: aprobar_comprobante), y este
--              índice lo garantiza en la base aunque dos administradores
--              aprueben a la vez.
--
-- Normalización: sin espacios y en minúsculas. Debe coincidir con
--                _normalizar_num_operacion() en backend/database.py.
-- Solo aplica a comprobantes APROBADOS con número no vacío: un rechazado se
-- puede reenviar con el mismo número.
--
-- Diagnóstico previo (2026-12-21, producción): 0 duplicados.
-- Si aparecen duplicados, esta migración ABORTA sin cambiar nada: corrígelos
-- (rechaza o edita el comprobante duplicado) y vuelve a ejecutarla.
--
-- Idempotente: se puede volver a ejecutar.
-- Fecha: 2026-12-21
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

DO $$
DECLARE
    n_dup integer;
BEGIN
    SELECT count(*) INTO n_dup FROM (
        SELECT lower(regexp_replace(num_operacion, '\s', '', 'g'))
        FROM public.fact_comprobantes_pendientes
        WHERE estado = 'aprobado'
          AND btrim(coalesce(num_operacion, '')) <> ''
        GROUP BY 1
        HAVING count(*) > 1
    ) d;

    IF n_dup > 0 THEN
        RAISE EXCEPTION
            'Migración abortada: % número(s) de operación aprobados más de una vez. '
            'Revisa: SELECT lower(regexp_replace(num_operacion, ''\s'', '''', ''g'')) n, '
            'array_agg(id) FROM fact_comprobantes_pendientes WHERE estado = ''aprobado'' '
            'GROUP BY 1 HAVING count(*) > 1;', n_dup;
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_comprobante_num_operacion_aprobado
    ON public.fact_comprobantes_pendientes (lower(regexp_replace(num_operacion, '\s', '', 'g')))
    WHERE estado = 'aprobado'
      AND btrim(coalesce(num_operacion, '')) <> '';

COMMIT;

-- =============================================================================
-- VERIFICACIÓN
-- =============================================================================
-- SELECT indexname, indexdef FROM pg_indexes
--  WHERE indexname = 'uq_comprobante_num_operacion_aprobado';
