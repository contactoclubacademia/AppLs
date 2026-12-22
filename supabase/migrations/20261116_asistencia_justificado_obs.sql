-- =============================================================================
-- MIGRACIÓN: Soporte para estado 'Justificado' y campo 'observacion' en asistencia
-- =============================================================================
ALTER TYPE public.estado_asistencia ADD VALUE IF NOT EXISTS 'Justificado';

ALTER TABLE public.fact_asistencia
    ADD COLUMN IF NOT EXISTS observacion text;

-- Permitir a profesores actualizar asistencia de su propia categoría (upsert del mismo día)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'fact_asistencia'
          AND policyname = 'Profesores_Update_fact_asistencia'
    ) THEN
        CREATE POLICY "Profesores_Update_fact_asistencia"
            ON public.fact_asistencia
            FOR UPDATE TO authenticated
            USING (
                public.get_user_role() = 'Profesor' AND
                categoria_id IN (SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid())
            )
            WITH CHECK (
                public.get_user_role() = 'Profesor' AND
                profesor_id = auth.uid() AND
                categoria_id IN (SELECT id FROM public.dim_categoria WHERE profesor_id = auth.uid())
            );
    END IF;
END $$;
