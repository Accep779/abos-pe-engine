FROM node:20-alpine

WORKDIR /app

# Ensure we have the shared skills mapped or copied.
# For Docker build context from root, we will copy package.json first.
COPY services/callum-voice/voltagent-service/package.json ./services/callum-voice/voltagent-service/
COPY packages /packages

WORKDIR /app/services/callum-voice/voltagent-service
RUN npm install

# Copy source
WORKDIR /app
COPY . .

WORKDIR /app/services/callum-voice/voltagent-service
RUN npm run build

EXPOSE 3001

CMD ["npm", "start"]
