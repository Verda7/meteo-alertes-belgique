"""Lever, coucher et présentation du ciel selon la localité."""

from datetime import timedelta

from astral import Observer
from astral.sun import sun


def daylight_times(latitude, longitude, when):
    times = sun(Observer(latitude, longitude), date=when.date(), tzinfo=when.tzinfo)
    return times['sunrise'], times['sunset']


def sky_background(now, sunrise, sunset):
    transition = timedelta(minutes=35)
    if abs(now - sunrise) <= transition:
        return 'dawn'
    if abs(now - sunset) <= transition:
        return 'dusk'
    return 'day' if sunrise <= now < sunset else 'night'


def veiled_sky(row):
    return (
        row.get('highcloud', 0) >= 50
        and row.get('midcloud', 100) <= 30
        and row.get('lowcloud', 100) <= 30
        and row.get('rain', 0) <= .05
    )


def veil_icon(night=False):
    symbol = '🌙' if night else '☀️'
    return f'<span class="veil-icon" role="img" aria-label="Ciel voilé" title="Ciel voilé">{symbol}</span>'
