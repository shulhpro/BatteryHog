#!/usr/bin/env bash
set -euo pipefail

[[ "$BRANCH" =~ ^task/[a-z0-9][a-z0-9._/-]*$ && "$HEAD_SHA" =~ ^[0-9a-f]{40}$ &&
   "$MERGE_SHA" =~ ^[0-9a-f]{40}$ && "$PR" =~ ^[0-9]+$ ]]
ref="refs/heads/$BRANCH"
git check-ref-format "$ref"

current=$(git ls-remote origin "$ref" | cut -f1)
if [[ "$current" != "$HEAD_SHA" ]]; then
  echo 'Ветка уже удалена или продвинулась после слияния.'
  exit 0
fi
git fetch --no-tags origin "$ref"
git merge-base --is-ancestor "$MERGE_SHA" HEAD
read -r commit parent additional_parents <<< "$(git rev-list --parents -n 1 "$MERGE_SHA")"
if [[ -z "$parent" || -n "$additional_parents" || "$commit" == "$HEAD_SHA" ]]; then
  echo 'Ветка сохранена: структура коммита не соответствует squash.'
  exit 0
fi
if ! tree=$(git merge-tree --write-tree "$parent" "$HEAD_SHA") ||
   [[ "$tree" != "$(git rev-parse "$MERGE_SHA^{tree}")" ]]; then
  echo 'Ветка сохранена: дерево результата squash не подтверждено.'
  exit 0
fi
for field in head base; do
  query="$BRANCH"
  if [[ "$field" == head ]]; then
    query="${GITHUB_REPOSITORY%%/*}:$BRANCH"
  fi
  other=$(gh api --method GET --paginate "repos/$GITHUB_REPOSITORY/pulls" \
    -f state=open -f "$field=$query" --jq '.[].number')
  if [[ -n "$other" ]]; then
    echo 'Ветка сохранена: используется в открытом PR.'
    exit 0
  fi
done
git push --force-with-lease="$ref:$HEAD_SHA" origin ":$ref"
