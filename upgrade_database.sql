-- Run once in pgAdmin on the existing TaskManager database, with the app stopped.
BEGIN;

DROP TRIGGER IF EXISTS trg_projects_add_manager ON public.projects;
DROP FUNCTION IF EXISTS public.taskmanager_add_project_manager();

ALTER TABLE public.projects DROP CONSTRAINT IF EXISTS fk_projects_manager_membership;

ALTER TABLE public.tasks
    DROP CONSTRAINT IF EXISTS fk_tasks_assignee_membership,
    DROP CONSTRAINT IF EXISTS fk_tasks_assignee,
    ADD CONSTRAINT fk_tasks_assignee
        FOREIGN KEY (assigned_to_id) REFERENCES public.users (id) ON DELETE SET NULL;

ALTER TABLE public.users
    DROP CONSTRAINT IF EXISTS ck_users_login,
    DROP CONSTRAINT IF EXISTS ck_users_email,
    DROP CONSTRAINT IF EXISTS ck_users_password_hash;

DROP INDEX IF EXISTS public.ix_tasks_project_assignee;
DROP TABLE IF EXISTS public.alembic_version;

COMMIT;
