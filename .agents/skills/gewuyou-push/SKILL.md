---
name: gewuyou-push
description: Publish an already committed branch when the user requests a push or push diagnosis.
---

# Push

Verify the selected repository, remote, branch, upstream and commits to publish. Follow its installed hook and publication policy. Reuse existing authorization for the same scope. Do not force-push, delete remote refs or publish other branches without specific authorization. Report the pushed revision and CI status separately; successful transport is not successful CI.

Reuse applicable commit-preparation evidence; do not repeat local checks or expand to full gates merely because the user requests a push. Changed relevant inputs, concrete failures or an explicit validation request justify affected checks. Do not treat missing evidence as a pass.
