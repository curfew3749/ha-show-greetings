FROM python:3.12-alpine

RUN apk add --no-cache tzdata \
 && (apk add --no-cache fontconfig ttf-freefont font-urw-base35 || true)

COPY app /app
WORKDIR /app
CMD ["python3", "-u", "/app/start.py"]
