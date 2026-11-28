"""Ciel du bandeau de Rèves selon la méthode de Station Météo Finale."""

import pandas as pd
import requests

from solar_display import daylight_times, veil_icon, veiled_sky

REVES_COORDINATES = (50.5384, 4.4523)
STATION_MODELS = ('best_match', 'ecmwf_ifs04', 'icon_eu', 'meteofrance_arome_france_hd')
FORECAST_CONDITIONS = {
    0: ('☀️', 'Ciel clair'),
    1: ('🌤️', 'Peu nuageux'),
    2: ('⛅', 'Partiellement nuageux'),
    3: ('☁️', 'Couvert'),
    45: ('🌫️', 'Brume / brouillard'),
    48: ('🌫️', 'Brouillard givrant'),
    51: ('🌦️', 'Bruine faible'),
    53: ('🌦️', 'Bruine'),
    55: ('🌧️', 'Bruine forte'),
    61: ('🌦️', 'Pluie faible'),
    63: ('🌧️', 'Pluie'),
    65: ('🌧️', 'Pluie forte'),
    71: ('🌨️', 'Neige faible'),
    73: ('🌨️', 'Neige'),
    75: ('🌨️', 'Neige forte'),
    80: ('🌦️', 'Averses faibles'),
    81: ('🌧️', 'Averses'),
    82: ('🌧️', 'Averses fortes'),
    95: ('⛈️', 'Orage'),
    96: ('⛈️', 'Orage avec grêle'),
    99: ('⛈️', 'Orage violent'),
}
OBSERVED_CONDITIONS = {
    0: ('☀️', 'Ciel dégagé'),
    1: FORECAST_CONDITIONS[1],
    2: FORECAST_CONDITIONS[2],
    3: FORECAST_CONDITIONS[3],
    45: ('🌫️', 'Brouillard'),
    51: ('🌦️', 'Bruine'),
    61: ('🌧️', 'Pluie'),
    66: ('🌧️', 'Précipitations verglaçantes'),
    73: FORECAST_CONDITIONS[73],
    77: ('🌨️', 'Grésil ou grêle'),
    95: FORECAST_CONDITIONS[95],
}


def station_forecast(load_model, valid_at):
    rows = []
    for model in (*STATION_MODELS, 'gfs_global'):
        if model == 'gfs_global' and rows:
            break
        try:
            data = load_model('forecast', model, *REVES_COORDINATES)
        except (ValueError, requests.RequestException, TypeError):
            continue
        row = data.loc[data['time'] == valid_at]
        if not row.empty and pd.notna(row['code'].iloc[0]):
            rows.append(row)
    if not rows:
        return None
    combined = pd.concat(rows, ignore_index=True)
    fields = ['rh', 'temp', 'dew', 'wind', 'gust', 'rain', 'rain_probability', 'cape', 'sun', 'cloud']
    forecast = combined[fields].mean().fillna({'cloud': 80}).fillna(0)
    for field in ('highcloud', 'midcloud', 'lowcloud'):
        forecast[field] = combined[field].mean()
    forecast['code'] = int(combined['code'].median().round())
    return forecast


def clear_forecast(forecast):
    code, rain = forecast['code'], forecast['rain']
    storm_score = round(
        min(34, max(0, forecast['cape'] / 46))
        + min(18, max(0, rain * 5.2))
        + min(22, max(0, (forecast['gust'] - 44) * .42))
        + min(7, max(0, (forecast['rh'] - 70) * .14)), 1
    )
    if storm_score >= 35 or code in (51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99):
        return False
    if rain > .05 or forecast['rain_probability'] >= 45:
        return False
    cloud, sun = forecast['cloud'], forecast['sun'] / 3600
    return (sun >= .65 and cloud < 22) or (sun < .25 and (code == 0 or cloud < 22))


def reves_banner_sky(load_model, observation, now, valid_at):
    sunrise, sunset = daylight_times(*REVES_COORDINATES, now)
    night = not sunrise <= now < sunset
    if observation and observation[0] is not None:
        code, description, source = observation
        icon, label = OBSERVED_CONDITIONS[code]
        if night and code == 0:
            icon, label = '🌙', 'Ciel serein'
        elif night and code in (1, 2):
            icon = '☁️'
        return icon, description or label, source

    forecast = station_forecast(load_model, valid_at)
    if forecast is None:
        return '…', 'Conditions indisponibles', 'Estimation du ciel indisponible'

    code = forecast['code']
    source = f'Estimation du ciel à {valid_at:%H:%M}'
    if code in (45, 48) or (
        forecast['rh'] >= 95 and abs(forecast['temp'] - forecast['dew']) <= 1.4
        and forecast['wind'] <= 10
    ):
        return '🌫️', 'Brume / brouillard possible', source
    if code in (0, 1, 2, 3) and veiled_sky(forecast):
        return veil_icon(night), 'Ciel voilé', source
    if night and code != 3 and clear_forecast(forecast):
        return '🌙', 'Ciel serein', source
    icon, label = FORECAST_CONDITIONS.get(code, ('…', 'Variable'))
    return icon, label, source
