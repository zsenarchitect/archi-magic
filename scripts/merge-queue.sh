#!/usr/bin/env bash
# Merge a batch of pull requests into protected main, one at a time, in the order given.
# See CONTRIBUTING.md, "Merging several PRs into protected main".
# Comment check: before it changes a pull request (before update-branch) and again just
# before gh pr merge, the script stops when the pull request has any comment, review or
# line comment, or when an issue that its body names (Closes, Fixes, Resolves or Refs #n)
# got a comment after the work started. The check prints a SHA-256 digest of that exact
# comment snapshot. Read those comments, then use --ack <n>:<digest> for that snapshot
# only. The snapshot just before the merge must have the same digest as the first
# snapshot of the run, also when the snapshot is empty. A new, edited or deleted
# comment changes the digest and stops the merge. The last read and gh pr merge are
# two calls, so a comment can still land between them; the window is small, not zero.
# --check-only <pr> ... runs only this check (any state, changes nothing, no lock).
usage() {
  cat <<'EOF'
Usage: bash scripts/merge-queue.sh [--dry-run] [--wait [--wait-timeout <seconds>]] [--ack <pr>:<digest> ...] <pr>[:<sha>] [<pr>[:<sha>] ...]
       bash scripts/merge-queue.sh --check-only <pr> [<pr> ...]

Merges the pull requests one at a time, in the order given, as ONE run.
For each pull request the script:
  0. checks for comments nobody read (see "Comment check" below),
  1. updates the branch when its state is BEHIND,
  2. waits until every check on the current head commit passed,
  3. checks for comments again, then merges with:
     gh pr merge --merge --match-head-commit <head>.
It stops at the first problem. Fix the cause, then run it again with the
pull requests that are left.

Pin a reviewed head:
  <pr>:<sha> (full SHA or a prefix of at least 7 characters) pins the head you
  reviewed. When the head of that pull request does not match, the script stops
  before it changes anything on that pull request. Use the pinned form after a
  review. A plain <pr> accepts the head that is open when the run reaches it.

Comment check:
  The script stops (exit 1) and merges nothing more when:
  - the pull request has an issue comment, a review or a line comment, or
  - an issue that the pull request body names (Closes, Fixes, Resolves or Refs,
    then #n) has a comment newer than the work start. The work start is the
    earlier of the pull request creation time and its first commit time.
  It prints each comment: where, author, time and the first 140 characters.
  It also prints the SHA-256 digest of that exact comment snapshot.
  Read the comments. Then run again with --ack <n>:<digest> to merge that pull
  request anyway. The ack is valid for that snapshot only. The snapshot just
  before the merge must match the first snapshot of the run, also when it is
  empty. A new, edited or deleted comment changes the digest and stops the
  merge. When GitHub cannot be read, the check is a stop, never "no comments".

Rules:
  - Needs Write access (WRITE, MAINTAIN or ADMIN) on the repository.
  - Never start a second run while one is active. By default the script refuses
    to start when another run holds the lock. With --wait it waits instead.
    The lock is a DIRECTORY (see MERGE_QUEUE_LOCK) with a file "pid" inside.
  - If someone pushes to a pull request while the script waits, the script stops.
    Review the new commit, then run it again.

Options:
  --dry-run   Print state, mergeStateStatus, head and the comment check result of
              each pull request. Changes nothing.
  --ack <pr>:<digest>
              Accept the comment snapshot with that SHA-256 digest for that
              pull request only. Can be repeated. Use it after you read the
              comments that --check-only printed with that digest. An ack
              without a digest is bad input and skips nothing.
  --check-only
              Run only the comment check for each pull request, in any state.
              It prints the snapshot digest of each pull request.
              Changes nothing and needs no lock or Write access.
              Exit 0: all clean, or each ack matches its snapshot.
              Exit 1: comments found, or an ack digest does not match.
              Exit 2: GitHub could not be read.
  --wait      When another run holds the lock, print one line and wait (check
              every 20 seconds) until the lock is gone or stale, then take it.
  --wait-timeout <seconds>
              Longest wait for --wait (default: 3600). On timeout the script
              exits with code 1 and merges nothing.
  -h, --help  Show this text.

Environment variables:
  REPO              Repository (default: zsenarchitect/archi-magic).
  MIN_CHECKS        Minimum number of checks that must exist and pass (default: 3).
  MERGE_QUEUE_LOCK  Lock folder (default: under TMPDIR or /tmp).
  MERGE_QUEUE_POLL  Seconds between lock checks with --wait (default: 20).

Exit codes: 0 done, 1 stopped at a problem, 2 not allowed or bad input.
EOF
}

set -u

REPO=${REPO:-zsenarchitect/archi-magic}
MIN_CHECKS=${MIN_CHECKS:-3}
LOCK=${MERGE_QUEUE_LOCK:-${TMPDIR:-/tmp}/merge-queue-$(printf '%s' "$REPO" | tr -c 'A-Za-z0-9._-' '-').lock}

dry=0
check_only=0
ack_prs=()
ack_digests=()
want_ack=0
wait_lock=0
wait_timeout=3600
want_timeout=0
prs=()
pins=()
for arg in "$@"; do
  if [ "$want_timeout" -eq 1 ]; then
    case "$arg" in ''|*[!0-9]*) echo "--wait-timeout needs a number of seconds: $arg"; exit 2 ;; esac
    wait_timeout=$arg; want_timeout=0; continue
  fi
  if [ "$want_ack" -eq 1 ]; then
    case "$arg" in
      *:*)
        num=${arg%%:*}; digest=${arg#*:}
        case "$num" in ''|*[!0-9]*) echo "--ack needs a pull request number: $arg"; exit 2 ;; esac
        case "$digest" in ''|*[!0-9a-fA-F]*) echo "--ack needs a SHA-256 digest: $arg"; exit 2 ;; esac
        if [ "${#digest}" -ne 64 ]; then echo "--ack digest must have 64 hex characters: $arg"; exit 2; fi
        digest=$(printf '%s' "$digest" | tr 'A-F' 'a-f')
        if [ "${#ack_prs[@]}" -gt 0 ]; then
          for j in "${!ack_prs[@]}"; do
            if [ "${ack_prs[$j]}" = "$num" ] && [ "${ack_digests[$j]}" != "$digest" ]; then
              echo "--ack given twice for #$num with two digests"; exit 2
            fi
          done
        fi
        ack_prs+=("$num"); ack_digests+=("$digest") ;;
      *)
        echo "--ack needs <pr>:<digest>, not a number alone: $arg"
        echo "Run --check-only first. Read the comments. Then ack the digest it prints."
        exit 2 ;;
    esac
    want_ack=0; continue
  fi
  case "$arg" in
    -h|--help) usage; exit 0 ;;
    --dry-run) dry=1 ;;
    --wait) wait_lock=1 ;;
    --wait-timeout) want_timeout=1 ;;
    --ack) want_ack=1 ;;
    --check-only) check_only=1 ;;
    -*) echo "unknown option: $arg"; usage; exit 2 ;;
    *:*)
      num=${arg%%:*}; pin=${arg#*:}
      case "$num" in ''|*[!0-9]*) echo "not a pull request number: $arg"; exit 2 ;; esac
      case "$pin" in
        *[!0-9a-fA-F]*|'') echo "not a commit SHA in: $arg"; exit 2 ;;
      esac
      if [ "${#pin}" -lt 7 ] || [ "${#pin}" -gt 40 ]; then echo "SHA must have 7 to 40 characters: $arg"; exit 2; fi
      prs+=("$num"); pins+=("$(printf '%s' "$pin" | tr 'A-F' 'a-f')") ;;
    ''|*[!0-9]*) echo "not a pull request number: $arg"; exit 2 ;;
    *) prs+=("$arg"); pins+=("") ;;
  esac
done
if [ "$want_timeout" -eq 1 ]; then echo "--wait-timeout needs a number of seconds"; exit 2; fi
if [ "$want_ack" -eq 1 ]; then echo "--ack needs <pr>:<digest>"; exit 2; fi
if [ "${#prs[@]}" -eq 0 ]; then usage; exit 2; fi
case "$MIN_CHECKS" in ''|*[!0-9]*) echo "MIN_CHECKS must be a number"; exit 2 ;; esac

command -v gh >/dev/null 2>&1 || { echo "STOP: gh is not installed"; exit 2; }

# Run a command and print its output without CR. Return 1 when the command fails,
# so that a failed GitHub read is never taken for "no output".
ghr() {
  local out
  out=$("$@") || return 1
  printf '%s' "$out" | tr -d '\r'
}

# Print the numbers of the issues that a pull request body names with Closes, Fixes,
# Resolves or Refs (any form, any case, optional colon), one line, sorted. Reads stdin.
linked_issues() {
  grep -oiE '(^|[^[:alnum:]_])(close[sd]?|fix(e[sd])?|resolve[sd]?|refs?)[: ]+#[0-9]+' \
    | grep -oE '[0-9]+$' | sort -un | tr '\n' ' ' | sed 's/ $//'
}

# Print the SHA-256 of stdin as lower-case hex. Return 1 when no hash tool works,
# so that a snapshot without a digest is a stop, never a pass.
sha256_stdin() {
  local out
  if command -v sha256sum >/dev/null 2>&1; then
    out=$(sha256sum) || return 1
  elif command -v shasum >/dev/null 2>&1; then
    out=$(shasum -a 256) || return 1
  elif command -v openssl >/dev/null 2>&1; then
    out=$(openssl dgst -sha256) || return 1
    printf '%s' "${out##* }"
    return 0
  else
    return 1
  fi
  printf '%s' "${out%% *}"
}

# The ack digest for pull request $1, or nothing when no ack was given for it.
ack_digest_for() {
  local j
  if [ "${#ack_prs[@]}" -gt 0 ]; then
    for j in "${!ack_prs[@]}"; do
      if [ "${ack_prs[$j]}" = "$1" ]; then printf '%s' "${ack_digests[$j]}"; return 0; fi
    done
  fi
}

# First snapshot digest of this run, per pull request. The final snapshot before
# the merge must match it, also when the snapshot is empty and no ack was given.
snap_prs=()
snap_digests=()
store_snapshot() {
  local j
  if [ "${#snap_prs[@]}" -gt 0 ]; then
    for j in "${!snap_prs[@]}"; do
      if [ "${snap_prs[$j]}" = "$1" ]; then snap_digests[$j]=$2; return 0; fi
    done
  fi
  snap_prs+=("$1"); snap_digests+=("$2")
}
snapshot_digest_for() {
  local j
  if [ "${#snap_prs[@]}" -gt 0 ]; then
    for j in "${!snap_prs[@]}"; do
      if [ "${snap_prs[$j]}" = "$1" ]; then printf '%s' "${snap_digests[$j]}"; return 0; fi
    done
  fi
}

# Add one paginated read to the snapshot that snapshot_comments is building.
# $1 = canonical line prefix, $2 = the raw lines, $3 = "linked" when each line
# starts with "<created_at><tab>" (only a linked-issue comment after the work
# start counts as found, but every linked comment enters the digest, so an edit
# or a deletion of an old one also changes the digest).
# Each raw line is "<canonical JSON><tab><display line>". The canonical JSON has
# no literal tab, so the first tab splits it from the display line. One read
# gives both, so the digest always covers the comments that were printed.
# Updates canon, display and SNAP_FOUND of the caller (bash dynamic scope).
# Return 1 on a line that does not have this shape: a bad or incomplete read is
# unverifiable, never "no comments".
collect_part() {
  local prefix=$1 part=$2 mode=${3:-} line rest created
  [ -z "$part" ] && return 0
  while IFS= read -r line; do
    [ -z "$line" ] && return 1
    created=""
    rest=$line
    if [ "$mode" = "linked" ]; then
      case "$line" in *$'\t'*) ;; *) return 1 ;; esac
      created=${line%%$'\t'*}
      rest=${line#*$'\t'}
      case "$created" in ????-??-??T*) ;; *) return 1 ;; esac
    fi
    case "$rest" in "$prefix"*$'\t'*) ;; *) return 1 ;; esac
    canon="$canon${rest%%$'\t'*}"$'\n'
    if [ "$mode" != "linked" ] || awk -v a="$created" -v b="$since" 'BEGIN { exit !(a > b) }'; then
      display="$display${rest#*$'\t'}"$'\n'
      SNAP_FOUND=1
    fi
  done <<< "$part"
}

# Read the full comment snapshot of pull request $1 and print it with its digest.
# All three pull request sources come from paginated REST, never from gh pr view,
# whose nested comment and review results are capped. Canonical digest fields:
# issue and line comments use id, author, created_at, updated_at and body, plus
# path and commit_id for a line comment; a review uses id, author, submitted_at,
# state, body and commit_id. The canonical lines are sorted before the hash, so
# the digest does not depend on API page order. A new, edited or deleted comment
# changes the digest.
# Sets SNAP_DIGEST and SNAP_FOUND (1 when a comment counts as unread).
# Return 0 when the snapshot was read, 2 when a GitHub call failed or its answer
# was bad (a failed read is never "no comments", and no digest is printed then).
# Work start = the earlier of the pull request creation time and its earliest commit time.
SHORT='(.body // "" | gsub("[\t\r\n]+"; " ") | .[0:140])'
SNAP_DIGEST=""
SNAP_FOUND=0
snapshot_comments() {
  local n=$1 since body issues i part canon="" display=""
  SNAP_DIGEST=""
  SNAP_FOUND=0
  since=$(ghr gh pr view "$n" --repo "$REPO" --json createdAt,commits \
    --jq '.createdAt, (.commits[]? | .committedDate)') || { echo "comment check: cannot read #$n"; return 2; }
  since=$(printf '%s\n' "$since" | LC_ALL=C sort | grep -m1 .)
  if [ -z "$since" ]; then echo "comment check: no creation time for #$n"; return 2; fi
  body=$(ghr gh pr view "$n" --repo "$REPO" --json body --jq .body) \
    || { echo "comment check: cannot read the body of #$n"; return 2; }
  issues=$(printf '%s\n' "$body" | linked_issues)
  part=$(ghr gh api "repos/$REPO/issues/$n/comments" --paginate --jq \
    'if type != "array" then error("not an array") else .[] | ((["issue-comment", .id, (.user.login // ""), .created_at, .updated_at, .body] | @json) + "\t  PR #'"$n"' comment by \(.user.login // "unknown") at \(.created_at): \('"$SHORT"')") end') \
    || { echo "comment check: cannot read comments of #$n"; return 2; }
  collect_part '["issue-comment",' "$part" \
    || { echo "comment check: cannot read comments of #$n (bad response)"; return 2; }
  part=$(ghr gh api "repos/$REPO/pulls/$n/reviews" --paginate --jq \
    'if type != "array" then error("not an array") else .[] | ((["review", .id, (.user.login // ""), .submitted_at, .state, .body, .commit_id] | @json) + "\t  PR #'"$n"' review \(.state) by \(.user.login // "unknown") at \(.submitted_at): \('"$SHORT"')") end') \
    || { echo "comment check: cannot read reviews of #$n"; return 2; }
  collect_part '["review",' "$part" \
    || { echo "comment check: cannot read reviews of #$n (bad response)"; return 2; }
  part=$(ghr gh api "repos/$REPO/pulls/$n/comments" --paginate --jq \
    'if type != "array" then error("not an array") else .[] | ((["line-comment", .id, (.user.login // ""), .created_at, .updated_at, .body, .path, .commit_id] | @json) + "\t  PR #'"$n"' line comment by \(.user.login // "unknown") at \(.created_at) on \(.path): \('"$SHORT"')") end') \
    || { echo "comment check: cannot read line comments of #$n"; return 2; }
  collect_part '["line-comment",' "$part" \
    || { echo "comment check: cannot read line comments of #$n (bad response)"; return 2; }
  for i in $issues; do
    part=$(ghr gh api "repos/$REPO/issues/$i/comments" --paginate --jq \
      'if type != "array" then error("not an array") else .[] | ("\(.created_at)\t" + (["linked-issue-comment", '"$i"', .id, (.user.login // ""), .created_at, .updated_at, .body] | @json) + "\t  issue #'"$i"' comment by \(.user.login // "unknown") at \(.created_at): \('"$SHORT"')") end') \
      || { echo "comment check: cannot read issue #$i (linked from #$n)"; return 2; }
    collect_part '["linked-issue-comment",' "$part" linked \
      || { echo "comment check: cannot read issue #$i (linked from #$n, bad response)"; return 2; }
  done
  SNAP_DIGEST=$( { printf 'merge-queue-comment-snapshot-v1\nrepo %s\npr %s\nsince %s\nlinked %s\n' \
      "$REPO" "$n" "$since" "${issues:-none}"; printf '%s' "$canon" | LC_ALL=C sort; } | sha256_stdin ) \
    || { echo "comment check: cannot hash the snapshot of #$n"; return 2; }
  case "$SNAP_DIGEST" in ''|*[!0-9a-f]*) echo "comment check: cannot hash the snapshot of #$n"; return 2 ;; esac
  if [ "${#SNAP_DIGEST}" -ne 64 ]; then echo "comment check: cannot hash the snapshot of #$n"; return 2; fi
  if [ "$SNAP_FOUND" -eq 1 ]; then
    echo "comment check on #$n (work started $since; linked issues: ${issues:-none}) found:"
    printf '%s' "$display"
  else
    echo "comment check on #$n: no PR comments or reviews, no new comments on linked issues (${issues:-none}) since $since"
  fi
  echo "comment snapshot digest for #$n: $SNAP_DIGEST"
  return 0
}

# Comment check for --check-only and --dry-run. Return 0 when the snapshot is
# clean or the ack digest matches it, 1 when comments count as unread or the ack
# digest does not match, 2 when GitHub could not be read.
check_comments() {
  local n=$1 ackd
  snapshot_comments "$n" || return 2
  ackd=$(ack_digest_for "$n")
  if [ -n "$ackd" ]; then
    if [ "$ackd" = "$SNAP_DIGEST" ]; then
      echo "comment check: --ack digest matches the snapshot of #$n"
      return 0
    fi
    echo "comment check: --ack digest for #$n does not match this snapshot"
    echo "comment check: acked digest: $ackd"
    echo "comment check: current digest: $SNAP_DIGEST"
    return 1
  fi
  if [ "$SNAP_FOUND" -eq 1 ]; then return 1; fi
  return 0
}

# Stop the run on the comment check of pull request $1. $2 is "preflight" (before
# the run changes the pull request; stores the first snapshot digest) or "final"
# (just before gh pr merge; the snapshot must still match the first one, also
# when it is empty and no ack was given).
stop_on_comments() {
  local n=$1 phase=$2 ackd first
  if ! snapshot_comments "$n"; then
    echo "STOP: the comment check could not read GitHub for #$n. Nothing changed on it."
    exit 1
  fi
  if [ "$phase" = "final" ]; then
    first=$(snapshot_digest_for "$n")
    if [ -z "$first" ]; then
      echo "STOP: no first comment snapshot for #$n in this run. Nothing merged on it."
      exit 1
    fi
    if [ "$SNAP_DIGEST" != "$first" ]; then
      echo "STOP: the comments of #$n changed after the first check of this run."
      echo "STOP: first snapshot digest: $first"
      echo "STOP: final snapshot digest: $SNAP_DIGEST"
      echo "STOP: read the comments above. Then run again with --ack $n:$SNAP_DIGEST to merge #$n anyway."
      exit 1
    fi
    echo "comment check: final snapshot of #$n matches the first snapshot"
    return 0
  fi
  store_snapshot "$n" "$SNAP_DIGEST"
  ackd=$(ack_digest_for "$n")
  if [ -n "$ackd" ]; then
    if [ "$ackd" = "$SNAP_DIGEST" ]; then
      echo "comment check: --ack digest matches the snapshot of #$n"
      return 0
    fi
    echo "STOP: the --ack digest for #$n does not match the current snapshot."
    echo "STOP: acked digest: $ackd"
    echo "STOP: current digest: $SNAP_DIGEST"
    echo "STOP: read the comments above. Then run again with --ack $n:$SNAP_DIGEST to merge #$n anyway."
    exit 1
  fi
  if [ "$SNAP_FOUND" -eq 1 ]; then
    echo "STOP: read the comments above. Then run again with --ack $n:$SNAP_DIGEST to merge #$n anyway."
    exit 1
  fi
  return 0
}

if [ "$check_only" -eq 1 ]; then
  worst=0
  for n in "${prs[@]}"; do
    rc=0
    check_comments "$n" || rc=$?
    if [ "$rc" -gt "$worst" ]; then worst=$rc; fi
  done
  exit "$worst"
fi

perm=$(gh repo view "$REPO" --json viewerPermission --jq .viewerPermission | tr -d '\r')
case "$perm" in
  WRITE|MAINTAIN|ADMIN) ;;
  *)
    if [ "$dry" -eq 1 ]; then
      echo "note: permission is $perm; a real run would stop here"
    else
      echo "STOP: permission is $perm, not WRITE. Nothing merged."; exit 2
    fi ;;
esac

field() { gh pr view "$1" --repo "$REPO" --json "$2" --jq ".$2" | tr -d '\r'; }

if [ "$dry" -eq 1 ]; then
  echo "dry run: repo=$REPO min_checks=$MIN_CHECKS order=${prs[*]}"
  for i in "${!prs[@]}"; do
    n=${prs[$i]}
    [ -n "${pins[$i]}" ] && echo "#$n pinned=${pins[$i]}"
    echo "#$n state=$(field "$n" state) mergeStateStatus=$(field "$n" mergeStateStatus) head=$(field "$n" headRefOid)"
    check_comments "$n" || true
  done
  echo "dry run: nothing changed"
  exit 0
fi

# Single-run lock. Several runs at the same time make each other BEHIND again.
have_lock=0
release_lock() { if [ "$have_lock" -eq 1 ]; then rm -rf "$LOCK"; have_lock=0; fi; }
acquire_lock() {
  local try pid waited=0 told=0
  while :; do
    for try in 1 2; do
      if mkdir "$LOCK" 2>/dev/null; then
        echo "$$" > "$LOCK/pid"; have_lock=1; return 0
      fi
      pid=$(cat "$LOCK/pid" 2>/dev/null || true)
      if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then break; fi
      echo "removing stale lock $LOCK (pid ${pid:-unknown} is gone)"
      rm -rf "$LOCK"
      pid=""
    done
    if [ -z "$pid" ]; then
      echo "STOP: cannot take the lock $LOCK"; return 1
    fi
    if [ "$wait_lock" -ne 1 ]; then
      echo "STOP: another merge-queue run is active (pid $pid, lock $LOCK). Wait for it, or use --wait."
      return 1
    fi
    if [ "$told" -eq 0 ]; then
      echo "waiting: another merge-queue run is active (pid $pid, lock $LOCK); checking every 20 s, timeout ${wait_timeout} s"
      told=1
    fi
    if [ "$waited" -ge "$wait_timeout" ]; then
      echo "STOP: timeout after ${waited} s; the lock $LOCK is still held by pid $pid. Nothing merged."
      return 1
    fi
    sleep "${MERGE_QUEUE_POLL:-20}"; waited=$((waited + ${MERGE_QUEUE_POLL:-20}))
  done
}
acquire_lock || exit 1
trap release_lock EXIT
trap 'echo "interrupted"; exit 1' INT TERM

# Wait until the PR head is $2 and every check on it passed (SUCCESS, SKIPPED or NEUTRAL).
# Return 1 on a failed check, 2 on timeout (60 min), 3 when the head changed.
wait_checks() {
  local n=$1 sha=$2 i out head states total ok
  for i in $(seq 1 120); do
    out=$(gh pr view "$n" --repo "$REPO" --json headRefOid,statusCheckRollup \
      --jq '.headRefOid + " " + ([.statusCheckRollup[]? | (if (.conclusion // "") == "" then (.status // "PENDING") else .conclusion end)] | join(","))' | tr -d '\r')
    head=${out%% *}; states=${out#* }
    if [ -n "$head" ] && [ "$head" != "$sha" ]; then
      echo "head of #$n changed from $sha to $head"; return 3
    fi
    if [ "$head" = "$sha" ]; then
      case ",$states," in
        *,FAILURE,*|*,CANCELLED,*|*,TIMED_OUT,*|*,ACTION_REQUIRED,*|*,STARTUP_FAILURE,*|*,ERROR,*)
          echo "checks failed on #$n: $states"; return 1 ;;
      esac
      total=$(echo "$states" | tr ',' '\n' | grep -c .)
      ok=$(echo "$states" | tr ',' '\n' | grep -c -E '^(SUCCESS|SKIPPED|NEUTRAL)$')
      if [ "$total" -ge "$MIN_CHECKS" ] && [ "$ok" -eq "$total" ]; then return 0; fi
    fi
    sleep 30
  done
  echo "timeout waiting for checks on #$n"; return 2
}

wait_known() {
  local ms
  ms=$(field "$1" mergeStateStatus)
  while [ "$ms" = "UNKNOWN" ]; do sleep 10; ms=$(field "$1" mergeStateStatus); done
  echo "$ms"
}

head_changed_stop() {
  echo "STOP: head of #$1 changed; review the new commit, then run again."
  exit 1
}

for i in "${!prs[@]}"; do
  n=${prs[$i]}; pin=${pins[$i]}
  echo "=== #$n $(date +%H:%M:%S)"
  if [ "$(field "$n" state)" != "OPEN" ]; then echo "skip: #$n is not open"; continue; fi
  reviewed=$(field "$n" headRefOid)   # the head that was open when this run reached the PR
  if [ -n "$pin" ]; then
    case "$reviewed" in
      "$pin"*) reviewed=$reviewed ;;
      *) echo "STOP: head of #$n is $reviewed, not the reviewed $pin; review again."; exit 1 ;;
    esac
  fi
  stop_on_comments "$n" preflight
  merged=0
  for attempt in 1 2 3 4; do
    ms=$(wait_known "$n")
    case "$ms" in
      DIRTY) echo "STOP: #$n has conflicts with main"; exit 1 ;;
      BEHIND)
        echo "update-branch #$n"
        gh pr update-branch "$n" --repo "$REPO" >/dev/null || { echo "STOP: update-branch failed on #$n"; exit 1; }
        # Wait for the new head. It must be the merge commit of our own update:
        # one parent is the head we had before.
        newhead=$reviewed
        for i in $(seq 1 12); do
          sleep 10
          newhead=$(field "$n" headRefOid)
          [ "$newhead" != "$reviewed" ] && break
        done
        if [ "$newhead" = "$reviewed" ]; then echo "STOP: #$n head did not change after update-branch"; exit 1; fi
        if ! gh api "repos/$REPO/commits/$newhead" --jq '.parents[].sha' | tr -d '\r' | grep -q "^$reviewed$"; then
          head_changed_stop "$n"
        fi
        reviewed=$newhead ;;
    esac
    sha=$(field "$n" headRefOid)
    [ "$sha" = "$reviewed" ] || head_changed_stop "$n"
    wait_checks "$n" "$sha"; rc=$?
    if [ "$rc" -eq 3 ]; then head_changed_stop "$n"; fi
    if [ "$rc" -ne 0 ]; then echo "STOP at #$n"; gh pr checks "$n" --repo "$REPO"; exit 1; fi
    ms=$(wait_known "$n")
    if [ "$ms" = "CLEAN" ] || [ "$ms" = "HAS_HOOKS" ]; then
      stop_on_comments "$n" final
      if gh pr merge "$n" --repo "$REPO" --merge --match-head-commit "$sha"; then
        echo "merged #$n at $sha"; merged=1; sleep 10; break
      fi
      echo "merge refused on #$n; try again"
    elif [ "$ms" = "BEHIND" ]; then
      echo "main moved while #$n waited; try again"
    else
      echo "STOP: #$n is $ms after green checks"; exit 1
    fi
  done
  [ "$merged" -eq 1 ] || { echo "STOP: #$n not merged after 4 tries"; exit 1; }
done
echo "DONE $(date +%H:%M:%S)"
