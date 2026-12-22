-- =============================================================================
-- MIGRACIÓN: BORRADOS SEGUROS (CATEGORÍAS Y USUARIOS)
-- =============================================================================
-- Descripción: Corrige dos fallas de las claves foráneas detectadas en la
--              auditoría del 2026-12-21:
--
--   1. Borrar una categoría BORRABA su historial de asistencia
--      (fact_asistencia.categoria_id ON DELETE CASCADE). Ahora queda en NULL:
--      la asistencia se conserva y aparece como "Sin Categoría".
--
--   2. No se podía eliminar a un usuario que hubiera trabajado en el sistema:
--      varias FK hacia auth.users / dim_usuario eran NO ACTION o RESTRICT
--      (revisó un comprobante, emitió un cargo, entregó un uniforme, tomó
--      asistencia...). Las columnas de "quién lo hizo" pasan a ON DELETE
--      SET NULL: el hecho se conserva y solo se pierde el autor.
--
--   3. fact_asistencia_profesores.profesor_id era CASCADE: eliminar un
--      profesor borraba su historial de asistencia sin aviso. Pasa a
--      RESTRICT; la app avisa y pide conservar la cuenta (o quitarle accesos)
--      en vez de borrar ese historial.
--
-- Todas las columnas afectadas por SET NULL ya admiten NULL en producción
-- (verificado); igual se fuerza DROP NOT NULL por si el entorno difiere.
--
-- Idempotente: cada FK se elimina (IF EXISTS) y se vuelve a crear.
-- Fecha: 2026-12-21
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. CATEGORÍA -> ASISTENCIA: conservar historial
-- -----------------------------------------------------------------------------
ALTER TABLE public.fact_asistencia ALTER COLUMN categoria_id DROP NOT NULL;
ALTER TABLE public.fact_asistencia
    DROP CONSTRAINT IF EXISTS fact_asistencia_categoria_id_fkey,
    ADD  CONSTRAINT fact_asistencia_categoria_id_fkey
         FOREIGN KEY (categoria_id) REFERENCES public.dim_categoria(id) ON DELETE SET NULL;

-- -----------------------------------------------------------------------------
-- 2. USUARIO -> AUTORÍA: SET NULL
-- -----------------------------------------------------------------------------
-- 2.1 Profesor que tomó la asistencia de jugadores (antes RESTRICT)
ALTER TABLE public.fact_asistencia ALTER COLUMN profesor_id DROP NOT NULL;
ALTER TABLE public.fact_asistencia
    DROP CONSTRAINT IF EXISTS fact_asistencia_profesor_id_fkey,
    ADD  CONSTRAINT fact_asistencia_profesor_id_fkey
         FOREIGN KEY (profesor_id) REFERENCES public.dim_usuario(id) ON DELETE SET NULL;

-- 2.2 Quién editó la asistencia
ALTER TABLE public.fact_asistencia ALTER COLUMN actualizado_por DROP NOT NULL;
ALTER TABLE public.fact_asistencia
    DROP CONSTRAINT IF EXISTS fact_asistencia_actualizado_por_fkey,
    ADD  CONSTRAINT fact_asistencia_actualizado_por_fkey
         FOREIGN KEY (actualizado_por) REFERENCES auth.users(id) ON DELETE SET NULL;

-- 2.3 Quién editó el pago
ALTER TABLE public.fact_pagos ALTER COLUMN actualizado_por DROP NOT NULL;
ALTER TABLE public.fact_pagos
    DROP CONSTRAINT IF EXISTS fact_pagos_actualizado_por_fkey,
    ADD  CONSTRAINT fact_pagos_actualizado_por_fkey
         FOREIGN KEY (actualizado_por) REFERENCES auth.users(id) ON DELETE SET NULL;

-- 2.4 Quién revisó el comprobante
ALTER TABLE public.fact_comprobantes_pendientes ALTER COLUMN revisado_por DROP NOT NULL;
ALTER TABLE public.fact_comprobantes_pendientes
    DROP CONSTRAINT IF EXISTS fact_comprobantes_pendientes_revisado_por_fkey,
    ADD  CONSTRAINT fact_comprobantes_pendientes_revisado_por_fkey
         FOREIGN KEY (revisado_por) REFERENCES auth.users(id) ON DELETE SET NULL;

-- 2.5 Quién emitió el cargo
ALTER TABLE public.fact_cargos ALTER COLUMN creado_por DROP NOT NULL;
ALTER TABLE public.fact_cargos
    DROP CONSTRAINT IF EXISTS fact_cargos_creado_por_fkey,
    ADD  CONSTRAINT fact_cargos_creado_por_fkey
         FOREIGN KEY (creado_por) REFERENCES auth.users(id) ON DELETE SET NULL;

-- 2.6 Quién entregó el uniforme
ALTER TABLE public.fact_entrega_uniforme ALTER COLUMN usuario_id DROP NOT NULL;
ALTER TABLE public.fact_entrega_uniforme
    DROP CONSTRAINT IF EXISTS fact_entrega_uniforme_usuario_id_fkey,
    ADD  CONSTRAINT fact_entrega_uniforme_usuario_id_fkey
         FOREIGN KEY (usuario_id) REFERENCES public.dim_usuario(id) ON DELETE SET NULL;

-- 2.7 Profesor asignado a la categoría (la categoría queda "Sin Profesor")
ALTER TABLE public.dim_categoria ALTER COLUMN profesor_id DROP NOT NULL;
ALTER TABLE public.dim_categoria
    DROP CONSTRAINT IF EXISTS dim_categoria_profesor_id_fkey,
    ADD  CONSTRAINT dim_categoria_profesor_id_fkey
         FOREIGN KEY (profesor_id) REFERENCES public.dim_usuario(id) ON DELETE SET NULL;

-- -----------------------------------------------------------------------------
-- 3. ASISTENCIA DEL PROPIO PROFESOR: no borrar en cascada
-- -----------------------------------------------------------------------------
ALTER TABLE public.fact_asistencia_profesores
    DROP CONSTRAINT IF EXISTS fact_asistencia_profesores_profesor_id_fkey,
    ADD  CONSTRAINT fact_asistencia_profesores_profesor_id_fkey
         FOREIGN KEY (profesor_id) REFERENCES public.dim_usuario(id) ON DELETE RESTRICT;

COMMIT;

-- =============================================================================
-- VERIFICACIÓN
-- =============================================================================
-- Códigos confdeltype: a = NO ACTION, r = RESTRICT, c = CASCADE, n = SET NULL
-- SELECT conname, conrelid::regclass, confrelid::regclass, confdeltype
--   FROM pg_constraint
--  WHERE contype = 'f'
--    AND confrelid IN ('auth.users'::regclass, 'public.dim_usuario'::regclass,
--                      'public.dim_categoria'::regclass)
--    AND connamespace = 'public'::regnamespace
--  ORDER BY 2, 1;
-- Esperado: fact_asistencia_categoria_id_fkey = n,
--           fact_asistencia_profesores_profesor_id_fkey = r,
--           dim_horario_categoria_categoria_id_fkey = c (horario sin categoría no tiene sentido),
--           dim_usuario_id_fkey = c, y todas las de autoría = n.
