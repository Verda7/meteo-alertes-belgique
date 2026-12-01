"""Observation du ciel à Charleroi pour le bandeau de Rèves."""

from solar_display import daylight_times
from weekly import local_banner_sky, weather, weather_icon

REVES_COORDINATES = (50.5384, 4.4523)
OBSERVED_ICONS = {
    0: ('☀️', 'Ciel dégagé'),
    1: ('🌤️', 'Peu nuageux'),
    2: ('⛅', 'Partiellement nuageux'),
    3: ('☁️', 'Couvert'),
    45: ('🌫️', 'Brouillard'),
    51: ('🌦️', 'Bruine'),
    61: ('🌧️', 'Pluie'),
    66: ('🌧️', 'Précipitations verglaçantes'),
    73: ('🌨️', 'Neige'),
    77: ('🌨️', 'Grésil ou grêle'),
    95: ('⛈️', 'Orage'),
}


def reves_banner_sky(observation, now, valid_at, conditions):
    sunrise, sunset = daylight_times(*REVES_COORDINATES, now)
    night = not sunrise <= now < sunset
    if not night and observation and observation[0] in (0, 1, 2, 3):
        return local_banner_sky(conditions, observation, valid_at, night)
    if observation and observation[0] in OBSERVED_ICONS:
        code, description, source = observation
        icon, label = OBSERVED_ICONS[code]
        if night and code == 0:
            icon, label = '🌙', 'Ciel serein'
        elif night and code in (1, 2):
            icon, _ = weather(code, night=True)
        label = description or label
        asset = 'partiellement_nuageux' if code == 2 and not night else None
        if label == 'Très nuageux':
            asset = 'tres_nuageux'
        return weather_icon(icon, label, asset), label, source
    return local_banner_sky(conditions, observation, valid_at, night)
