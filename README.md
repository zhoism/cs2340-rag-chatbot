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

## Development dataset and knowledge base

Developers define and update the development dataset in `rag/dataset.py`.
Keep its sources compatible with the NWS-specific weather.gov parser used by
`seed_dev`. The command `python manage.py seed_dev` is development-only: it
replaces all stored documents and their searchable chunks with the configured
sources. Do not use it to preserve an existing knowledge base.

Website Reload rebuilds chunks and embeddings from saved documents; it does
not fetch fresh webpages or apply changes to the source list. Production
ingestion and preprocessing integration belongs to user stories #6/#7.
