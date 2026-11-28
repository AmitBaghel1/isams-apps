-- Demo users for the role switcher (day 2). Synthetic accounts only; this is a demo mechanism,
-- not production authentication. Teachers get their teacher_code when day 4 seeds teachers.
-- Kept in a migration (not seed.sql) so CI's `supabase db start` has them too.

insert into demo_users (username, display_name, role, teacher_code, grades) values
    ('timetabler', 'Timetabler',        'timetabler',        null, '{}'),
    ('igcsecoord', 'IGCSE Coordinator', 'igcse_coordinator', null, '{9,10}'),
    ('ibcoord',    'IB Coordinator',    'ib_coordinator',    null, '{11,12}'),
    ('teacher01',  'Teacher 01',        'teacher',           null, '{}'),
    ('teacher02',  'Teacher 02',        'teacher',           null, '{}'),
    ('teacher03',  'Teacher 03',        'teacher',           null, '{}'),
    ('teacher04',  'Teacher 04',        'teacher',           null, '{}'),
    ('teacher05',  'Teacher 05',        'teacher',           null, '{}');
