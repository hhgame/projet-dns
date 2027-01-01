FROM node:24-alpine AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build
RUN node scripts/write-nginx-csp.mjs

FROM nginx:stable-alpine AS runtime

COPY --from=build /app/dist/frontend/browser/ /usr/share/nginx/html/
COPY --from=build /tmp/nginx-csp.conf /etc/nginx/nginx-csp.conf
EXPOSE 80 443
