# Email microservice (Node.js + Mailjet). Build context: apps/email-service
#   docker build -t cnc-email-service apps/email-service
FROM node:20-alpine

ENV NODE_ENV=production \
    PORT=3001
WORKDIR /app

# Install only production dependencies, exactly as pinned in package-lock.json
COPY package.json package-lock.json ./
RUN npm ci --omit=dev

COPY src/ ./src/

# Run as the unprivileged "node" user that ships with the image
USER node
EXPOSE 3001

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -q -O /dev/null "http://127.0.0.1:${PORT}/health" || exit 1

CMD ["node", "src/index.js"]
