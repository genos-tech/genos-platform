# Locust runner for the load tests (MIP-632). Used by loadtest/run.sh; no host install needed.
# python:3.12-slim, pinned by digest (MIP-2269); Dependabot (docker) moves it.
# python-socketio + websocket-client (MIP-2736): the WebSocketUser class opens real Socket.IO clients.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN pip install --no-cache-dir locust==2.47.0 "python-socketio[client]==5.13.0" websocket-client==1.8.0
WORKDIR /loadtest
ENTRYPOINT ["locust"]
