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

Developers define and update the development dataset in `rag/dataset.py`
(sources must allow scripted requests; Ready.gov and fema.gov do not).
`python manage.py seed_dev` is development-only: it replaces all stored
documents and their searchable chunks with those sources.

To add sources without wiping anything, use the forms on
`/manage/knowledge-base/` (staff only) or the command line:

```bash
python manage.py ingest url https://www.weather.gov/safety/flood
python manage.py ingest file ready-kit.html --source "Ready.gov" --url https://www.ready.gov/kit
```

Ready.gov and fema.gov pages must be saved in a browser ("Webpage, HTML Only")
and uploaded as files.

Website Reload rebuilds chunks and embeddings from saved documents; it does
not fetch fresh webpages.

## Performance monitoring

Staff can view latency and failure statistics at `/manage/performance/`.
Metrics cover accepted chatbot requests whose monitoring records were saved.
Recording is best-effort: database errors or process termination can leave gaps,
so the dashboard is not a guaranteed count of all traffic.
