# Padkos for Fly.io (fly.toml). Nothing to install: the game has no dependencies.
FROM node:24-slim
WORKDIR /game
ENV NODE_ENV=production
COPY package.json ./
COPY server/ server/
COPY content/pairs.json content/route.json content/
COPY public/ public/
# The disk belongs to root when it is new. Give it to the user "node" and run the game as that user.
CMD ["sh", "-c", "chown -R node:node /data && exec setpriv --reuid=node --regid=node --init-groups node server/index.mjs"]
