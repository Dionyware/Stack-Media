# media-trailers : résolveur de bandes-annonces (14/12/2026). Image locale, base et version yt-dlp ÉPINGLÉES (argument YTDLP_VERSION).
# Reconstruction hebdomadaire : scripts/trailers-maj.sh (change YTDLP_VERSION si une version plus récente existe).
# audits-20261227 : base épinglée aussi par empreinte (la même que media-demandes / media-stream / media-porte dans compose.yaml),
# relevée par « docker image inspect python:3.13.11-alpine3.23 » le 27/12/2026. Effet à la prochaine reconstruction (trailers-maj.sh).
FROM python:3.13.11-alpine3.23@sha256:2f607129b1b915a949320bf0c4831a73d1c1b1be663c2b1d8c93aa35a5f44a95
ARG YTDLP_VERSION=2026.12.12
RUN apk add --no-cache nodejs ffmpeg \
 && pip install --no-cache-dir "yt-dlp[default]==${YTDLP_VERSION}" \
 && adduser -D -u 985 media 2>/dev/null || true
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
