FROM python:3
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

WORKDIR /home

EXPOSE 8888
EXPOSE 8889
