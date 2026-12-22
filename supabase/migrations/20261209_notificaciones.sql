-- =============================================================================
-- MIGRACIÓN: SISTEMA DE NOTIFICACIONES IN-APP (SOLO ADMINISTRADOR)
-- =============================================================================
-- Descripción: Tabla liviana para los eventos que el administrador debe ver
--              (jugador registrado, comprobante por revisar, carga masiva,
--              pre-inscripción nueva...).
--
-- Estado en producción (auditoría 2026-12-21): esta migración NUNCA se aplicó.
-- La tabla no existía y backend/notificaciones.py fallaba en silencio, así que
-- ningún aviso llegaba al administrador. Esta versión la reemplaza.
--
-- Seguridad: el backend lee y escribe con service_role (salta RLS), pero la
-- tabla vive en el esquema expuesto por PostgREST, así que se habilita RLS con
-- una política solo-Administrador para que ni anon ni otros roles autenticados
-- puedan leerla o escribirla con la clave pública.
--
-- Idempotente: se puede volver a ejecutar.
-- Fecha: 2026-12-09 (revisada 2026-12-21)
-- =============================================================================

SET lock_timeout = '10s';

BEGIN;

CREATE TABLE IF NOT EXISTS public.notificaciones (
    id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo        text        NOT NULL DEFAULT 'general',
    titulo      text        NOT NULL,
    mensaje     text        NOT NULL DEFAULT '',
    icono       text        NOT NULL DEFAULT 'notifications',
    leida       boolean     NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Consultas frecuentes: no leídas primero, recientes primero
CREATE INDEX IF NOT EXISTS idx_notificaciones_leida_created
    ON public.notificaciones (leida, created_at DESC);

COMMENT ON TABLE public.notificaciones IS 'Notificaciones in-app para el administrador';

ALTER TABLE public.notificaciones ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Admins_All_notificaciones" ON public.notificaciones;
CREATE POLICY "Admins_All_notificaciones"
    ON public.notificaciones
    FOR ALL TO authenticated
    USING ((SELECT public.get_user_role()) = 'Administrador')
    WITH CHECK ((SELECT public.get_user_role()) = 'Administrador');

-- anon no tiene nada que hacer aquí, ni siquiera con RLS de por medio
REVOKE ALL ON public.notificaciones FROM anon;

COMMIT;

-- Limpieza sugerida (manual o con pg_cron si está habilitado):
-- DELETE FROM public.notificaciones WHERE leida AND created_at < now() - interval '30 days';

-- =============================================================================
-- VERIFICACIÓN
-- =============================================================================
-- SELECT relname, relrowsecurity FROM pg_class WHERE relname = 'notificaciones';
-- SELECT policyname, roles, cmd FROM pg_policies WHERE tablename = 'notificaciones';
-- SELECT count(*) FROM public.notificaciones;
