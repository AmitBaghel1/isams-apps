# Day 4b proposal: model changes for the real school structure

**Status: APPROVED as drafted on 30 Nov 2026, and applied on Day 4b.** Two small differences from the draft:
- **Core Skills** sits in a `support` list with an unconfirmed lesson count, rather than a component with 0 lessons.
- **French B** is offered at HL as well as SL, because the clash plan shows an HL set.

The four `config/*.yaml` files are protected (AGENTS.md), so this draft shows the exact changes for you to approve, change or reject, decision by decision.

**What this draft contains:** school structure only. There are no staff initials and no student IDs; the evidence behind it is in the private report (`data/private/patterns.md`).

**What the class lists tell us about structure:**
- **G7–8:** the same banded structure. G7 has fewer forms.
- **G9–10:** identical.
- **G11–12:** identical.

So there's one model per phase.

## Decisions to sign off

| # | Decision | Proposed | Source |
|---|---|---|---|
| D1 | G7–8 are banded | 2 blocks × 5 bands. The 9 banded subjects move together; English and History follow the band | Class lists (full) |
| D2 | EAL in G7–8 | Replaces English **and** History. 10 lessons (7 + 3) | Data, plus the lesson count assumed from the prospectus |
| D3 | EAL in G9–10 | Replaces English only. History is an option there. 7 lessons | Class lists (full) |
| D4 | Language tiers | L1, L2 and FL, kept **provisional** until you confirm what they mean | Data (labels unconfirmed) |
| D5 | Home languages | Taught by school staff as L1/FL sets in the cross-block (H) language block. The fee badge stays, marked as an assumption | Your answer: "seems like it" |
| D6 | Core Skills | Pathway B only, alongside Co-ordinated Sciences, **in addition to** the 3 options. How it fits the 50 lessons is **open** (Q2) | Class lists (full) |
| D7 | IB HL/SL sharing | Per set, not a blanket rule: a `joint_sets` link records which sets share lessons | Your answer |
| D8 | Registration | A daily registration period (TG), outside the 50 lessons. A reg group is a set that books a room | Clash plan |
| D9 | IB courses missing from config | Add the courses in the "IB courses" section below | Class lists |
| D10 | Synthetic school size | Real size, about 230 per grade. Rooms and staff scale with it (Q4) | Your answer |

## config/curriculum_2027.yaml

```yaml
  G78:
    name: Grades 7 and 8
    grades: [7, 8]
    # D1: banded. Bands are teaching groups; reg groups (forms) are pastoral and mixed.
    structure:
      blocks: 2            # synthetic school only; the real counts come from the class lists
      bands_per_block: 5
      banded: [Mathematics, Science, Geography, Physical Education,
               "Faith, Philosophy & Wellbeing", Art, Drama, Design & Technology, Music,
               English, History]
    components:
      # ...unchanged lesson counts...
    # D2 ASSUMPTION: EAL takes the English and History slots, so 10 lessons.
    eal: { replaces: [English, History], lessons: 10 }

  IGCSE_A:                 # and IGCSE_B, the same block
    # D3: in G9-10, EAL replaces English only.
    eal: { replaces: [English Language + English Literature], lessons: 7 }

  IGCSE_B:
    components:
      # ...unchanged...
      # D6 OPEN (Q2): Core Skills runs alongside Co-ordinated Sciences, for Pathway B.
      # Its lesson count and where it fits in the 50 lessons are unknown.
      - { name: Core Skills, lessons: 0, examined: false }   # 0 until confirmed
```

## config/languages.yaml

```yaml
# D4 PROVISIONAL: what each tier means. iSAMS names "FL" sets "First Language",
# but the outside analysis reads FL as "Foreign Language". Confirm before the rules use it.
tiers: [L1, L2, FL]

# Which tiers each language offers in G7-10 (from the class lists).
offered:
  Chinese:            [L1, L2, FL]
  Spanish:            [FL]
  Hindi:              [L2]
  Indonesian/Malay:   [L2]      # one combined set
  Tamil:              [L2]
  French:             [L1, FL]  # cross-block (H)
  German:             [FL]      # cross-block (H)
  Japanese:           [L1, FL]  # cross-block (H)
  Korean:             [L1]      # seen in G7

mtl: [Chinese, Malay, Tamil]
# PROVISIONAL: any tier of an MTL language counts towards LANG_MTL_SCPR. Confirm (Q1).
mtl_counts_any_tier: true
mtl_in_lieu: [Hindi]           # ASSUMPTION, unchanged

# D5: taught by school staff, not external tutors. The fee badge stays (ASSUMPTION).
home_languages: [Korean, Japanese, French, German, Vietnamese]
home_language_programme:
  fee_applies: true            # ASSUMPTION
```

## config/ib_groups.yaml: courses to add (D9)

These were found in the class lists but aren't in the config yet. **Please confirm the names**; the codes marked "?" are ones I couldn't read with confidence.

| Code in the data | Proposed course | Group | Levels |
|---|---|---|---|
| `JpnB` | Japanese B | 2 | HL, SL |
| `FreB` | French B | 2 | SL |
| `FreLL` | French A Lang & Lit | 1 | SL |
| `KorB` | Korean B | 2 | SL |
| `Kor` | Korean A? | 1 | HL |
| `VietLit` | Vietnamese A Literature | 1 | HL, SL |
| `MalayB`, `HindiB`, `Hindi`? | Malay B, Hindi B | 2 | SL |
| `JpnL`?, `JpnLL` | Japanese A Lit? / Japanese A Lang & Lit | 1 | SL |
| `Spa`? | Spanish A? | 1 | HL, SL |
| `Eng`? | English A? | 1 | HL |
| `ChiB1`? | Chinese B, second stream? | 2 | SL |
| `CnLL` / `ChiLL` | Chinese A Lang & Lit, under two codes? | 1 | HL, SL |

## config/rules.yaml

```yaml
  # D2/D3: an EAL student takes exactly one EAL set and none of the subjects it replaces.
  EAL_REPLACES: { severity: hard, enabled: true }
  # D1: a G7-8 student's banded sets are all in one band. Soft: the class lists show one
  # real exception (a student in one band except for one subject).
  BAND_INTACT: { severity: soft, enabled: true }
```

## Schema migration (draft SQL)

```sql
-- D8: a registration period each day, outside the 50 lessons
alter table periods add column kind text not null default 'lesson'
    check (kind in ('lesson', 'registration'));
-- the period check (1..5) widens to allow period 0 for registration (TG)
-- inserts A-MON-TG ... B-FRI-TG (10 rows)

-- D1: bands
alter table students add column band text;          -- e.g. P..Y; null outside G7-8
-- students.tutor_group holds the reg group (form) code

-- D7: joint lessons, recorded per set
create table joint_sets (
    set_a text references sets (code) on delete cascade,
    set_b text references sets (code) on delete cascade,
    reason text not null,
    primary key (set_a, set_b),
    check (set_a < set_b)
);
-- Joint sets share a teacher or room on purpose, so the database-level
-- "never double-booked" constraints move into the rules engine:
alter table lessons drop constraint lessons_teacher_period_key;
alter table lessons drop constraint lessons_room_period_key;

-- The importer keeps each set's repeat count from the export (one per timetable block)
alter table sets add column block_count int;
```

## Synthetic school (backend/seed), no approval needed beyond this plan

- **Size:** about 230 per grade, with G7 given fewer forms than G8.
- **Rooms and staff:** scaled to match (Q4).
- **G7–8:** 2 blocks × 5 bands, mixed forms, a language block per block, an H cross-block, and EAL in two bands per block.
- **G9–10:** both pathways; Core Skills with Co-ordinated Sciences; PE and FPW taught in tutor-team groups; EAL replacing English.
- **IB:**
  - **Blocks (ASSUMPTION):** 6 subject blocks of 5 lessons and 3 HL-extension blocks of 3, plus the core of 11. This replaces assumption A, and adds Maths HL.
  - **Shared lessons:** some subjects get HL/SL joint links, but not all of them.
- **Registration:** a reg group set for each form, booking a room in TG.

## Questions blocking sign-off

1. **Q1, language tiers:** what are L1, L2 and FL, and do all tiers of Chinese, Malay and Tamil count as an MTL? If you don't know yet, I'll keep D4 provisional as drafted.
2. **Q2, Core Skills:** how many lessons is it, and what do Pathway B students give up for it? The prospectus already fills their 50 lessons without it.
3. **Q3, IB codes:** please confirm the course names marked "?" in the table above.
4. **Q4, synthetic school size:** at real size, about 1,400 students, the synthetic school needs about 120 rooms and 150 staff to timetable without clashes. Is that acceptable?
