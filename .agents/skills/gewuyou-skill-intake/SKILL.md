---
name: gewuyou-skill-intake
description: Evaluate external coding skills before adopting them into Aruhaia. Use when installing, copying, adapting, upgrading, or proposing a project-level skill.
---

# Aruhaia Skill Intake

Adopt only guidance that improves work within Aruhaia's established stack and repository boundaries.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Workflow

1. Read the candidate skill, its metadata, license, references, scripts, and assets before changing the project.
2. Identify its intended framework, package manager, write scope, generated artifacts, external effects, and maintenance source.
3. Compare it with root `AGENTS.md` and the current repository. Separate reusable principles from product-specific conventions.
4. Preserve source, revision, license, and attribution. Project-owned skills may be directly maintained as local forks; record retained upstream resources and intentional adaptations in metadata. A small wrapper remains useful when it avoids duplicating a stable upstream resource, but is not required.
5. Validate new or changed local skills with the bundled `quick_validate.py` and report unresolved conflicts.

## Compatibility rules

- Frontend guidance must support Vue 3, TypeScript, Vite, Naive UI, Pinia, Vue Router, and Bun.
- Reject or adapt requirements for React, Tailwind, shadcn, TDesign, npm, Yarn, pnpm, or a second component-library baseline.
- Keep design-intelligence output advisory. Translate generic or HTML/Tailwind defaults into Vue 3, direct on-demand Naive UI imports, existing theme tokens, and Aruhaia page ownership before implementation.
- Do not persist generated design-system files, install fonts/icons/animation packages, or introduce global styling infrastructure unless the active task explicitly requests and authorizes that change.
- Exclude `frontend/node_modules` from inspection and mutation. Do not vendor dependency source into a skill.
- A skill may narrow work, but must not expand user authorization, create another contract authority, or override repository validation commands.
- Keep descriptions discriminating and entries concise; route substantial mode-specific procedures to references without hiding essential ownership or authorization constraints. Keep automatic discovery unless the user requests explicit-only invocation.
- Upgrade local forks by explicitly comparing and merging upstream changes with recorded project adaptations. Do not overwrite local guidance through a blind reinstall or imply that the upstream revision describes locally changed files exactly.

Report the source, installed version or revision, retained files, adaptations, validation result, and remaining risks.
