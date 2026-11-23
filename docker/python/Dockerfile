# Pinned by digest (MIP-2269); Dependabot (docker) moves it.
FROM python:3@sha256:46837ed3105db0029b6d656816185c6258e3b39690532fb782428e0a5fd76182
USER root

RUN apt-get update
RUN apt-get -y install locales-all && apt-get -y install locales nano vim less sudo

RUN pip install --upgrade pip && pip install --upgrade setuptools

RUN pip install Flask
RUN pip install flask_socketio
RUN pip install psycopg2==2.9.10
RUN pip install flask_cors
RUN pip install flask_jwt_extended
RUN pip install pytz
RUN pip install requests==2.32.3
RUN pip install django==5.1.5
RUN pip install djangorestframework==3.15.2
RUN pip install djangorestframework-simplejwt==5.4.0
RUN pip install django-cors-headers==4.7.0
RUN pip install opensearch-py==3.0.0
RUN pip install openai==2.5.0
RUN pip install google-genai==2.3.0
RUN pip install anthropic==0.102.0
RUN pip install PyYAML==6.0.2
RUN pip install whitenoise==6.12.0
RUN pip install dj_database_url==3.1.2
RUN pip install tavily-python
RUN pip install django-anymail[resend]

# Caching + Web Push. These are used by the app (django-redis backs
# settings.CACHES incl. the push-presence key; pywebpush sends the VAPID
# Web Push notifications) and are in the Pipfile, but were previously
# installed ad-hoc into the running container. Pin them so a fresh build
# reproduces the working image. Versions match the running container.
RUN pip install django-redis==6.0.0
RUN pip install cachetools==7.1.4
RUN pip install pywebpush==2.3.0

WORKDIR /home

EXPOSE 8888
EXPOSE 8889
