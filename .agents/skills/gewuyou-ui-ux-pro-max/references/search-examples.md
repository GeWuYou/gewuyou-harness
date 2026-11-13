# Focused search examples

Resolve `skill_dir` as shown in `../SKILL.md`; all commands use Python 3 and the actual skill directory. Choose only examples relevant to the task.

| Need | Query |
| --- | --- |
| Error navigation | `"error summary validation" --domain ux` |
| Icon labels | `"icon button accessible label" --domain icons` |
| Decorative icons | `"decorative icon aria hidden" --domain icons` |
| Keyboard access | `"focus not obscured" --domain ux` |
| Compact labels | `"badge chip label wraps" --domain ux` |
| Long headings | `"orphan heading line balance" --domain ux` |
| Accessible counts | `"live badge count screen reader" --domain ux` |
| Data presentation | `"real-time dashboard" --domain chart` |
| Vue layout details | `"chip badge overflow nowrap" --stack vue` |

Example: for a modal keyboard issue, inspect the target component reference and current behavior, then search the specific outcome and the target stack if needed:

```bash
python3 "$skill_dir/scripts/search.py" "focus not obscured" --domain ux
python3 "$skill_dir/scripts/search.py" "keyboard focus modal" --stack vue
```

Additional searchable domains include `product`, `style`, `landing`, `google-fonts`, `gsap`, and other upstream technology datasets. Their presence does not authorize adopting packages or changing the target stack. Use explicit domains when overlapping terms make automatic selection unreliable. `-n` limits results.

When a match is empty or off-topic, retry once with a narrower phrase or explicit domain/stack. If still unmatched, state that the recommendation uses general guidance, not a verified local-data result. Do not cycle through unrelated queries or fabricate output.
