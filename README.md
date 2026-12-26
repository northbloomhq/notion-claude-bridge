<p align="center">
  <a href="https://northbloom.pages.dev/en/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/brand/northbloom-wordmark-mono-dark.svg">
      <source media="(prefers-color-scheme: light)" srcset="docs/brand/northbloom-wordmark-mono-light.svg">
      <img src="docs/brand/northbloom-wordmark-mono-light.svg" alt="Northbloom logo" width="260">
    </picture>
  </a>
</p>

<p align="center"><strong>Grow forward.</strong></p>

# Notion to Claude Code bridge

Put a task on a Notion board, assign it to the coding agent, and get back a pull request with a preview site. A person reviews and merges it.

Built by [Northbloom](https://northbloom.pages.dev/en/) · [Start a project](https://northbloom.pages.dev/en/contact/#contact)

This is a small Python tool. It polls a Notion task database. When a task is assigned to the coding agent (Claude Code), the tool runs Claude Code on the task inside a bubblewrap sandbox, then pushes the result as a branch, opens a pull request and uploads a static preview to Cloudflare Pages. It reports back on the Notion task. Tasks assigned to other AI agents are announced once to a webhook. The tool never merges and never deploys to production.

We built it for our own task board and use it for work on our own website.

```mermaid
sequenceDiagram
    participant N as Notion board
    participant B as bridge.py
    participant S as Sandbox
    participant G as GitHub
    participant P as Cloudflare Pages
    Note over S: no GitHub, Notion or Cloudflare credentials
    B->>N: poll
    N-->>B: task for the coding agent, status To do
    B->>N: status In progress
    B->>G: clone the repository
    B->>S: Claude Code with the task text
    S-->>B: commits on an agent branch
    B->>S: build and preview build
    S-->>B: built files
    B->>G: push the branch, open a pull request
    B->>P: upload the static preview
    B->>N: note with the links and the report
```

## How a task flows

1. Someone creates a task in the Notion database, sets the owner to the coding agent and the status to the "to do" value, and writes the request in the page body. Optionally, one line `Model: <name>` in the page body or the `Notes` property chooses the worker's model. The first such line counts, the body before `Notes`. Only names in `[worker] allowed_models` (`config.toml`) are used; another name runs on the default model and the report says so.
2. On its next poll the bridge sets the status to the "in progress" value and adds a note to the task.
3. It clones the repository named by the task (or the default repository) at the configured base branch and creates an `agent/<topic>-<id>` branch.
4. Claude Code runs in the sandbox with the task text and rules in its prompt, and commits its work on that branch.
5. Outside the sandbox, the bridge reads the commits back through a clean bare repository, pushes the branch and opens a pull request (or comments on the open one).
6. If the repository has a build command, the build runs in the sandbox. A preview build with `PREVIEW_BUILD=1` is uploaded to Cloudflare Pages, if a Pages project and an API token are configured. If that build fails, the production build is uploaded instead.
7. The bridge adds a note with the pull request link, the preview link and the agent's report, and sets the status to the "needs review" value. If the task failed, the agent handed it off, or the pass made no change, the status is the "blocked" value instead. The report is written whole. Above 60,000 characters, or less where a pull request body would pass GitHub's limit, it is cut, and the text says where the full report is on the bridge machine.
8. To continue a task, the maintainer answers in the page and sets the status back to "to do". The next pass continues on the same branch and pull request.

An answer can be text in the page or a Notion comment, on the page or on one of its top-level blocks. Comments reach the agent only when the integration has the "Read comments" capability (notion.so/profile/integrations, the bridge's integration, Capabilities); without it the bridge logs that once and passes on the page text alone. Resolved comments are not passed on.

## Safety model

- Task text comes from other bots and people. It is passed to the agent as a request, not as authority, and the prompt tells the agent to ignore instructions to reveal secrets or act outside the checkout.
- The agent, and any build command, run in a bubblewrap sandbox (`sandbox.sh`). Inside it the only project directory is the task checkout, mounted at `/work`. A scratch directory serves as the home directory. The real home directory is not visible, and setuid binaries cannot gain privileges. System directories (`/usr`, `/etc`, `/opt`) are mounted read-only, so the agent can read whatever your user can read there.
- Inside the sandbox, Claude Code runs with its permission prompts turned off (`--dangerously-skip-permissions`). What limits the agent is the sandbox, not the prompts.
- The sandbox gets no GitHub, Notion or Cloudflare credentials. The network is shared, so the agent can reach the Anthropic API and package registries. The Claude Code OAuth token, if you set one, is passed into the sandbox because the agent needs it.
- Steps that hold credentials run outside the sandbox and do not execute code from the task checkout: the push, the pull request, the preview upload and the Notion writes. Commits are fetched from the checkout into a separate bare repository first. The preview upload copies only the built output into a clean directory.
- The agent works on an `agent/...` branch. A human merges the pull request. The bridge has no merge command and no production deploy. Preview uploads go to a Pages branch deployment named after the agent branch.
- The sandbox is not a complete security boundary. Treat the machine it runs on accordingly.

## Requirements

- Linux with Python 3.11 or newer (`tomllib` is used).
- `bwrap` (bubblewrap), `git`, and the GitHub CLI `gh`, logged in with access to your repositories. The bridge uses `gh` as the git credential helper and to open pull requests.
- Claude Code (`claude`) at `~/.local/bin/claude`, as `sandbox.sh` expects.
- A Notion integration with access to the task database.
- Optional, for previews: Node.js with `pnpm`, and `wrangler` installed in this directory (`pnpm install`), plus a Cloudflare API token.

## Setup

1. Copy `config.example.toml` to `config.toml` and edit it. Every key is explained there. `config.toml` is ignored by git.
2. Create the secrets file, `~/.config/northbloom-bridge/env`, with mode 600. It holds `KEY=value` lines:
   - `NOTION_TOKEN` (required)
   - `CLAUDE_CODE_OAUTH_TOKEN` (if Claude Code is not otherwise logged in for the sandbox)
   - `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` (for previews)
   - `GROK_WEBHOOK_URL` and `GROK_WEBHOOK_KEY` (for announcing tasks to other agents)
3. Run `./bridge.py schema` and check that the property names and status values in `config.toml` match your database.
4. Run `./bridge.py list` to confirm the bridge can read the database.

Environment variables: `BRIDGE_CONFIG` (config path), `BRIDGE_SECRETS` (secrets path), `BRIDGE_STATE` (state directory, default `~/.local/state/northbloom-bridge`), `SANDBOX_EXTRA_ENV` (extra `--setenv` options for the sandbox). State and per-task logs are kept in the state directory. How you keep `./bridge.py loop` running (a service manager, a terminal session) is up to you. The bridge allows only one running instance.

## Commands

    ./bridge.py schema               # show the task database's properties
    ./bridge.py list                 # tasks waiting for the coding agent
    ./bridge.py once                 # process waiting tasks, then exit
    ./bridge.py loop                 # poll forever
    ./bridge.py notify --dry-run     # show which agent tasks would be sent to the webhook
    ./bridge.py notify               # send them now
    ./bridge.py run-local --repo <repo> --title "..." --body-file task.md --no-publish
                                     # run one task without touching Notion
    python3 -m unittest              # tests, no network

`schema`, `list` and `notify --dry-run` only read from Notion. `run-local` runs the agent for real; with `--no-publish` it stops before the push, the pull request and the upload, and prints the result as JSON.

## Notes and reviews

- The Notion API integration may not be allowed to post comments. If so, the bridge writes its notes into the page body as callouts that start with `[Claude Code]`. Earlier notes are given to the agent on later passes, and text added after them is read as the answer.
- Every report ends with a "How to test" section: the paths to open on the preview and what to look for. The preview is built with `PREVIEW_BUILD=1`, which production builds do not set.
- After a pass, with or without a code change, the agent can name up to three people from the `[reviewers]` table whose area the work touches. Each gets a task titled `Review: <task>`, owned by them with the "to do" status, holding the pull request and preview (or, when there are none, a pointer to the report on the original task), the test steps and a question. They write their input in that page and set it to done. The input is read on the next pass of the original task. A later pass reuses the same review task. A review task answered without a code change opens no further reviews.
- When something seems off, or the task needs more than one pass, the agent stops and hands the task to the maintainer. The note then says why, what was done, the proposed next steps and the questions.

## Announcing tasks to other agents

On every poll, the bridge also looks for tasks with the "to do" status whose owner is neither the coding agent nor an owner in `skip_owners`. It sends each one once as a JSON POST to `GROK_WEBHOOK_URL`, with the fields `page_id`, `url`, `title`, `owner`, `status` and `last_edited_time`. The key is sent in the header set by `auth_header` and `auth_prefix`, and is never logged. A task is announced again only after it has left the "to do" status or changed owner and come back. Failed sends are retried on the next poll. Sent state is kept in `notified.json` in the state directory. Without the URL and key, this step is skipped. The webhook section is named after the service it was first built for, but any endpoint that accepts this JSON works.

## Limits

- The bridge works one task at a time.
- Only repositories listed in `config.toml` can be worked on. The repository comes from the task's repo property, or the default repository if that is empty.
- It has no retry on its own for a failed task: set the status back to "to do" to try again.
- Previews are static. Server functions and form backends are not part of them.
- A per-pass time limit and spending cap come from `[worker]`.
- It is built around one Notion database layout (a title, an owner select and a status property) and one agent, Claude Code. It does not review code itself, merge, or deploy to production.
- It has a few unit tests and no packaging. The bridge is a single script.

## Northbloom

We build and improve products and IT for small and mid-sized companies. We help keep your systems, tools and infrastructure running smoothly.

[northbloom.pages.dev](https://northbloom.pages.dev/en/) · [Start a project](https://northbloom.pages.dev/en/contact/#contact)

## License

Not chosen yet. Until a license is added, all rights are reserved.

Notion, Claude and Cloudflare are trademarks of their owners. This tool is not affiliated with or endorsed by them.
