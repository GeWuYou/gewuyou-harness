---
name: gewuyou-push
description: Safely publish an already committed Aruhaia task branch. Use when the user explicitly requests a push or asks to diagnose a push failure, not for implicit commits, force pushes, or remote deletion.
---

# Aruhaia Push (Gitea)

Push only with explicit user authorization, including existing authorization for the same target, scope, and risk. Root `AGENTS.md` remains authoritative. This adaptation is based on Graft revision `66164821c454c37e31626967c0bfb680c8d10777`.

Project context: these skills currently target Aruhaia. Read the target checkout’s `AGENTS.md`; project-relative paths refer to that checkout, and `<harness>` means this repository’s root. Shared `naive-ui` and `ui-ux-pro-max` skills come from the target project. Run executable helpers from the target checkout. Skills are discovered only from the harness workspace. Pass the target checkout explicitly through `<harness>/scripts/project.py --project <checkout> -- <command>`; it runs the command in that checkout and exports GEWUYOU_PROJECT_ROOT. Never infer the application checkout from the harness working directory.

## Preconditions

1. Inspect `git status --short`, `git branch --show-current`, `git rev-parse HEAD`, and the configured upstream.
2. Refuse detached HEAD, `main`, any `main-XX` pool marker, and any dirty tracked or untracked state. If a commit is needed, use `$gewuyou-commit` only when that separate action is authorized.
3. Require `<type>/<topic>` where type is `feature`, `fix`, `refactor`, `docs`, `chore`, `build`, or `ci`, and topic is lowercase kebab-case.
4. For an existing upstream with an open PR, keep the established branch name and inspect `@{upstream}..HEAD`. For a new publication, fetch `origin`, inspect the complete `origin/main..HEAD` range, and require the branch topic to describe the whole range.
5. Refuse an empty new-publication range, `feat/*`, `wt-*`, stale/unrelated names, or an ambiguous destination.

## Publish And Verify

- Push only the current confirmed branch to the Gitea `origin`. Use `git push` for its correct existing upstream, otherwise `git push --set-upstream origin <branch>`.
- Never force push, delete a remote branch, amend history, or publish another ref unless the user explicitly requests that exact operation and the state justifies it.
- Diagnose hook, authentication, network, protection, and non-fast-forward failures without weakening checks or inventing commits.
- Reuse valid gate evidence and handle local failures according to agent validation (`docs/development/agent-validation.md` in the target project); a push request does not authorize an incidental repair commit.
- The pre-push hook runs full validation for the actual pushed SHAs in disposable checkouts. Do not manually pre-run `just check` or full domain suites solely to push, and do not run the stdin-driven pre-push executor a second time. Preserve CI requirements and use focused checks for failure diagnosis.
- After a successful push, run `git ls-remote --exit-code origin refs/heads/<branch>` and require its SHA to equal local `git rev-parse HEAD`. A successful process exit alone is not publication proof.

Report branch/upstream and matching local/remote SHA, or the concrete blocker and retry step. Stop before push when ownership, validation, destination, or required history rewriting is unresolved.
