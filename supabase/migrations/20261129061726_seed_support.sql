-- Day 4: schema support for the seeded demo school.

-- Decision B1 (approved 29 Nov 2026): most IGCSE courses belong to Pathway A and B, so a
-- course lists every programme it belongs to. Valid codes come from config/curriculum_2027.yaml.
alter table courses drop column programme_code;
alter table courses add column programme_codes text[] not null default '{}'
    check (cardinality(programme_codes) > 0);

-- The seed replaces all teachers in one transaction. Deferring this FK lets it delete and
-- re-insert teachers while demo users still point at them; it's checked at commit.
alter table demo_users drop constraint demo_users_teacher_code_fkey;
alter table demo_users add constraint demo_users_teacher_code_fkey
    foreign key (teacher_code) references teachers (code) deferrable initially deferred;

-- Every teacher demo user must be linked to a teacher record. NOT VALID because teachers
-- only exist once the seed has run; the seed links them and then validates the constraint.
alter table demo_users add constraint demo_users_teacher_linked
    check (role <> 'teacher' or teacher_code is not null) not valid;

-- Integrity guard: a teacher or room can never be booked twice in one period. Deferrable so
-- a later swap can move two lessons inside one transaction.
alter table lessons add constraint lessons_teacher_period_key
    unique (teacher_code, period_id) deferrable initially immediate;
alter table lessons add constraint lessons_room_period_key
    unique (room_code, period_id) deferrable initially immediate;
