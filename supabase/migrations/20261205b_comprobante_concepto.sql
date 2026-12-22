-- =============================================================================
-- MIGRACIÓN: CONCEPTO EN LOS COMPROBANTES DEL APODERADO
-- =============================================================================
-- Descripción: El comprobante que sube el apoderado no distinguía qué estaba
--              pagando. Al aprobarlo siempre se generaba una mensualidad, así
--              que no había forma de enviar el comprobante de la matrícula.
--
--              Además la restricción de unicidad era (apoderado, jugador, mes,
--              año): un apoderado que pagara matrícula y mensualidad el mismo
--              mes chocaba contra ella y no podía enviar el segundo.
--
-- Depende de: 20261205_cargos_matricula_uniforme.sql (dim_concepto_cobro)
-- Idempotente: se puede reejecutar.
-- Fecha: 2026-12-05
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

-- El DEFAULT deja correctos los comprobantes ya enviados: todos eran
-- mensualidades, que es el único concepto que existía.
ALTER TABLE public.fact_comprobantes_pendientes
    ADD COLUMN IF NOT EXISTS concepto_id integer NOT NULL DEFAULT 1
        REFERENCES public.dim_concepto_cobro(id_concepto);

-- Sustituir la unicidad por una que incluya el concepto, para que matrícula y
-- mensualidad del mismo mes puedan convivir.
-- El nombre de la restricción original lo generó PostgreSQL automáticamente,
-- así que se localiza por sus columnas en vez de escribirlo a mano: un nombre
-- mal adivinado dejaría la restricción vieja puesta y seguiría bloqueando.
DO $$
DECLARE
    nombre_viejo text;
BEGIN
    SELECT c.conname INTO nombre_viejo
    FROM pg_constraint c
    WHERE c.conrelid = 'public.fact_comprobantes_pendientes'::regclass
      AND c.contype = 'u'
      AND (
            -- attname es de tipo "name": sin el cast a text no hay operador
            -- de comparacion contra un ARRAY[...] de literales (text[]).
            SELECT array_agg(a.attname::text ORDER BY a.attname::text)
            FROM unnest(c.conkey) k
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k
          ) = ARRAY['anio','apoderado_id','jugador_id','mes']::text[]
    LIMIT 1;

    IF nombre_viejo IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.fact_comprobantes_pendientes DROP CONSTRAINT %I',
                       nombre_viejo);
        RAISE NOTICE 'Restriccion antigua eliminada: %', nombre_viejo;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.fact_comprobantes_pendientes'::regclass
          AND conname = 'uq_comprobante_apo_jug_periodo_concepto'
    ) THEN
        ALTER TABLE public.fact_comprobantes_pendientes
            ADD CONSTRAINT uq_comprobante_apo_jug_periodo_concepto
            UNIQUE NULLS NOT DISTINCT (apoderado_id, jugador_id, mes, anio, concepto_id);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_comprobantes_concepto
    ON public.fact_comprobantes_pendientes(concepto_id);

COMMIT;

-- =============================================================================
-- VERIFICACIÓN
-- =============================================================================
-- SELECT concepto_id, COUNT(*) FROM public.fact_comprobantes_pendientes GROUP BY 1;
-- SELECT conname FROM pg_constraint
--  WHERE conrelid = 'public.fact_comprobantes_pendientes'::regclass AND contype = 'u';
