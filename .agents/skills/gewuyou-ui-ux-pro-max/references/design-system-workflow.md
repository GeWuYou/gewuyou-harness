# Overall visual direction and persistence

Read this reference only when the task needs a coherent overall visual direction or explicitly requests a maintained design-system artifact. Ordinary new pages reuse the target repository's current components, tokens and visual authorities.

## Generate advisory direction

Use the absolute `skill_dir` resolved in `../SKILL.md`. The query describes the product, audience, and dominant visual intent without private project data:

```bash
python3 "$skill_dir/scripts/search.py" "reading library content focused" --design-system -p "Library"
```

This combines product/style/color/landing/typography matches and local reasoning rules. Verify fit before applying it to existing repository tokens; generated palettes or fonts are recommendations, not a replacement authority.

Output options are `-f ascii` (default), `-f markdown`, or `--json`. Optional `--variance`, `--motion`, and `--density` accept 1–10. Low values favor restrained variation, subtle motion, or spacious layout; high values favor visual variation, complex motion, or dense layout. Motion output may include GSAP examples, which do not authorize adding GSAP or new animation infrastructure.

## Persist only within the authorized task

Persistence requires a user-requested maintained artifact. Read existing files before generating overrides, verify matches, and pass an explicit authorized project output directory:

```bash
python3 "$skill_dir/scripts/search.py" "reading library content focused" --design-system --persist -p "Library" --output-dir "<project-root>"
```

The tool writes `design-system/<project-slug>/MASTER.md` and, with `--page "catalog"`, a page file under `pages/`. Existing master/page files are skipped unless `--force` is supplied. Use `--force` only when replacing those files is explicitly authorized; reuse existing authorization for the same files and risk.

For a maintained artifact, read the master and any page override before editing a page. Page-specific choices refine the master only within the artifact; neither overrides repository authorities or user instructions. Do not regenerate an existing master merely to add a new page.
