# Locust runner for the load tests (MIP-632). Used by loadtest/run.sh; no host install needed.
FROM python:3.12-slim
RUN pip install --no-cache-dir locust==2.47.0
WORKDIR /loadtest
ENTRYPOINT ["locust"]
