# How to contribute

> [!IMPORTANT]
> If you use LLM / "AI" tools for your contributions, please read and follow the [Generative AI / LLM Policy][llm]

## Workflow

First off, thank you for considering to contribute!

- Only contribute code that you fully understand. See also the [AI policy][llm].
- No contribution is too small! Please submit as many fixes for typos and grammar bloopers as you can!
- Before starting big contributions, talk to us first. Don't waste energy / tokens on something that we do not want. Rejecting a huge PR is unpleasant for everybody.
- Try to limit each pull request to one change only.
- Since we squash on merge, it's up to you how you handle updates to the `main` branch. Whether you prefer to rebase on `main` or merge `main` into your branch, do whatever is more comfortable for you. Just remember to [not use your own `main` branch for the pull request](https://hynek.me/articles/pull-requests-branch/).
- Always add tests and docs for your code. This is a hard rule; patches with missing tests or documentation won't be merged.
- Once you've addressed review feedback, make sure to bump the pull request with a short note, so we know you're done.
- Don't break backwards-compatibility.
- Format the code with `just format`.
- Keep PR descriptions and code comments short and to the point.
- Format your commit message using the [conventional commit](https://www.conventionalcommits.org/) specification.

## Tests

Unit tests can be run with `just test`.

[llm]: https://github.com/loopwerk/.github/blob/main/AI_POLICY.md
