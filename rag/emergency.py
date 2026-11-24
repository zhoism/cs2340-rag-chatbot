#Official emergency resources (#14).
from .prompts import classify

EMERGENCY_RESOURCES = [
    {"label": "Call 911 if you are in immediate danger", "url": "tel:911"},
    {"label": "FEMA", "url": "https://www.fema.gov"},
    {"label": "Ready.gov", "url": "https://www.ready.gov"},
    {"label": "National Weather Service", "url": "https://www.weather.gov"},
]

#Return the emergency resources if the question looks like an active emergency, else [].
def resources_for(question: str) -> list:
    if classify(question).name == "emergency":
        return EMERGENCY_RESOURCES
    return []
