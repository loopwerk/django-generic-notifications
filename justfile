test:
  uv run pytest

format:
  uv run ruff format .

check:
  uv run ruff check . && uv run mypy .

# Sets the version in pyproject.toml, commits it and pushes it with a matching tag, which publishes the release.
release version:
  uv version {{version}}
  git commit -m "Release {{version}}" pyproject.toml uv.lock
  git tag {{version}}
  git push --atomic origin HEAD {{version}}
