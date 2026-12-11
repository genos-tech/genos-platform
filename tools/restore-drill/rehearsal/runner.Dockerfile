FROM bash:3.2
RUN apk add --no-cache docker-cli docker-cli-buildx git && ! ls /bin/bash 2>/dev/null; ln -sf /usr/local/bin/bash /bin/bash && bash --version | head -1
