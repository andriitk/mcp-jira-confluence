# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Optional Confluence support (`CONFLUENCE_ENABLED`): `get_page`, `search_pages` and `add_page_comment`.
- `get_issue` lists linked Confluence pages and web links.
- Macros that cannot be rendered are marked in the text instead of disappearing.

### Fixed
- Sign-in works when Atlassian lists the same site once per product.

### Security
- The access log no longer contains query strings, which carried one-time OAuth codes and state.

## [0.1.0] - 2026-11-08

### Added
- Tools: `get_issue`, `get_attachment`, `search_issues`, `whoami`, `add_comment`, `create_issue`.
- Per-user Atlassian OAuth 2.0 (3LO) for MCP clients, with transparent token refresh.
- Attachment previews: images inline, video and animated GIF frames, text files.
- Markdown to Atlassian Document Format for comments and descriptions, and back for reading.
- One container per Jira site; `just init/up/down/logs/ps` for local instances.
- OAuth state storage: encrypted local files (default), or Redis / DynamoDB with Fernet encryption for replicas and
  serverless (`OAUTH_STORAGE`).
- Dynamic client registration by default; Client ID Metadata Documents optional (`OAUTH_ENABLE_CIMD`).

### Security
- Previews of attachments are bounded: GIF frame cap, decompression-bomb guard, decoding off the event loop with a
  timeout.
