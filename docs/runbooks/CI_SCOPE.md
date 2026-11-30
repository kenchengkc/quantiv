# CI scope

Critical CI prioritizes deterministic correctness of source, data contracts, model-control logic, security boundaries, and deployable artifacts. Expensive or cosmetic browser checks should remain visible but should not obscure failures in those core gates.

Changes to `main` land through an up-to-date pull request. Required GitHub Actions checks cover frontend release preparation, frontend build and unit tests, Playwright, backend tests, data pipeline tests, the quote worker, the Railway image, and both CodeQL languages. The ruleset blocks force pushes and branch deletion.

Publication PRs use the same checks. Trusted producers cache only the verified public manifest and archive under the hash of the proposed Git pin. Each CI consumer verifies that pin again before building or testing. A cache miss fails the build. To recover an expired entry for an earlier merged pin, see the [frontend recovery runbook](FRONTEND_R2_RECOVERY.md).
