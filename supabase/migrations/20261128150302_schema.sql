-- Timetable Change Checker: full demo schema.
-- Three layers: curriculum (what may be chosen), timetable (when and where it is taught),
-- requests (what people want to change). See docs/BUILD_PLAN.md §3.
--
-- Invariants:
--   * lessons is the only source of "who is where when"; student timetables are derived
--     from enrolments -> sets -> lessons and never stored.
--   * every applied change bumps snapshot.version.
--
-- The API connects as the postgres role. Row-level security is enabled with no policies,
-- so Supabase's public REST API exposes none of these tables.

-- ---------------------------------------------------------------- curriculum

create table programmes (
    code          text primary key,                -- valid codes come from config/curriculum_2027.yaml
    name          text not null,
    grades        int[] not null,
    total_lessons int not null default 50 check (total_lessons > 0)
);

create table courses (
    code              text primary key,
    name              text not null,
    programme_code    text not null references programmes (code),
    level             text not null check (level in ('Core', 'Extended', 'HL', 'SL', 'ab_initio', 'none')),
    ib_groups         int[] not null default '{}',
    lessons_per_cycle int not null check (lessons_per_cycle > 0),
    category          text not null,
    language_type     text check (language_type in ('school', 'home_language_programme')),
    examined          boolean not null default true
);

create table languages (
    name               text primary key,
    is_mtl_approved    boolean not null default false,
    offered_in_school  boolean not null default false,
    home_language_only boolean not null default false
);

create table selection_slots (
    id                 bigint generated always as identity primary key,
    programme_code     text not null references programmes (code),
    slot               text not null,
    allowed_categories text[] not null default '{}',
    required           boolean not null default true,
    unique (programme_code, slot)
);

-- ---------------------------------------------------------------- timetable

create table periods (
    id     text primary key,                        -- e.g. A-THU-P3
    week   text not null check (week in ('A', 'B')),
    day    text not null check (day in ('Mon', 'Tue', 'Wed', 'Thu', 'Fri')),
    period int  not null check (period between 1 and 5),
    unique (week, day, period)
);

create table rooms (
    code     text primary key,
    block    text not null,
    capacity int  not null check (capacity > 0),
    type     text not null check (type in (
        'General', 'Science Lab', 'Art', 'D&T', 'Music', 'Drama', 'ICT', 'Gym', 'Pool'
    ))
);

create table teachers (
    code                text primary key,             -- e.g. T001, HT01 for Home Language tutors
    name                text not null,
    department          text not null,
    can_teach           text[] not null default '{}', -- course codes
    max_per_day         int check (max_per_day > 0),
    max_per_cycle       int check (max_per_cycle > 0),
    unavailable_periods text[] not null default '{}', -- period ids
    is_external_tutor   boolean not null default false
);

create table blocks (
    code    text primary key,
    grade   int not null check (grade between 7 and 12),
    periods text[] not null default '{}'               -- period ids every set in the block shares
);

create table sets (
    code              text primary key,              -- e.g. 11ECOHL-1
    course_code       text not null references courses (code),
    grade             int  not null check (grade between 7 and 12),
    block_code        text references blocks (code),
    teacher_code      text not null references teachers (code),
    default_room_code text references rooms (code),
    capacity          int  not null check (capacity > 0),
    min_size          int  not null default 0 check (min_size >= 0),
    check (min_size <= capacity)
);

create table lessons (
    id           bigint generated always as identity primary key,
    set_code     text not null references sets (code) on delete cascade,
    period_id    text not null references periods (id),
    teacher_code text not null references teachers (code),
    room_code    text not null references rooms (code),
    unique (set_code, period_id)
);
create index lessons_period_idx on lessons (period_id);
create index lessons_teacher_idx on lessons (teacher_code);
create index lessons_room_idx on lessons (room_code);

create table students (
    id             text primary key,                 -- e.g. S0001
    name           text not null,
    grade          int  not null check (grade between 7 and 12),
    programme_code text not null references programmes (code),
    pathway        text check (pathway in ('A', 'B')),
    residency      text not null check (residency in ('SC', 'PR', 'International')),
    mtl_status     text not null check (mtl_status in ('MTL', 'MTL-in-lieu', 'Exempt', 'Not applicable')),
    home_language  text,
    tutor_group    text
);

create table enrolments (
    student_id  text not null references students (id) on delete cascade,
    set_code    text not null references sets (code) on delete cascade,
    fee_applies boolean not null default false,
    source      text not null default 'seed' check (source in ('seed', 'request')),
    primary key (student_id, set_code)
);
create index enrolments_set_idx on enrolments (set_code);

-- ---------------------------------------------------------------- demo users

create table demo_users (
    username     text primary key,
    display_name text not null,
    role         text not null check (role in ('timetabler', 'igcse_coordinator', 'ib_coordinator', 'teacher')),
    teacher_code text references teachers (code),
    grades       int[] not null default '{}',         -- grades a coordinator covers
    -- teachers must link to a teacher record (nullable until day 4 seeds teachers); others never do
    check (role = 'teacher' or teacher_code is null)
);

-- ---------------------------------------------------------------- requests

create table snapshot (
    id         int primary key default 1 check (id = 1),
    version    int not null check (version >= 1),
    updated_at timestamptz not null default now()
);
insert into snapshot (id, version) values (1, 1);

create sequence change_request_seq;

create table change_requests (
    id                text primary key default ('R' || lpad(nextval('change_request_seq')::text, 4, '0')),
    type              text not null check (type in (
        'room_change', 'lesson_move', 'lesson_swap', 'teacher_reassign',
        'set_move', 'new_student', 'subject_selection'
    )),
    payload           jsonb not null,
    requested_by      text not null references demo_users (username),
    status            text not null default 'draft' check (status in (
        'draft', 'submitted', 'approved', 'rejected', 'applied'
    )),
    validation_report jsonb,
    snapshot_version  int,
    decision_reason   text,
    decided_by        text references demo_users (username),
    created_at        timestamptz not null default now(),
    updated_at        timestamptz not null default now(),
    check (status <> 'rejected' or decision_reason is not null)
);
alter sequence change_request_seq owned by change_requests.id;

create function touch_updated_at() returns trigger language plpgsql as $$
begin
    new.updated_at := now();
    return new;
end $$;

create trigger change_requests_touch_updated_at
    before update on change_requests
    for each row execute function touch_updated_at();
create index change_requests_status_idx on change_requests (status);

create table audit_log (
    id              bigint generated always as identity primary key,
    request_id      text references change_requests (id) on delete set null,  -- audit survives demo reset
    action          text not null check (action in (
        'submit', 'approve', 'override', 'reject', 'apply', 'mark_applied', 'reset'
    )),
    actor           text not null,
    at              timestamptz not null default now(),
    before          jsonb,
    after           jsonb,
    override_reason text
);

create table student_selections (
    student_id     text primary key references students (id) on delete cascade,
    programme_code text not null references programmes (code),
    choices        jsonb not null,
    request_id     text references change_requests (id) on delete set null,
    approved_by    text references demo_users (username),
    approved_at    timestamptz not null default now()
);

create table change_list (
    id          bigint generated always as identity primary key,
    request_id  text not null references change_requests (id) on delete cascade,
    seq         int  not null,                         -- order to apply in iSAMS
    description text not null,
    fields      jsonb not null,                        -- exact values to enter in iSAMS
    approved_at timestamptz not null default now(),
    applied_at  timestamptz,
    applied_by  text references demo_users (username),
    unique (request_id, seq)
);

-- ---------------------------------------------------------------- lock down the REST API

do $$
declare t text;
begin
    foreach t in array array[
        'programmes', 'courses', 'languages', 'selection_slots',
        'periods', 'rooms', 'teachers', 'blocks', 'sets', 'lessons', 'students', 'enrolments',
        'demo_users', 'snapshot', 'change_requests', 'audit_log', 'student_selections', 'change_list'
    ] loop
        execute format('alter table %I enable row level security', t);
    end loop;
end $$;
