-- =============================================================================
-- MIGRACIÓN: NOT NULL EN CLAVES FORÁNEAS DE TIEMPO
-- =============================================================================
-- Descripción: Obliga a que todo hecho (asistencia / pago) tenga fecha asociada
--              en dim_tiempo. Evita registros "huérfanos" que no aparecen en
--              ningún reporte filtrado por fecha.
-- Fecha: 2026-10-27
-- =============================================================================
--
-- DIAGNÓSTICO PREVIO (opcional, ejecutar a mano para ver filas afectadas):
--
--   SELECT id, jugador_id, categoria_id, creado_en
--   FROM public.fact_asistencia WHERE fk_tiempo IS NULL;
--
--   SELECT id, jugador_id, apoderado_id, monto, fk_tiempo_pago, fk_tiempo_periodo, creado_en
--   FROM public.fact_pagos
--   WHERE fk_tiempo_pago IS NULL OR fk_tiempo_periodo IS NULL;
--
-- Si aparecen filas, corregirlas (asignar fecha o eliminarlas) antes de aplicar.
-- =============================================================================

-- 0. No quedarse esperando indefinidamente si otra conexión bloquea las tablas.
--    ALTER TABLE necesita un bloqueo exclusivo; si no lo obtiene en 10 s, falla
--    con "canceling statement due to lock timeout" en vez de un timeout genérico.
SET lock_timeout = '10s';


-- 1. Verificación de seguridad: abortar si existen NULLs
DO $$
DECLARE
    n_asistencia    integer;
    n_pago          integer;
    n_periodo       integer;
BEGIN
    SELECT count(*) INTO n_asistencia FROM public.fact_asistencia WHERE fk_tiempo IS NULL;
    SELECT count(*) INTO n_pago       FROM public.fact_pagos      WHERE fk_tiempo_pago IS NULL;
    SELECT count(*) INTO n_periodo    FROM public.fact_pagos      WHERE fk_tiempo_periodo IS NULL;

    IF n_asistencia > 0 OR n_pago > 0 OR n_periodo > 0 THEN
        RAISE EXCEPTION
            'Migración abortada: existen filas con FK de tiempo NULL. '
            'fact_asistencia.fk_tiempo=%, fact_pagos.fk_tiempo_pago=%, fact_pagos.fk_tiempo_periodo=%. '
            'Ejecuta las consultas de diagnóstico del encabezado y corrige esas filas.',
            n_asistencia, n_pago, n_periodo;
    END IF;
END
$$;


-- 2. Aplicar restricciones NOT NULL
ALTER TABLE public.fact_asistencia
    ALTER COLUMN fk_tiempo SET NOT NULL;

ALTER TABLE public.fact_pagos
    ALTER COLUMN fk_tiempo_pago    SET NOT NULL,
    ALTER COLUMN fk_tiempo_periodo SET NOT NULL;
