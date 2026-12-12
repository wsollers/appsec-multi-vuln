FROM alpine:3.25.0@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc
RUN adduser -D -H -u 10001 app
WORKDIR /work
USER app
HEALTHCHECK --interval=30s --timeout=3s CMD ["sh", "-c", "true"]
CMD ["sh", "-c", "echo ready"]
