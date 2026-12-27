# Contributing

Contributions from outside are not merged. Requests are handled as support cases, and we decide whether to build them in.
The support way is an issue in this repository. Do not report vulnerabilities there, follow `SECURITY.md` instead.

## Process

1. Describe in an issue what you want to change and why. It becomes a support case.
2. You may send a proposal along as a pull request, small and limited to one topic, with a test for changed behaviour. Skipped tests do not count as passing.
3. The checks run with Python and `unittest`, the commands are in `model/platforms.yaml`.
4. No secrets, no personal data of third parties and no content you do not hold the rights to.

## What happens to a pull request

1. A pull request with DCO is treated as a request. It is not merged.
2. It is closed with an answer that points you to the support way, an issue in this repository.
3. The request is kept as a ticket in our backlog. We decide whether and how to build it in.
4. If we take it up, we write the change ourselves. It appears in a later snapshot of this repository.
5. No commit from outside enters the history of this repository.

## The Developer Certificate of Origin (DCO) is required

Every commit you send along needs a `Signed-off-by` line under the Developer Certificate of Origin 1.1 (https://developercertificate.org/).
With it you confirm that you may submit the contribution under the licenses of this repository. Git adds the line with:

```
git commit -s
```

We do not build in proposals without `Signed-off-by`.

## License of contributions

Code is under Apache License 2.0 (`LICENSE`), texts (Markdown) are under CC BY 4.0 (`LICENSE-docs`). There is no separate Contributor License Agreement.

## Thanks

Whoever contributed to a feature, also through a request that we built in ourselves, is named in `CHANGELOG.md` under "Thanks per feature", if they wish.
