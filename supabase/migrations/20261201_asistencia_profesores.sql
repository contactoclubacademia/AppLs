-- =============================================================================
-- MIGRACIÓN: CONTROL DE ASISTENCIA DE PROFESORES
-- =============================================================================
-- Descripción: Crea la tabla fact_asistencia_profesores vinculada a dim_tiempo
--              y dim_usuario, con RLS exclusiva para Administradores.
-- Fecha: 2026-12-01
-- =============================================================================

-- Asegurar que el enum estado_asistencia incluya 'Justificado'
ALTER TYPE public.estado_asistencia ADD VALUE IF NOT EXISTS 'Justificado';

-- Tabla de hechos: asistencia diaria de profesores
CREATE TABLE IF NOT EXISTS public.fact_asistencia_profesores (
    id              uuid DEFAULT gen_random_uuid() PRIMARY KEY,
    fk_tiempo       integer NOT NULL REFERENCES public.dim_tiempo(id_tiempo),
    profesor_id     uuid NOT NULL REFERENCES public.dim_usuario(id) ON DELETE CASCADE,
    estado          public.estado_asistencia NOT NULL,
    observacion     text,
    creado_en       timestamp with time zone DEFAULT now(),
    actualizado_en  timestamp with time zone DEFAULT now(),
    actualizado_por uuid REFERENCES auth.users(id) ON DELETE SET NULL,
    UNIQUE(fk_tiempo, profesor_id)
);

CREATE INDEX IF NOT EXISTS idx_fact_asist_prof_tiempo
    ON public.fact_asistencia_profesores(fk_tiempo);
CREATE INDEX IF NOT EXISTS idx_fact_asist_prof_profesor
    ON public.fact_asistencia_profesores(profesor_id);

-- Habilitar Row Level Security (RLS)
ALTER TABLE public.fact_asistencia_profesores ENABLE ROW LEVEL SECURITY;

-- Política para Administradores (acceso total)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'fact_asistencia_profesores'
          AND policyname = 'Admins_All_fact_asistencia_profesores'
    ) THEN
        CREATE POLICY "Admins_All_fact_asistencia_profesores"
            ON public.fact_asistencia_profesores
            TO authenticated
            USING (public.get_user_role() = 'Administrador')
            WITH CHECK (public.get_user_role() = 'Administrador');
    END IF;
END $$;

-- Política de lectura para Profesores (solo pueden consultar su propia asistencia)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'fact_asistencia_profesores'
          AND policyname = 'Profesores_Select_Self_fact_asistencia_profesores'
    ) THEN
        CREATE POLICY "Profesores_Select_Self_fact_asistencia_profesores"
            ON public.fact_asistencia_profesores
            FOR SELECT TO authenticated
            USING (
                public.get_user_role() = 'Profesor'
                AND profesor_id = auth.uid()
            );
    END IF;
END $$;
