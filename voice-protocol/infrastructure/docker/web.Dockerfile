# syntax=docker/dockerfile:1.7
#
# Next.js frontend. Uses the standalone output so the runtime image carries only
# the traced subset of node_modules rather than the whole workspace tree.
#
# Build context is the repository root:
#   docker build -f infrastructure/docker/web.Dockerfile -t voice-protocol/web .

ARG NODE_VERSION=20

# --- build -----------------------------------------------------------------
FROM node:${NODE_VERSION}-alpine AS builder

WORKDIR /repo
ENV NEXT_TELEMETRY_DISABLED=1

# Manifests only: `npm ci` stays cached until a dependency actually changes.
# NODE_ENV is left unset here so devDependencies (typescript, tailwind) install.
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/
COPY packages/shared-types/package.json packages/shared-types/
COPY packages/api-client/package.json packages/api-client/
RUN npm ci

COPY tsconfig.base.json ./
COPY packages/ ./packages/
COPY apps/web/ ./apps/web/

# Auth.js refuses to initialise without a secret even at build time, when no
# request is ever handled. The real value is injected at runtime.
ENV AUTH_SECRET=build-time-placeholder-not-used-at-runtime

RUN npm run build --workspace @voice-protocol/shared-types \
    && npm run build --workspace @voice-protocol/api-client \
    && NODE_ENV=production npm run build --workspace @voice-protocol/web

# --- runtime ---------------------------------------------------------------
FROM node:${NODE_VERSION}-alpine AS runtime

WORKDIR /repo

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

RUN apk add --no-cache curl tini \
    && addgroup -g 10001 -S nodejs \
    && adduser -u 10001 -S nextjs -G nodejs

# The standalone bundle is rooted at the monorepo root, so server.js keeps its
# apps/web/ prefix and the traced packages/ tree resolves unchanged.
COPY --from=builder --chown=nextjs:nodejs /repo/apps/web/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /repo/apps/web/.next/static ./apps/web/.next/static
COPY --from=builder --chown=nextjs:nodejs /repo/apps/web/public ./apps/web/public

USER nextjs
EXPOSE 3000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -fsS http://127.0.0.1:3000/api/health || exit 1

ENTRYPOINT ["/sbin/tini", "--"]
CMD ["node", "apps/web/server.js"]
