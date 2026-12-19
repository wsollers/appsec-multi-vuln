FROM alpine:3.25.1@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
RUN adduser -D -H -u 10001 app
WORKDIR /work
USER app
HEALTHCHECK --interval=30s --timeout=3s CMD ["sh", "-c", "true"]
CMD ["sh", "-c", "echo ready"]
