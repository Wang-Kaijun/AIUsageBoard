#!/usr/bin/env bash
set -euo pipefail
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
mkdir -p "$root/scripts" "$root/bin"
cp "$(dirname "$0")"/../../scripts/{_package_common,publish}.sh "$root/scripts/"
cd "$root"
export PATH="$root/bin:$PATH"
cat > bin/git <<'STUB'
#!/bin/bash
if [ "$1" = rev-parse ]; then echo example; fi
STUB
cat > bin/gh <<'STUB'
#!/bin/bash
case "$1 $2" in
    api*main) echo example ;;
    api*latest) echo v2.0.7 ;;
    'release create') echo "$*" > args ;;
    *) exit 1 ;;
esac
STUB
chmod +x bin/*
cat > scripts/release.sh <<'STUB'
test "$UB_UNIVERSAL" = 1 && echo "$RELEASE_CHANNEL" > channel
STUB
bash scripts/publish.sh 2.0.8 fix
test "$(cat channel)" = beta
grep -Eq 'release create v2.0.8-beta\.[0-9]+ .*--prerelease --latest=false' args
bash scripts/publish.sh 2.0.8 fix stable
test "$(cat channel)" = stable
grep -q 'release create v2.0.8 .*--latest ' args
! grep -q -- '--prerelease' args
for invalid in '2.0.7 fix' '2.0.8 fix typo'; do
    if bash scripts/publish.sh $invalid 2>/dev/null; then exit 1; fi
done
echo "publish channel checks passed"
