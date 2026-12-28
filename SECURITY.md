# Security

This is a personal prototype, not production software, and it never writes to
GitHub. To report a vulnerability, use GitHub's private vulnerability reporting
on this repository (Security tab, "Report a vulnerability") instead of a public
issue.

Never commit a `GITHUB_TOKEN` or any other credential. The token is read only
from the environment and should have no scopes.
