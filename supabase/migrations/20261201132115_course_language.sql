-- Day 5: the language a course teaches (e.g. "Chinese", "Indonesian/Malay"), so the language
-- rules (SEL_ONE_LANGUAGE, LANG_MTL_SCPR) can read it. Null for non-language courses.
alter table courses add column language text;
