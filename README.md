# CS 2340 Project 3: RAG Disaster Chatbot

Django web app for a RAG chatbot answering disaster-preparedness questions from verified sources.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000/.
