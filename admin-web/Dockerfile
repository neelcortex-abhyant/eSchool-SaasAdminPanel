# School ERP frontend (Next.js). One image serves QA and production: the browser uses relative
# addresses and the server reads BACKEND_URL when it starts.
# Build from the repository root:
#   docker build --build-arg RELEASE_GIT_SHA=<full sha> admin-web
FROM node:22-bookworm-slim AS build
WORKDIR /src
ENV NEXT_TELEMETRY_DISABLED=1

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .

# Same feature modes as netlify.toml, with same-origin addresses.
ENV BUILD_STANDALONE=1 \
    NEXT_PUBLIC_ADMIN_API_URL=/api/v1 \
    NEXT_PUBLIC_PORTAL_API_URL=/api \
    NEXT_PUBLIC_DIRECT_API_FALLBACK=off \
    NEXT_PUBLIC_ACADEMICS_API_MODE=live \
    NEXT_PUBLIC_PEOPLE_API_MODE=students:live,parents:live,teachers:live,staff:live \
    NEXT_PUBLIC_TEACHING_API_MODE=live \
    NEXT_PUBLIC_OPS_API_MODE=live
RUN npm run build

FROM node:22-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000

# Only node runs here. npm brings its own packages, whose security findings would block a release.
RUN rm -rf /usr/local/lib/node_modules/npm /usr/local/bin/npm /usr/local/bin/npx

RUN useradd --create-home --uid 10001 appuser

COPY --from=build --chown=appuser:appuser /src/.next/standalone ./
COPY --from=build --chown=appuser:appuser /src/.next/static ./.next/static
# Uploaded school logos are written here; mount a volume over it.
RUN mkdir -p data/school-logos .next/cache && chown -R appuser:appuser data .next

ARG RELEASE_GIT_SHA
RUN echo "$RELEASE_GIT_SHA" | grep -Eq '^[0-9a-f]{40}$' \
      || { echo "RELEASE_GIT_SHA must be a full commit SHA" >&2; exit 1; }
ENV RELEASE_GIT_SHA=$RELEASE_GIT_SHA
LABEL org.opencontainers.image.revision=$RELEASE_GIT_SHA \
      org.opencontainers.image.title="school-erp-frontend"

USER appuser
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/api/frontend-version').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"

# Without BACKEND_URL the server code would fall back to the public API address, so refuse to start.
CMD ["sh", "-c", "[ -n \"$BACKEND_URL\" ] || { echo 'BACKEND_URL is required' >&2; exit 1; }; exec node server.js"]
