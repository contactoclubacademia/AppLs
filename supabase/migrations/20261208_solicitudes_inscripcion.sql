-- =============================================================================
-- MIGRACIÓN: SOLICITUDES DE PRE-INSCRIPCIÓN (APODERADOS Y JUGADORES)
-- =============================================================================
-- Descripción: Tabla separada para recibir auto-registros públicos de apoderados
--              e hijos (1 o más alumnos por familia) que requieren confirmación
--              en Administración antes de pasar a dim_apoderado / dim_jugador.
-- Fecha: 2026-12-08
-- =============================================================================

CREATE TABLE IF NOT EXISTS public.solicitudes_inscripcion (
    id                      uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    apoderado_rut           text NOT NULL,
    apoderado_nombre        text NOT NULL,
    apoderado_correo        text NOT NULL,
    apoderado_telefono      text NOT NULL,
    telefono_emergencia     text NOT NULL,
    jugadores               jsonb NOT NULL,
    comentarios             text,
    privacidad_aceptada     boolean NOT NULL DEFAULT false,
    estado                  text NOT NULL DEFAULT 'Pendiente'
                            CHECK (estado IN ('Pendiente', 'Aprobada', 'Rechazada')),
    motivo_rechazo          text,
    apoderado_id            uuid REFERENCES public.dim_apoderado(id) ON DELETE SET NULL,
    creado_en               timestamptz NOT NULL DEFAULT now(),
    revisado_en             timestamptz,
    revisado_por            uuid REFERENCES auth.users(id) ON DELETE SET NULL,
    CONSTRAINT chk_solicitud_jugadores_array
        CHECK (jsonb_typeof(jugadores) = 'array' AND jsonb_array_length(jugadores) > 0)
);

-- Índices para la bandeja de pendientes y detección rápida de duplicados
CREATE INDEX IF NOT EXISTS idx_solicitudes_inscripcion_pendientes
    ON public.solicitudes_inscripcion (creado_en DESC)
    WHERE estado = 'Pendiente';

CREATE INDEX IF NOT EXISTS idx_solicitudes_inscripcion_estado_fecha
    ON public.solicitudes_inscripcion (estado, creado_en DESC);

CREATE INDEX IF NOT EXISTS idx_solicitudes_inscripcion_rut
    ON public.solicitudes_inscripcion (apoderado_rut);

CREATE INDEX IF NOT EXISTS idx_solicitudes_inscripcion_correo
    ON public.solicitudes_inscripcion (lower(apoderado_correo));

-- Habilitar Row Level Security (RLS)
-- Nota: sin política pública/anónima para proteger datos personales (Ley 19.628).
-- Las inserciones desde el formulario público pasan por el servidor validando
-- RUTs, límites anti-spam y el estado de inscripciones abiertas.
ALTER TABLE public.solicitudes_inscripcion ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'solicitudes_inscripcion'
          AND policyname = 'Admins_All_solicitudes_inscripcion'
    ) THEN
        CREATE POLICY "Admins_All_solicitudes_inscripcion"
            ON public.solicitudes_inscripcion
            FOR ALL TO authenticated
            USING ((SELECT public.get_user_role()) = 'Administrador')
            WITH CHECK ((SELECT public.get_user_role()) = 'Administrador');
    END IF;
END $$;
