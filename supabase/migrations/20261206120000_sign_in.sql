-- Deploy 1: sign-in for the live site. Each signed-in email maps to one demo user, whose role
-- and scope the API already enforces. Real emails are added straight to the cloud database,
-- never in a migration (the repo is public).
create table app_users (
    email    text primary key check (email = lower(email)),
    username text not null references demo_users (username)
);
alter table app_users enable row level security;  -- like every table: no policies, API only

-- Who was signed in when the action was taken (the timetabler may act as another demo user).
alter table audit_log add column email text;
