FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY package.json ./
COPY server.js ./
COPY data ./data
COPY public ./public
EXPOSE 3000
CMD ["node", "server.js"]
