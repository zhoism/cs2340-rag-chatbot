"""Development dataset loaded by `manage.py seed_dev`. Sources must allow scripted requests (not Ready.gov/fema.gov)."""

DATASET_SOURCES = [
    {
        "title": "Hurricane Safety",
        "source": "NWS",
        "url": "https://www.weather.gov/safety/hurricane",
    },
    {
        "title": "Hurricane Preparedness",
        "source": "NWS",
        "url": "https://www.weather.gov/safety/hurricane-plan",
    },
    {
        "title": "Flood Safety",
        "source": "NWS",
        "url": "https://www.weather.gov/safety/flood",
    },
    {
        "title": "Flood Safety During a Flood",
        "source": "NWS",
        "url": "https://www.weather.gov/safety/flood-during",
    },
    {
        "title": "Turn Around Don't Drown",
        "source": "NWS",
        "url": "https://www.weather.gov/safety/flood-turn-around-dont-drown",
    },
]

def get_dataset_sources():
    return [source.copy() for source in DATASET_SOURCES]
