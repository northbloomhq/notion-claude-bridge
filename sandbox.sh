#!/bin/sh
# Run a command inside a bubblewrap jail for bot-requested work.
#
#   sandbox.sh <workdir> <statedir> -- <command...>
#
# Inside the jail:
#   - <workdir> is the only project directory, mounted read-write at /work
#   - <statedir> is the jail's HOME (Claude Code config, pnpm store, caches)
#   - /usr, /etc etc. are read-only; the real home directory is not visible
#   - setuid binaries (sudo, doas) cannot elevate: bwrap sets no_new_privs
#   - no GitHub, Notion or Cloudflare credentials are passed in
#   - the network is shared (Anthropic API, npm registry)
set -eu
work=$1; state=$2; shift 2
[ "$1" = "--" ] && shift
mkdir -p "$state/home"

exec bwrap \
	--unshare-all --share-net --die-with-parent --new-session \
	--ro-bind /usr /usr \
	--ro-bind /etc /etc \
	--symlink usr/bin /bin --symlink usr/sbin /sbin \
	--symlink usr/lib /lib --symlink usr/lib64 /lib64 \
	--ro-bind /opt /opt \
	--proc /proc --dev /dev --tmpfs /tmp --tmpfs /run --tmpfs /var/tmp \
	--ro-bind-try /run/systemd/resolve /run/systemd/resolve \
	--bind "$state/home" /home/worker \
	--ro-bind "$(readlink -f "$HOME/.local/bin/claude")" /home/worker/.local/bin/claude \
	--bind "$work" /work \
	--chdir /work \
	--clearenv \
	--setenv HOME /home/worker \
	--setenv USER worker \
	--setenv PATH /home/worker/.local/bin:/usr/bin:/bin \
	--setenv LANG C.UTF-8 \
	--setenv TERM dumb \
	--setenv CI 1 \
	--setenv DISABLE_AUTOUPDATER 1 \
	--setenv CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC 1 \
	${CLAUDE_CODE_OAUTH_TOKEN:+--setenv CLAUDE_CODE_OAUTH_TOKEN "$CLAUDE_CODE_OAUTH_TOKEN"} \
	${SANDBOX_EXTRA_ENV:-} \
	"$@"
