# Security policy

Security fixes go to `main` and the latest release. Older releases are not
patched.

## Reporting a vulnerability

Use GitHub's
[private vulnerability reporting](https://github.com/hoysengleang/open-vision-search/security/advisories/new).
Do not post details in a public issue or pull request.

Please include the affected version or commit, your configuration and search
backend, steps to reproduce, and the impact. Cross-tenant data access and
server-side request forgery are the most serious classes of bug here.

I aim to reply within a few days. There is no bug bounty.

## Threat model

See [docs/security.md](docs/security.md). In production, set `API_KEY`, restrict
`CORS_ALLOW_ORIGINS`, keep `ALLOW_PRIVATE_URLS=false`, and put the API behind
TLS.
