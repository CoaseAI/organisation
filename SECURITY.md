# Security

## Reporting a vulnerability

Report a vulnerability privately, not as a public issue and not as a pull request.

1. First way: a private email to [hello@coaseai.org](mailto:hello@coaseai.org).
2. Second way: a confidential, private vulnerability report through GitHub. If the repository shows a button for private vulnerability reporting ("Report a vulnerability"), you can use it. If you see no such button, use the email.

Helpful are:

- the affected file or function and the version or commit,
- steps to reproduce,
- the effect you expect, for example a bypassed block or an extended permission.

Do not send real credentials or third-party data.

## What we are especially interested in

- bypassing the guard, approvals, the four-eyes check or the kill switch,
- evidence records that can be altered,
- text from outside that acts as an instruction,
- secrets in the repository or in the built package.

## Supported version

Fixes are made on the current state of the main branch. There is no commitment on response times and no bounty.

The security policy of the organisation is in `policies/`. Where the protection of this version ends is listed in [KNOWN-LIMITS.md](KNOWN-LIMITS.md).
