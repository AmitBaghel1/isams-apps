-- Day 4b (approved 30 Nov 2026, docs/drafts/day-4b-proposal.md): the real school structure.

-- D8: a daily registration period (TG), outside the 50 lessons. Registration is period 0.
alter table periods add column kind text not null default 'lesson'
    check (kind in ('lesson', 'registration'));
alter table periods drop constraint periods_period_check;
alter table periods add constraint periods_period_check check (
    (kind = 'lesson' and period between 1 and 5) or (kind = 'registration' and period = 0)
);

-- D1: G7-8 bands. students.tutor_group holds the form (reg group) code.
alter table students add column band text;

-- D7: sets deliberately taught together (e.g. IB HL and SL sharing lessons).
create table joint_sets (
    set_a  text not null references sets (code) on delete cascade,
    set_b  text not null references sets (code) on delete cascade,
    reason text not null,
    primary key (set_a, set_b),
    check (set_a < set_b)
);
alter table joint_sets enable row level security;

-- Joint sets share a teacher and room on purpose, so the database-level "never double-booked"
-- guards move into the rules engine (TEACHER_FREE, ROOM_FREE), which knows about joint sets.
alter table lessons drop constraint lessons_teacher_period_key;
alter table lessons drop constraint lessons_room_period_key;

-- The importer keeps each set's repeat count from the class-list export (one per timetable
-- block). Null for the synthetic school.
alter table sets add column block_count int check (block_count > 0);
