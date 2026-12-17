# ---- Stage 1: build (has TypeScript and the dev tools) ----
    FROM node:26-slim AS build
    WORKDIR /app
    
    COPY package.json package-lock.json ./
    RUN npm ci
    
    COPY tsconfig.json ./
    COPY src ./src
    RUN npm run build
    
    # ---- Stage 2: run (only what production needs) ----
    FROM node:26-slim
    ENV NODE_ENV=production
    WORKDIR /app
    
    COPY package.json package-lock.json ./
    RUN npm ci --omit=dev
    
    COPY --from=build /app/dist ./dist
    
    ENV APP_VERSION=dev
    
    USER node
    
    EXPOSE 8000
    CMD ["node", "--import", "@opentelemetry/auto-instrumentations-node/register", "dist/server.js"]
