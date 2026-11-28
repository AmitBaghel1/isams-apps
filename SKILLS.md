# Skills

Each skill is a folder in `.agents/skills/<name>/` with a `SKILL.md` plus any references. Codex reads `.agents/skills/` directly. Claude Code reads `.claude/skills/`. `.claude/` is not committed, so each person creates the link once: `mkdir -p .claude && ln -s ../.agents/skills .claude/skills`. Add or change a skill in `.agents/skills/` only.

| Skill | Use it when | Main users | Source |
|---|---|---|---|
| `llm-instructions` | Writing or reviewing anything the model receives: system prompts, tool and MCP descriptions, parameter schemas, result envelopes, evidence formatting, error and missing-information text. Changes here need lead approval (see AGENTS.md) | Dev B, lead | Team skill |
| `react-best-practices` | Writing, reviewing, or refactoring React/Next.js code: data fetching, server vs client components, bundle size, re-renders | Dev C | Vercel, MIT |
| `composition-patterns` | Designing shared components: the timetable grid, validation report, slot picker, seat board. Use it to avoid piles of boolean props | Dev C | Vercel, MIT |
| `web-design-guidelines` | Reviewing UI for accessibility and interface quality before merge and before the demo. Works offline from `references/command.md` | Dev C, lead | Vercel, MIT |
| `writing` | Writing docs, READMEs, PR descriptions, the demo script, longer UI help text | Everyone | Team skill |
| `review-agent` | Defect-first, read-only review of a branch or diff before merging | Lead | Codex system skill |
| `tdd` | Building critical logic test-first: rules engine, `state.apply`, placement search, approval and batch checks, role scoping | Dev A, Dev B | Matt Pocock, MIT |
| `domain-modeling` | Adding or sharpening domain terms in `GLOSSARY.md`, or recording a decision as an ADR | Lead | Matt Pocock, MIT |
| `diagnosing-bugs` | Something is broken, failing, or slow and the cause isn't obvious | Everyone | Matt Pocock, MIT |

## Planned project skills

Write these once the code they describe exists, around days 3–5. Each should point to a real example in the repo.

* `add-rule`: add a rule function, its `rules.yaml` entry (switch + severity), pass and fail fixtures, and a test.
* `add-demo-scenario`: add a named scenario to `seed/scenarios.py`, its dashboard button, and its entry in `test_scenarios.py`.
* `build-llm-workflow`: validity in code and text from the LLM; JSON-schema output, Pydantic validation, one retry, code-side scope checks, an eval entry.
* `timetable-domain`: the 2027 prospectus rules (G7–8, IGCSE A/B, FC, IB), languages and MTL/MTL-in-lieu, the language block design, demo users, record ID formats.

## Not included

Left out because they don't fit a two-week localhost POC: react-native, react-view-transitions (animation is the first thing to cut), the Vercel deploy/optimize/CLI skills, imagegen, openai-docs, skill-installer, writing-guidelines, grilling.
