# Étape 1 : Compilation Angular (Node 22 jetable)
FROM node:22-alpine AS frontend-builder
WORKDIR /build
COPY webapp/frontend/package*.json ./
RUN npm ci
COPY webapp/frontend/ ./
RUN npm run build -- --configuration production

# Étape 2 : Image Nginx minimale
FROM nginx:alpine
RUN rm -rf /usr/share/nginx/html/*
COPY --from=frontend-builder /build/dist/frontend/browser /usr/share/nginx/html