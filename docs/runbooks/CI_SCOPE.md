# CI scope

Critical CI prioritizes deterministic correctness of source, data contracts, model-control logic, security boundaries, and deployable artifacts. Expensive or cosmetic browser checks should remain visible but should not obscure failures in those core gates.

Maintainers can push directly to `main`. The ruleset blocks force pushes and deletion. CI and Security run on maintainer pushes. They cover frontend release preparation, frontend build and unit tests, Playwright, backend tests, data pipeline tests, the quote worker, the Railway image, and both CodeQL languages.

Automated frontend and S&P 500 updates run those same workflows on the exact candidate commit before advancing `main`. Trusted producers cache the verified public manifest and archive under the hash of the proposed Git pin. Each CI consumer verifies that pin again before building or testing. A cache miss fails the build. See the [frontend recovery runbook](FRONTEND_R2_RECOVERY.md) to recover an expired entry for an earlier pin.
