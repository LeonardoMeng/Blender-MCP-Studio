# Rules for contributors and coding agents

These rules apply to people and to AI coding tools.

## Commits and pull requests

- Never credit Claude or another AI tool. Author and committer are the person responsible for the change. Leave out lines such as `Co-Authored-By: Claude`, `Claude-Session` and `Generated with Claude Code`, even when a tool adds them by default.
- Write messages in English with a short prefix, such as `feat:`, `fix:` or `docs:`.

## Content

- Write code, messages and documentation in English. Chinese is only kept where programs need it, such as search terms and bilingual test data.
- Do not commit personal data, local paths, credentials, or assets without the right to redistribute them.
- Do not copy code from mcp-for-blender. It is GPL from 2.4.0 on, and this project is MIT.

## Tests

Run `.venv/bin/python -m unittest discover -s tests` before committing. See [Development](README.md#development) for the tests that need Blender.
