<div align="center">

# mcp-jira-confluence

**A lightweight Jira and Confluence Cloud MCP server for your local agent harness.**

Your agent reads the task, its screenshots and videos, and the Confluence pages behind it. Then it does the work and
reports back on the ticket.
Each person signs in with their own Atlassian account. Nothing can be edited or deleted.

[![CI](https://github.com/andriitk/mcp-jira-confluence/actions/workflows/ci.yml/badge.svg)](https://github.com/andriitk/mcp-jira-confluence/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.14%20%7C%203.15-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-6E56CF)
![Docker](https://img.shields.io/badge/runs%20in-Docker-2496ED?logo=docker&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Quick start](#quick-start) · [Tools](#tools) · [Confluence](#confluence) · [Several Jira sites](#several-jira-sites) · [Configuration](#configuration) · [Deploying](#beyond-localhost) · [Security](#security)

</div>

---

> **Built for a local harness.** mcp-jira-confluence runs as a small container next to your agent and is reached on
> `localhost`. The same image also runs as a standalone service on any cloud. Going from laptop to team service
> takes infrastructure changes only: a TLS endpoint and shared, encrypted state in Redis or DynamoDB, both built in.
> See [Beyond localhost](#beyond-localhost).

## Why

Agents are good at coding against a ticket, but only if they can actually *read* it: the description, acceptance
criteria, comment thread, the screenshot or screen recording that shows the bug, and the document that explains the
design. mcp-jira-confluence gives them that with a deliberately small surface:

- 🔐 **Per-user OAuth 2.0.** You approve access in the browser through your normal Atlassian login (SSO works). There
  are no API tokens in config files, and every call carries your own Atlassian permissions.
- 🖼️ **Sees attachments.** Images arrive inline. Videos and GIFs arrive as timestamped frames. Logs and other text
  files arrive as text.
- 📄 **Reads the linked documents.** Turn on [Confluence](#confluence), and the agent opens the pages a ticket refers to,
  searches for others, and comments on them.
- 🛡️ **Safe by design.** The agent can read, comment and create issues. It cannot edit, transition or delete anything.
- 🏢 **One instance per Atlassian site.** If you work across organisations, each site gets its own container and its own
  sign-in, and the agent knows which is which.
- 🪶 **Lightweight.** Six Jira tools, three optional Confluence tools. No database is needed for local use.

## How it works

```mermaid
flowchart LR
    subgraph harness["Your machine / agent harness"]
        agent["AI agent<br/>(Claude Code, any MCP client)"]
    end
    subgraph server["mcp-jira-confluence container"]
        mcp["MCP endpoint<br/>/mcp"]
        oauth["OAuth server<br/>for MCP clients"]
        tools["Tools<br/>read · comment · create"]
        store[("Encrypted<br/>OAuth state")]
    end
    subgraph atlassian["Atlassian Cloud"]
        idp["Atlassian login<br/>(your SSO)"]
        jira["Jira REST API"]
        wiki["Confluence REST API<br/>(optional)"]
    end
    agent -- "MCP over HTTP" --> mcp
    agent -. "sign in (browser)" .-> oauth
    oauth -. "OAuth 2.0 (3LO)" .-> idp
    oauth --- store
    mcp --> tools
    tools -- "as the signed-in user" --> jira
    tools -. "as the signed-in user" .-> wiki
```

To your MCP client, mcp-jira-confluence is an OAuth-protected server. To Atlassian, it is an OAuth app. Your Atlassian
tokens never leave the server: they are stored encrypted and refreshed automatically, and the client only holds a
token for mcp-jira-confluence itself. The full flow is described in [docs/authentication.md](docs/authentication.md).

## Tools

**Jira**

| Tool | Access | Description |
|---|:---:|---|
| `get_issue` | read | The issue as Markdown: fields, description, filled-in custom fields (acceptance criteria, sprint, …), subtasks, linked issues, linked pages and web links, attachment list and comments |
| `get_attachment` | read | Shows an attachment: images inline, videos and animated GIFs as timestamped frames, text files as text |
| `search_issues` | read | JQL search, one compact line per issue |
| `whoami` | read | Which site and account this instance acts as |
| `add_comment` | write | Posts a comment written in Markdown (headings, lists, code, links) and returns a direct link to it |
| `create_issue` | write | Creates an issue: Markdown description, type, labels, priority, parent, optional self-assignment |

**Confluence** (optional, [off by default](#confluence))

| Tool | Access | Description |
|---|:---:|---|
| `get_page` | read | A page as Markdown, from its link or id: content, attachment names, and footer and inline comments with replies. Long pages come in parts |
| `search_pages` | read | CQL search: title, space, link and a short excerpt per result |
| `add_page_comment` | write | Posts a comment written in Markdown under a page and returns a link to it |

A typical request:

> *Read ABC-123 and the design page it links to, implement it, open a pull request, and leave the PR link as a comment
> on the ticket.*

## Quick start

**Prerequisites:** Docker, [`just`](https://github.com/casey/just), an MCP client with OAuth support (for example,
[Claude Code](https://code.claude.com)).

### 1. Create an Atlassian OAuth app

Open the [Atlassian developer console](https://developer.atlassian.com/console/myapps/), signed in with the account
you use for the Jira site.

1. **Create → OAuth 2.0 integration**, access type **Resource-level**.
2. **Permissions → Jira API → Add → Configure → Classic scopes**: `read:jira-work`, `write:jira-work`, `read:jira-user`.
3. **Authorization → OAuth 2.0 (3LO)**: callback URL `http://localhost:8711/auth/callback` (use the port you will
   publish).
4. **Settings**: copy the client ID and the secret.

To read Confluence pages as well, add its scopes now or later: see [Confluence](#confluence).

### 2. Configure and start an instance

Instance configuration lives outside the repository, in `~/.config/mcp-jira-confluence/<name>.env` (mode `0600`):

```bash
git clone https://github.com/andriitk/mcp-jira-confluence.git && cd mcp-jira-confluence

# Create ~/.config/mcp-jira-confluence/acme.env
just init acme 8711

# Fill in JIRA_SITE_URL, ATLASSIAN_CLIENT_ID and ATLASSIAN_CLIENT_SECRET
$EDITOR ~/.config/mcp-jira-confluence/acme.env

# Build the image and start it on 127.0.0.1:8711
just up acme
```

### 3. Connect your agent and sign in

```bash
claude mcp add --transport http jira-acme http://localhost:8711/mcp
```

In Claude Code, run `/mcp`, select `jira-acme`, and choose **Authenticate**. In the browser, approve the
connection, log in to Atlassian, and accept access for your site. Your session survives restarts.

Other MCP clients work the same way: point them at `http://localhost:<port>/mcp`, and they discover the sign-in
flow automatically. See [docs/clients.md](docs/clients.md).

## Confluence

Tickets often point to a design document or a decision page. With Confluence turned on, the agent can open those pages,
find others and comment on them, with the same sign-in and on the same site. It is off by default, because the OAuth app
needs more permissions.

1. In the OAuth app, open **Permissions → Confluence API → Add → Configure** and select five scopes:

   | Tab | Scopes |
   |---|---|
   | Classic scopes | `search:confluence` |
   | Granular scopes | `read:page:confluence`, `read:comment:confluence`, `write:comment:confluence`, `read:attachment:confluence` |

2. Add `CONFLUENCE_ENABLED=true` to the instance's env file and run `just up <name>`.
3. Sign in again, so that Atlassian asks for the new permissions. In Claude Code: `/mcp` → `jira-acme` → **Clear
   authentication** → **Authenticate**.

Good to know:

- Only pages on `JIRA_SITE_URL` are read. Links to other sites are refused.
- Attachments on a page are listed by name; their contents, including images, are not shown.
- Macros that cannot be rendered are marked in the text, so the agent knows that something is missing.
- Blog posts and whiteboards are not supported.
- A sign-in without the Confluence scopes keeps its Jira tools.

## Several Jira sites

Run one instance per site. They share one image and differ only in their env files.

```mermaid
flowchart LR
    subgraph projects["Projects on your machine"]
        p1["~/work/acme/*"]
        p2["~/work/globex/*"]
    end
    subgraph containers["Same image, two instances"]
        i1["jira-acme<br/>127.0.0.1:8711"]
        i2["jira-globex<br/>127.0.0.1:8712"]
    end
    s1["acme.atlassian.net"]
    s2["globex.atlassian.net"]
    p1 --> i1 --> s1
    p2 --> i2 --> s2
```

```bash
just init globex 8712 && $EDITOR ~/.config/mcp-jira-confluence/globex.env && just up globex
```

Each instance announces which organisation it belongs to (`JIRA_INSTANCE_NAME`, optional `JIRA_AGENT_HINT`) and
rejects tokens issued for any other site. To show an instance only in the projects where it belongs, register it
per project rather than globally; [docs/clients.md](docs/clients.md#one-site-per-project) shows how.

| Command | What it does |
|---|---|
| `just ps` | List running instances |
| `just logs <name>` | Follow an instance's log |
| `just down <name>` | Stop an instance; its sign-ins are kept |
| `just up <name>` | Start or update an instance |

## Configuration

All settings are environment variables. See [`.env.example`](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| **Instance** | | |
| `JIRA_SITE_URL` | required | `https://<site>.atlassian.net`; tokens for other sites are rejected |
| `ATLASSIAN_CLIENT_ID` / `ATLASSIAN_CLIENT_SECRET` | required | The OAuth 2.0 (3LO) app |
| `CONFLUENCE_ENABLED` | `false` | Offer the [Confluence](#confluence) tools for the same site |
| `JIRA_INSTANCE_NAME` | `Jira` | Label shown to the agent |
| `JIRA_AGENT_HINT` | | Extra guidance for the agent, e.g. when to use this instance |
| **Network & OAuth** | | |
| `BASE_URL` | `http://localhost:8000` | Public URL of the server; OAuth redirects are built from it |
| `BASE_API_PATH` | | Mount prefix behind a shared ingress, e.g. `/api/jira` |
| `ALLOWED_CLIENT_REDIRECT_URIS` | any | Comma-separated callback patterns for MCP clients |
| `OAUTH_CONSENT` | `always` | `always`: show the consent screen for every client authorization; `remember`: skip it for approved clients |
| `OAUTH_ENABLE_CIMD` | `false` | Accept URL-based client IDs (Client ID Metadata Documents) in addition to dynamic registration |
| `JWT_SIGNING_KEY` | derived | Signs the tokens issued to MCP clients; set explicitly in production |
| **State** | | |
| `OAUTH_STORAGE` | `file` | `file`, `redis`, or `dynamodb` |
| `OAUTH_STORAGE_ENCRYPTION_KEY` | | Fernet key; required for `redis` and `dynamodb` |
| `OAUTH_REDIS_URL` | | `redis://` or `rediss://` |
| `OAUTH_DYNAMODB_TABLE` / `_REGION` / `_ENDPOINT_URL` | `mcp-jira-confluence-oauth` | DynamoDB table; created on first use if missing |
| **Local conveniences** | | |
| `DOWNLOADS_DIR` / `HOST_DOWNLOADS_DIR` | | Also save attachments where a local agent can open them (`just up` sets these) |
| `ENVIRONMENT` / `LOG_LEVEL` | `local` / `info` | Any `ENVIRONMENT` other than `local` switches to JSON logs |

## Beyond localhost

The container is production-shaped: it runs as non-root, works with a read-only root filesystem, exposes a health
check at `/health`, and is stateless when backed by shared storage.

```mermaid
flowchart LR
    clients["Agents of your team"] -- HTTPS --> lb["TLS proxy / load balancer<br/>jira-mcp.example.com"]
    lb --> r1["mcp-jira-confluence replica"]
    lb --> r2["mcp-jira-confluence replica"]
    r1 & r2 --> state[("Redis or DynamoDB<br/>encrypted OAuth state")]
    r1 & r2 --> jira["Jira and Confluence Cloud"]
```

| Target | Status | What changes |
|---|---|---|
| Laptop / local harness | ✅ Ready | `just up` |
| Single VM (EC2, Compute Engine, …) | ✅ Ready | TLS proxy in front, `BASE_URL`, a volume for `/data` |
| Containers (ECS/Fargate, Kubernetes, Cloud Run) | ✅ Ready | Plus `OAUTH_STORAGE=redis` or `dynamodb` for several replicas |
| Serverless (AWS Lambda) | 🧩 Adapter needed | Run the image with the AWS Lambda Web Adapter and `OAUTH_STORAGE=dynamodb` |

The step-by-step guide, including the Atlassian app settings for a shared deployment, is in
[docs/deployment.md](docs/deployment.md).

## Security

- **Your identity, your permissions.** Every call runs as the signed-in user; there is no shared service account.
- **Site-pinned tokens.** A token is accepted only if Atlassian confirms it grants the Jira scopes on the configured
  site.
- **No destructive tools.** Writes are limited to comments and new issues, and all are annotated as
  writes, so clients can ask for confirmation.
- **Clean logs.** Query strings, which carry one-time OAuth codes, are kept out of the access log.
- **Encrypted state.** OAuth state is encrypted at rest, in local files or in Redis/DynamoDB.
- **Hardened by default.** Every request has its Host and Origin validated (DNS-rebinding protection). `just up`
  publishes on `127.0.0.1` only, and the container drops all Linux capabilities.
- **Nothing private in git.** Instance configs and downloaded attachments live outside the repository.

Please report vulnerabilities privately; see [SECURITY.md](SECURITY.md).

## Development

```bash
just tests     # lint, format check and tests in Docker (Python 3.15)
just lint      # apply lint fixes and formatting
just lock      # refresh uv.lock
```

The tool schemas are snapshot-tested, because they are the contract MCP clients rely on. Contributions are
welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
