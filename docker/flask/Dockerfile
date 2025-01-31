FROM python:3
USER root

RUN apt-get update
RUN apt-get -y install locales-all && apt-get -y install locales nano vim less sudo

RUN pip install --upgrade pip && pip install --upgrade setuptools

RUN pip install Flask
RUN pip install flask_socketio
RUN pip install psycopg2
RUN pip install flask_cors
RUN pip install flask_jwt_extended

WORKDIR /home

EXPOSE 8888
