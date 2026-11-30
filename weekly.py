"""Synthèse publique et graphiques des prévisions horaires."""
import base64
import html
from math import ceil, floor
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from solar_display import daylight_times, veil_icon, veiled_sky

DAYS = ('Lun', 'Mar', 'Mer', 'Jeu', 'Ven', 'Sam', 'Dim')


def ensemble(frames, index):
    data = pd.DataFrame(columns=["temp", "feel", "sun", "liquid", "rain", "wind", "gust", "code"], index=index, dtype=float)
    if frames:
        joined = pd.concat([frame.set_index('time') for frame in frames])
        numerical = joined.drop(columns=['code'])
        data = numerical.groupby(level=0).mean().reindex(index)
        # Les codes météo sont des catégories. Retenir le plus fréquent.
        codes = joined['code'].dropna()
        data['code'] = codes.groupby(level=0).agg(lambda values: values.mode().iloc[-1]).reindex(index)
        data['sources'] = joined['temp'].groupby(level=0).count().reindex(index, fill_value=0)
    return data


def weather(code, night=False):
    if pd.isna(code): return '…', 'Conditions indisponibles'
    if code == 0: return ('🌙', 'Ciel serein') if night else ('☀️', 'Ciel dégagé')
    if code == 1: return ('☁️' if night else '🌤️'), 'Peu nuageux'
    if code == 2: return ('☁️' if night else '🌤️'), 'Partiellement nuageux'
    if code == 3: return '☁️', 'Couvert'
    if code <= 48: return '🌫️', 'Brouillard'
    if 71 <= code <= 77 or code in (85, 86): return '🌨️', 'Neige'
    if code >= 95: return '⛈️', 'Orage'
    return '🌧️', 'Précipitations'


def station_condition(row):
    """Applique les seuils du bandeau de Station Météo Final."""
    code = row.get('code', float('nan'))
    rain = row.get('rain', float('nan'))
    cloud = row.get('cloud', float('nan'))
    sun = row.get('sun', float('nan')) / 3600
    humidity, temp, dew, wind = (row.get(field, float('nan')) for field in ('rh', 'temp', 'dew', 'wind'))
    fog = code in (45, 48) or (humidity >= 95 and abs(temp - dew) <= 1.4 and wind <= 10)
    if fog:
        return 48 if code == 48 else 45, 'brouillard', 'Brouillard givrant' if code == 48 else 'Brume / brouillard possible'
    if code in (95, 96, 99):
        return code, 'orage', {95: 'Orage', 96: 'Orage avec grêle', 99: 'Orage violent'}[code]
    if code in (56, 57, 66, 67):
        return code, 'pluie_faible', 'Précipitations verglaçantes'
    if code in (71, 73, 75, 77, 85, 86):
        return code, None, weather(code)[1]
    if code in (51, 53, 55) and not rain >= 1:
        return code, 'bruine', {51: 'Bruine faible', 53: 'Bruine', 55: 'Bruine forte'}[code]
    if rain >= 4 or code in (65, 82):
        return 65, 'pluie_forte', 'Averses fortes' if code == 82 else 'Pluie forte'
    if rain >= 1 or code in (63, 81):
        icon = 'eclaircies_pluie' if sun >= .15 or cloud < 78 else 'pluie_moderee'
        return 63, icon, 'Averses' if code == 81 else 'Pluie'
    if rain > .05 or row.get('rain_probability', float('nan')) >= 45 or code in (51, 53, 55, 61, 80):
        icon = 'eclaircies_pluie' if sun >= .15 or cloud < 78 else 'pluie_faible'
        return 61, icon, 'Averses faibles' if code == 80 else 'Pluie faible'
    if code == 0 or cloud < 22:
        return 0, 'ciel_clair', 'Ciel clair'
    if sun >= .65 or code == 1 or cloud < 45:
        return 1, 'peu_nuageux', 'Peu nuageux'
    if sun >= .25 or code == 2 or cloud < 70:
        return 2, 'partiellement_nuageux', 'Partiellement nuageux'
    if code == 3 or pd.notna(cloud):
        return 3, 'tres_nuageux', 'Couvert'
    return code, None, weather(code)[1]


@st.cache_data(show_spinner=False)
def station_icon(asset):
    path = Path(__file__).parent / 'icons' / f'{asset}.png'
    return base64.b64encode(path.read_bytes()).decode('ascii')


def measure(value, unit, precision=0):
    return '—' if pd.isna(value) else f'{value:.{precision}f}{unit}'.replace('.', ',')


def weather_icon(symbol, label, asset=None):
    title = html.escape(label)
    if asset:
        symbol = f'<img src="data:image/png;base64,{station_icon(asset)}" alt="">'
    return f'<span class="weather-icon" role="img" aria-label="{title}" title="{title}">{symbol}</span>'


def local_banner_sky(conditions, observation, condition_hour, night):
    code, asset, condition = station_condition(conditions)
    source = f'Estimation du ciel à {condition_hour:%H:%M}'
    if observation:
        observed_code, description, observation_source = observation
        source = observation_source if observed_code is not None else f'{source} · {observation_source.removeprefix("Conditions prévues · ")}'
        if observed_code is not None:
            code, asset, condition = station_condition({'code': observed_code})
            condition = description or condition
    if (not observation or observation[0] is None) and code in (0, 1, 2, 3) and veiled_sky(conditions):
        return veil_icon(night), 'Ciel voilé', source
    if night and code == 0 and condition == 'Ciel clair':
        condition = 'Ciel serein'
    icon, _ = weather(code, night=night)
    if code == 3 or (night and code in (0, 1, 2)) or (observation and observation[0] is not None):
        asset = None
    return weather_icon(icon, condition, asset), condition, source


def hero(target, location, heading, row, conditions, observation, condition_hour, *,
         reves_sky=None, night=False, background='day'):
    icon, condition, source = reves_sky or local_banner_sky(conditions, observation, condition_hour, night)
    if not icon.startswith('<span class="weather-icon"'):
        icon = weather_icon(icon, condition)
    temp = measure(row.get('temp', float('nan')), ' °C', 1)
    feel = measure(row.get('feel', float('nan')), ' °C', 1)
    feel_source = row.get('feel_source', '')
    feel_note = f'<div class="sub">{html.escape(feel_source)}</div>' if feel_source else ''
    target.markdown(f'''<div class="hero hero-{background}"><h1>Météo</h1>
    <div class="hero-location">{html.escape(location)}</div>
    <div class="sub">© 2026 David Vergucht</div>
    <div class="hero-heading">{html.escape(heading)} · Heure belge</div>
    <div class="forecast-current"><div><div class="forecast-temperature">{temp}</div>
    <div class="forecast-feel">Ressenti {feel}{feel_note}</div><div class="forecast-condition">{html.escape(condition)}</div></div>{icon}</div>
    <div class="sub">{html.escape(source)}</div></div>''', unsafe_allow_html=True)


def fog_icon():
    return weather_icon('🌫️', 'Brouillard possible', 'brouillard')


def summary_icon(code, icon, label, night=False):
    asset = {0: 'ciel_clair', 1: 'peu_nuageux', 2: 'partiellement_nuageux'}.get(code) if not night else None
    return weather_icon(icon, label, asset)


def period_summary_icon(hours, start, end, sunrise, sunset, fog, *, require_fog_signal=False):
    if ((fog >= start) & (fog < end)).any():
        return fog_icon()
    lit_start, lit_end = max(start, sunrise), min(end, sunset)
    night = lit_start >= lit_end
    if night:
        sample = hours.loc[(hours.index >= start) & (hours.index < end)]
    else:
        # The weather code describes the hour at its timestamp. Sunshine duration
        # is accumulated over the preceding hour.
        sample = hours.loc[(hours.index >= pd.Timestamp(lit_start).floor('h')) & (hours.index < lit_end)]
    weather_codes = sample['code']
    if require_fog_signal:
        weather_codes = weather_codes[~weather_codes.isin([45, 48])]
    codes = weather_codes.mode()
    code = codes.iloc[-1] if not codes.empty else float('nan')
    if pd.notna(code) and code in (0, 1, 2, 3):
        if veiled_sky(sample.mean(numeric_only=True)):
            return weather_icon(veil_icon(night), 'Ciel voilé')
    if not night and (pd.isna(code) or code in (0, 1, 2, 3)):
        sun = hours['sun']
        sunshine = 0.0
        for valid_at, seconds in sun.dropna().items():
            hour_start = valid_at - pd.Timedelta(hours=1)
            overlap = max(0, (min(valid_at, lit_end) - max(hour_start, lit_start)).total_seconds())
            sunshine += min(max(0, seconds), overlap)
        daytime = (lit_end - lit_start).total_seconds()
        if sunshine >= daytime * .7:
            code = 0
        elif sunshine >= min(2700, daytime * .3) and (pd.isna(code) or code >= 2):
            code = 2
    icon, label = weather(code, night=night)
    return summary_icon(code, icon, label, night)


def period_temperature(week, start, end, selection):
    sample = week.loc[(week.index >= start) & (week.index < end)]
    available = sample['temp'].dropna()
    if available.empty:
        return float('nan'), float('nan')
    hour = available.idxmax() if selection == 'max' else available.idxmin()
    return sample.at[hour, 'temp'], sample.at[hour, 'feel']


def render_day(week, now, latitude, longitude, fog):
    day = now.normalize()
    next_day = day + pd.DateOffset(days=1)
    morning, noon, evening = (day.replace(hour=hour) for hour in (6, 12, 18))
    sunrise, sunset = daylight_times(latitude, longitude, day)
    next_sunrise, next_sunset = daylight_times(latitude, longitude, next_day)
    hour = pd.Timedelta(hours=1)
    at_18 = week[['temp', 'feel']].reindex([evening]).iloc[0]
    periods = (
        ('Matin', morning, noon, sunrise, sunset, 'Min. à l’aube',
         period_temperature(week, sunrise - hour, sunrise + hour, 'min')),
        ('Après-midi', noon, evening, sunrise, sunset, 'Max. de l’après-midi',
         period_temperature(week, noon, evening, 'max')),
        ('Soirée', evening, next_day, sunrise, sunset, 'À 18 h',
         (at_18['temp'], at_18['feel'])),
        ('Nuit', next_day, next_day.replace(hour=6), next_sunrise, next_sunset, 'Min. de la nuit',
         period_temperature(week, next_day, next_day.replace(hour=6), 'min')),
    )
    cards = []
    for label, start, end, rise, sets, caption, (temperature, feel) in periods:
        icon = period_summary_icon(week, start, end, rise, sets, fog, require_fog_signal=True)
        cards.append(
            f'<div class="day-period"><strong>{label}</strong>{icon}'
            f'<div class="period-temperature">{caption}<b>{measure(temperature, " °C", 1)}</b></div>'
            f'<div class="period-feel">Ressenti {measure(feel, " °C", 1)}</div></div>'
        )
    st.markdown('<div class="day-periods">' + ''.join(cards) + '</div>', unsafe_allow_html=True)
    valid_at = now.tz_convert('UTC').floor('h').tz_convert(now.tzinfo) + pd.Timedelta(hours=1)
    if valid_at not in week.index:
        st.info('Les prévisions de la prochaine heure sont indisponibles.')
        return
    row = week.loc[valid_at]
    cards = [('Pluie', measure(row['rain'], ' mm', 1)), ('Vent', measure(row['wind'], ' km/h')),
             ('Rafales', measure(row['gust'], ' km/h'))]
    st.markdown('<div class="day-cards">' + ''.join(
        f'<div class="day-card"><b>{label}</b><strong>{value}</strong></div>' for label, value in cards
    ) + '</div>', unsafe_allow_html=True)
    st.caption(f'Prévisions de la prochaine heure · {valid_at:%d/%m à %H:%M} · Heure belge')


def fog_levels(frame):
    values = frame.reindex(columns=['visibility', 'rh', 'temp', 'dew', 'lowcloud', 'code'])
    visibility = values['visibility']
    levels = pd.Series(0, index=frame.index, dtype=int)
    for level, limit in enumerate((1000, 500, 200, 50), 1):
        levels = levels.mask(visibility.lt(limit), level)
    proxy = values['rh'].ge(97) & (values['temp'] - values['dew']).le(1) & values['lowcloud'].ge(70)
    return levels.mask(levels.eq(0) & (values['code'].isin([45, 48]) | (visibility.isna() & proxy)), 1)


def fog_hours(frames, start, *, confirmed_only=False):
    votes = pd.DatetimeIndex([], tz=start.tz)
    persistent_hours = votes
    one_hour = pd.Timedelta(hours=1)
    for frame in frames:
        forecast = frame.loc[frame['time'].ge(start)]
        signal = pd.DatetimeIndex(forecast.loc[fog_levels(forecast).gt(0), 'time']).unique()
        if confirmed_only:
            adjacent = signal.isin(signal + one_hour) | signal.isin(signal - one_hour)
            persistent_hours = persistent_hours.union(signal[adjacent])
        votes = votes.append(signal)
    if confirmed_only:
        return persistent_hours.union(votes[votes.duplicated()].unique()).sort_values()
    return votes.unique().sort_values()


def render_summary(week, days, latitude, longitude, fog):
    st.caption('Min. / max. · Soleil estimé · Précipitations · Rafales max.')
    for day in days:
        hours = week.loc[week.index.date == day.date()]
        cells = [f'<strong>{DAYS[day.dayofweek]} <br>{day:%d/%m}</strong>']
        if hours.empty or hours['temp'].isna().all():
            cells.append('<span>Données indisponibles</span>')
        else:
            sunrise, sunset = daylight_times(latitude, longitude, day)
            six, noon, eighteen = (day.replace(hour=hour) for hour in (6, 12, 18))
            morning, evening = min(six, sunrise), max(eighteen, sunset)
            periods = [(morning, noon), (noon, evening)]
            icons = [period_summary_icon(hours, start, end, sunrise, sunset, fog) for start, end in periods]
            day_fog = fog[fog.date == day.date()]
            # Retain a night/evening signal if it lies outside the two daytime icons.
            daytime_fog = ((day_fog >= morning) & (day_fog < evening)).any()
            weather = ' → '.join(icons)
            if len(day_fog) and not daytime_fog:
                weather += ' ' + fog_icon()
            cells += [
                weather,
                f'{measure(hours.temp.min(), "°")} / {measure(hours.temp.max(), "°")}',
                f'<span class="mobile-metric">Soleil</span>☀️ {measure(hours.sun.sum(min_count=len(hours)) / 3600, " h", 1)}',
                f'<span class="mobile-metric">Pluie</span>💧 {measure(hours.rain.sum(min_count=len(hours)), " mm", 1)}',
                f'<span class="mobile-metric">Rafales</span>💨 {measure(hours.gust.max(), " km/h")}',
            ]
        st.markdown('<div class="forecast-day">' + ''.join(f'<div>{c}</div>' for c in cells) + '</div>',
                    unsafe_allow_html=True)


def render_charts(week, days):
    st.caption('Heure belge')
    x = week.index.tz_localize(None)
    specs = [
        ('Température et ressenti', '°C', [('temp', 'Température', '#40c9ff'), ('feel', 'Ressenti', '#ffc55a')], False),
        ('Durée de soleil estimée', 'min/h', [('sun', 'Soleil', '#ffc55a')], True),
        ('Pluie prévue', 'mm/h', [('liquid', 'Pluie', '#40c9ff')], True),
        ('Vent et rafales', 'km/h', [('wind', 'Vent', '#70e0ed'), ('gust', 'Rafales', '#4c9dff')], False),
    ]
    for title, unit, traces, bars in specs:
        st.subheader(title)
        fig = go.Figure()
        for field, label, color in traces:
            values = week[field] / 60 if field == 'sun' else week[field]
            if not values.notna().any():
                continue
            if bars:
                fig.add_bar(x=x, y=values, name=label, marker_color=color)
            else:
                precision = '.1f' if unit == '°C' else '.0f'
                fig.add_scatter(x=x, y=values, name=label, line={'color': color}, mode='lines',
                                hovertemplate=f'%{{y:{precision}}} {unit}<extra>{label}</extra>')
        if not fig.data:
            st.info('Aucune donnée disponible pour ce graphique.')
            continue
        fig.update_layout(
            template='plotly_dark', height=310, margin=dict(l=10, r=12, t=10, b=70),
            yaxis_title=unit, hovermode='x unified', legend=dict(orientation='h', y=-0.25),
        )
        fig.update_xaxes(tickvals=days.tz_localize(None),
                         ticktext=[f'{DAYS[d.dayofweek]}<br>{d:%d/%m}' for d in days],
                         hoverformat='%d/%m %H:%M')
        if unit == '°C':
            values = week[['temp', 'feel']].stack()
            low, high = values.min(), values.max()
            step = 1 if high - low <= 16 else 2 if high - low <= 32 else 5
            fig.update_yaxes(tickmode='linear', tick0=0, dtick=step, tickformat='+d',
                             zeroline=True, zerolinecolor='#f4f7ff', zerolinewidth=3,
                             range=[floor(low / step) * step - step / 2,
                                    ceil(high / step) * step + step / 2], automargin=True)
        st.plotly_chart(fig, use_container_width=True, key=f'chart_{traces[0][0]}')
