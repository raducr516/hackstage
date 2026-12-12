# Sourced by ./run and ./smoke (bash). Brings .venv up to date when the
# dependency list changed (pyproject.toml or uv.lock differ from the last sync),
# not only when .venv is missing: after a merge a library added on a branch was
# missing on the stable copy (C2). First from the uv cache alone, so it works
# with the network down when the cache is complete; then with the network.
# Always `--extra ml` (a plain `uv sync` removes torch) and `--frozen` (the lock
# in git is used as it is, never re-resolved).
ensure_env() {
  local uv="${UV:-$HOME/.local/bin/uv}"
  local stamp=".venv/.greffier-deps"
  local want
  want=$(cat pyproject.toml uv.lock | shasum -a 256 | cut -d' ' -f1)
  if [ -x .venv/bin/python ] && [ -f "$stamp" ] && [ "$(cat "$stamp")" = "$want" ]; then
    return 0
  fi
  echo "Greffier: dependențele s-au schimbat (sau lipsește .venv); uv sync --extra ml" >&2
  if ! "$uv" sync --extra ml --frozen --offline; then
    echo "Greffier: cache-ul uv nu ajunge; încerc cu rețea" >&2
    "$uv" sync --extra ml --frozen || return 1
  fi
  echo "$want" > "$stamp"
}
