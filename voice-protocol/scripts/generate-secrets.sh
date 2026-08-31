#!/usr/bin/env bash
# Print fresh values for the three secrets that must never keep their defaults.
#
#   ./scripts/generate-secrets.sh          # print them
#   ./scripts/generate-secrets.sh --write  # rewrite them in ./.env
set -euo pipefail

SECRET_KEY="$(openssl rand -hex 32)"
INTERNAL_AUTH_SECRET="$(openssl rand -hex 32)"
AUTH_SECRET="$(openssl rand -hex 32)"

if [[ "${1:-}" != "--write" ]]; then
  cat <<EOF
SECRET_KEY=${SECRET_KEY}
INTERNAL_AUTH_SECRET=${INTERNAL_AUTH_SECRET}
AUTH_SECRET=${AUTH_SECRET}
EOF
  exit 0
fi

ENV_FILE="${ENV_FILE:-.env}"
if [[ ! -f "${ENV_FILE}" ]]; then
  echo "No ${ENV_FILE}; copy .env.example first." >&2
  exit 1
fi

# INTERNAL_AUTH_SECRET must stay identical on both sides of the API/web split,
# so all three are rewritten in the single shared file.
for pair in "SECRET_KEY=${SECRET_KEY}" \
            "INTERNAL_AUTH_SECRET=${INTERNAL_AUTH_SECRET}" \
            "AUTH_SECRET=${AUTH_SECRET}"; do
  key="${pair%%=*}"
  if grep -qE "^${key}=" "${ENV_FILE}"; then
    tmp="$(mktemp)"
    awk -v key="${key}" -v line="${pair}" \
      '$0 ~ "^" key "=" { print line; next } { print }' "${ENV_FILE}" >"${tmp}"
    mv "${tmp}" "${ENV_FILE}"
  else
    printf '%s\n' "${pair}" >>"${ENV_FILE}"
  fi
done

echo "Rotated SECRET_KEY, INTERNAL_AUTH_SECRET and AUTH_SECRET in ${ENV_FILE}."
echo "Existing sessions and magic links are now invalid."
