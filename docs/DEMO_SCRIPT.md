# Demo script for SLT

A click-by-click run through the nine scenarios in [BEHAVIOUR.md §7](BEHAVIOUR.md). About 20 minutes.

Rehearsed on 6 Dec 2026. The demo runs on the realistic school, built from the school's own timetable exports (decision 4, Day 14). Students are synthetic. If its copy (`data/private/realistic_school.json`) is missing, the reset loads the synthetic school instead; its set codes are in `backend/app/demo.py`.

## Before the audience arrives

1. Start Supabase, the API and the web app (see the README). Open <http://localhost:3001>.
2. Check that the header badge says **API ok · DB ok**. The LLM is off for the demo (decision 3): `GEMINI_API_KEY` is commented out in `backend/.env`, so the Change request screen has no "Describe it in words" box.
3. As **Timetabler**, open the **Dashboard**. Click **Reset demo**, then **Yes, reset**. Wait for "Reset done: the realistic school, snapshot 1." (about 20 seconds).
4. Check that the dashboard shows snapshot version 1 and 0 open requests.

## How each scenario runs

On the **Dashboard**, as the timetabler, click a scenario button. The app sets the scenario up, switches to the right demo user, opens the screen and shows a "what to click" card at the top. Follow the card. Then click **Back to the dashboard**, which switches back to the timetabler.

**Say:** "Every red or green result comes from the same Python rules engine. The screens never decide validity themselves."

## The scenarios

### 1. Move Chemistry to a lab that's already booked
- **Acts as:** a teacher. **Screen:** Change request.
- **Click:** Type of change **Room change** → lesson **09ChemU** at **A-WED-P5** (Week A, Wed, P5) → New room **L1** (near the end of the room list).
- **Expect:** red, `ROOM_FREE`, with 3 free labs suggested (L11, L2, L3). Click one: it turns green.
- **Say:** "The teacher sees the clash before the request ever reaches the timetabler."

### 2. Move an IB Economics HL lesson onto students' other lessons
- **Acts as:** a teacher. **Screen:** Change request.
- **Click:** Type of change **Move the lesson** → **11HEconR** at **A-MON-P1** → Move to period **A-MON-P5**.
- **Expect:** red, `STUDENTS_FREE`: 2 students in 11HEconR have Biology HL or Chemistry HL then.

### 3. Swap two of a teacher's lessons
- **Acts as:** a teacher. **Screen:** Change request.
- **Click:** Type of change **Swap with another lesson** → **07L1GerP** at **A-FRI-P2**, then **08FLGermP** at **A-FRI-P4**.
- **Expect:** green. The two lessons trade slots and rooms.

### 4. Pathway A student picks Art and Music
- **Acts as:** IGCSE coordinator. **Screen:** Subject selection.
- **Click:** New student: Grade 9, Singapore Citizen, MTL, home language Chinese. IGCSE Pathway A, Additional Language Chinese (L2), Options Art and Music.
- **Expect:** red, `IGCSE_OPT1_HUMANITY` (the first option must be a Humanity).

### 5. IB student with no Group 2 subject
- **Acts as:** IB coordinator. **Screen:** Subject selection.
- **Click:** **New student**: Grade 11, Residency **International**, MTL status **Not applicable**, home language English. IB Diploma, leaving **Group 2 empty**: Group 1 English Literature SL, Group 3 Economics HL, Group 4 Physics HL, Group 5 Maths AA SL, Group 6 Chemistry HL.
- **Expect:** red, `IB_GROUPS_1_TO_5`: no Group 2 language. Point at this one.
- **Say:** "The other reds (45/50 lessons, 5 subjects, the HL/SL split) follow from having only 5 subjects. With Group 2 empty, the form has room for only 5."

### 6. Singapore Citizen whose only language is Spanish
- **Acts as:** IGCSE coordinator. **Screen:** Subject selection.
- **Click:** New student as in 4. Additional Language Spanish (FL), Options Economics and Art.
- **Expect:** red, `LANG_MTL_SCPR` (SC and PR students take a Mother Tongue Language).

### 7. New Korean-speaking IB student
- **Acts as:** IB coordinator. **Screen:** New-student placement.
- **Click:** Residency **International**, MTL status **Not applicable**, home language Korean. IB Diploma: Group 1 English Literature SL, Group 2 Korean B SL, Group 3 Economics HL, Group 4 Chemistry HL, Group 5 Maths AA SL, Group 6 Biology HL. **Find placements**.
- **Expect:** green at 50/50 lessons, then the top 10 of 396 clash-free combinations, each with **11SKorBP**.
- **Say:** "IB PE and study periods aren't timetabled as sets yet, so they're left out of the search (decision of 6 Dec 2026)."

### 8. Move a student into a full set
- **Acts as:** IGCSE coordinator. **Screen:** Student moves.
- **Click:** search for the student ID on the card (S0006) and pick them → From set **10FLChiP** → To set **10FLChiQ** (20/20).
- **Expect:** red, `SEAT_AVAILABLE`, with two suggestions. Click **10FLChiR**: it turns green (18 → 19 of 28). Skip 10FLChiS: it's in the timetable but has no students in the class list.

### 9. Two room changes that book the same room
- **Acts as:** the timetabler. **Screen:** Approval queue.
- **Click:** the button has already submitted two requests: **12SESSP** and **12SEnLLW**, both to room **1C1** at **A-FRI-P1**. Tick both, then **Check 2 together**.
- **Expect:** each is green alone. Together, red: `BATCH_CONFLICT`.
- **Optionally:** open R0001 and click **Approve and apply**. R0002 turns red (`ROOM_FREE`), R0001 appears in the change list for iSAMS, and the dashboard shows snapshot 2. The header badge catches up within 10 seconds.

## After the demo

Click **Reset demo** on the dashboard. It reloads the school at snapshot 1 and clears every request. The audit log is kept, and records the reset.

## If something goes wrong

- **The badge says API down:** restart the API (`docker compose up -d api`) and reload the page.
- **A scenario shows a different result:** reset the demo and run the scenario again. Scenario results assume a fresh reset.
- **A button says "only the timetabler":** switch the demo user back to Timetabler.
- **The scenario card has gone:** it closes on a page reload. Go back to the dashboard and click the scenario again.
- **A lesson shows "—" for its room:** the export has no room for it (mostly PE outdoors).
