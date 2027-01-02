"""Météo Alertes — Belgique. © 2026 David Vergucht.
Application Streamlit de surveillance météorologique locale.
"""
from __future__ import annotations
import html
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from inspect import signature
from pathlib import Path
from threading import Lock
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import pandas as pd
import requests
import streamlit as st
from streamlit.components.v1 import html as component_html, iframe
from streamlit_searchbox import st_searchbox
from weekly import (confirmed_fog_hours, day_cloud_condition, ensemble, fog_levels, hero as render_forecast_hero,
                    render_charts, render_day, render_summary)
from localities import DEFAULT_LOCALITY, search_localities
from observations import (belgian_reports, charleroi_feel, closest_temperature,
                          nearby_observation, network_readings, reves_rain_totals, reves_reading)
from reves_sky import REVES_COORDINATES, reves_banner_sky
from solar_display import daylight_times, sky_background
from ephemerides import ephemerides_markup
from satellite import reves_night_sky, satellite_sky
from webcam_sky import REVES_WEBCAM, reves_webcam_sky
from official import COLORS as IRM_COLORS, COLOR_INDICATORS, ZONES, current_warnings, official_feed
from xml.etree.ElementTree import ParseError

BELGIAN_TIME = ZoneInfo('Europe/Brussels')
ICE_RISK_LABEL = 'Givre / Plaques de glace / Verglas'
FROST_LEVELS = ('Aucun risque', 'Faible', 'Modéré', 'Fort', 'Sévère')
PUBLIC_RISKS = {
    'verglas': 'Le risque de givre ou de plaques de glace est également présent.',
    'brouillard': 'De la brume ou du brouillard pourrait localement réduire la visibilité.',
    'neige': 'Des chutes de neige sont à prévoir par endroits.',
    'vent': 'De fortes rafales de vent sont à prévoir.',
    'pluie': 'Les modèles signalent un risque de fortes précipitations.',
    'orage': 'Des orages pourraient se développer localement.',
}

TZ = BELGIAN_TIME
MODELS = {
    'AROME France HD': ('forecast', 'meteofrance_arome_france_hd'),
    'ICON-D2': ('forecast', 'dwd_icon_d2_native'),
    'ECMWF IFS 9 km': ('forecast', 'ecmwf_ifs'),
    'ECMWF IFS 0,25°': ('forecast', 'ecmwf_ifs025'),
    'ICON-EU': ('forecast', 'dwd_icon_eu_native'),
    'ICON Global': ('forecast', 'icon_global'),
}
CONDITION_MODELS = ('AROME France HD', 'ICON-D2')
OPENING_MODELS = ('AROME France HD', 'ICON-D2', 'ECMWF IFS 0,25°', 'ICON Global')
WEEKLY_MODELS = ('AROME France HD', 'ICON-D2', 'ECMWF IFS 9 km', 'ECMWF IFS 0,25°', 'ICON-EU')
VIGILANCE_MODELS = tuple(name for name in WEEKLY_MODELS if name != 'ECMWF IFS 9 km')
# Minimum local inspiré des cumuls de référence de l’IRM, en mm sur 1 h, 6 h et 24 h.
RAIN_THRESHOLDS = ((20, 20, 25), (31, 41, 51), (50, 60, 100))
TEMPERATURE_MAP = 'https://maps.meteo-be.net/temperature/recent/bel-m/_latest.fr.png'
PARAMS = {
    'temperature_2m':'temp', 'apparent_temperature':'feel', 'sunshine_duration':'sun', 'relative_humidity_2m':'rh',
    'dew_point_2m':'dew', 'precipitation':'rain', 'snowfall':'snow',
    'precipitation_probability':'rain_probability', 'wind_speed_10m':'wind', 'wind_gusts_10m':'gust',
    'is_day':'daylight', 'cloud_cover_low':'lowcloud', 'cloud_cover_mid':'midcloud',
    'cloud_cover_high':'highcloud', 'cloud_cover':'cloud',
    'visibility':'visibility', 'weather_code':'code',
    'soil_temperature_0cm':'ground', 'rain':'liquid', 'showers':'showers', 'cape':'cape',
}
EVENTS = [
    ('gel','❄️','Gel de l’air'),('gel_sol','❄️','Gel au sol'),
    ('verglas','🧊',ICE_RISK_LABEL),
    ('neige','🌨️','Neige'),('vent','💨','Vent'),
    ('pluie','🌧️','Fortes pluies'),('orage','⛈️','Orages'),
    ('brouillard','🌫️','Brouillard'),
]
LEVELS = ('Aucun risque', 'Faible', 'Modéré', 'Élevé', 'Très élevé')
FROST_KEYS = {'gel', 'gel_sol'}
FROST_CRITERIA = 'Faible dès 0 °C, modéré dès −5 °C, fort dès −10 °C et sévère dès −15 °C.'
CSS = '''
<style>
.block-container{max-width:1160px;padding-bottom:2rem}
[data-testid="stMainBlockContainer"], .block-container{padding-top:3.5rem!important}
#MainMenu,footer{visibility:hidden}
[data-testid="stToolbar"]{display:none}
[data-testid="stHeader"]{background:transparent}
.hero{background:linear-gradient(160deg,#2563eb 0%,#1e3a8a 46%,#020617 100%);color:white;
    border-radius:30px;padding:30px 26px 20px;margin:0 0 14px;box-shadow:0 14px 30px #0005}
.hero.hero-dusk{background:linear-gradient(160deg,#24558a,#224b83 52%,#071735)}
.hero.hero-night{background:linear-gradient(160deg,#122750,#101d3d 63%,#020617)}
.veil-icon{position:relative;display:inline-block;line-height:1.1}
.veil-icon::after{content:"";position:absolute;left:7%;right:3%;top:44%;height:30%;
    background:linear-gradient(to bottom,#f0f6ffa8 0 27%,transparent 27% 42%,#e5eef8cf 42% 71%,transparent 71% 82%,#eef5ff9c 82%);border-radius:50%;pointer-events:none}
.hero h1{font-size:34px;line-height:1.15;margin:0 0 10px;padding:0;color:#fff!important;font-weight:950}
.hero .sub{color:#e2e8fa;font-size:12px;margin:0}
.hero .hero-location{font-size:16px;font-weight:650;line-height:1.35;margin:0 0 8px}
.hero .hero-heading{font-size:16px;color:#e2e8fa;margin:9px 0 16px}
.forecast-current{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 0 10px}
.forecast-current .weather-icon{--icon-size:clamp(62px,21vw,82px);flex:0 0 auto}
.forecast-feel{font-size:21px;margin:6px 0 10px}
.forecast-temperature{font-size:clamp(46px,17vw,68px);line-height:1;font-weight:950;white-space:nowrap}
.forecast-condition{font-size:17px}
.weather-icon{--icon-size:25px;width:var(--icon-size);height:var(--icon-size);font-size:var(--icon-size);
    display:inline-flex;align-items:center;justify-content:center;vertical-align:middle;line-height:1}
.weather-icon img{width:100%;height:100%;object-fit:contain}
.fog-sun{position:relative;display:block;width:100%;height:100%}
.fog-sun img{position:absolute;height:auto}
.fog-sun img:first-child{width:84%;top:-5%;left:8%}
.fog-sun img:last-child{width:100%;height:38%;bottom:-2%;left:0;object-fit:fill}

.weather-faint-sun{position:relative;display:block;width:100%;height:100%}
.weather-faint-sun img{position:absolute;z-index:1;left:0;bottom:8%;width:100%;height:auto}
.weather-faint-sun span{position:absolute;background:#ffdd55;border-radius:20px;
    width:4%;height:15%;min-width:1px;transform-origin:center bottom}
.weather-faint-sun span:nth-child(1){left:22%;top:28%;transform:rotate(-46deg)}
.weather-faint-sun span:nth-child(2){left:29%;top:16%;transform:rotate(-17deg)}
.weather-faint-sun span:nth-child(3){left:38%;top:13%;transform:rotate(18deg)}
.weather-with-sun{position:relative;display:block;width:100%;height:100%;line-height:1}
.weather-with-sun img.sun-badge{position:absolute;width:52%;height:52%;top:0;left:0}
.weather-with-sun .precipitation-symbol{position:absolute;width:86%;height:86%;bottom:0;right:0;font-size:.86em}
.partly-cloudy .partly-cloudy-cloud{position:absolute;left:4%;bottom:16%;width:92%;height:34%;
    background:#e8f0fb;border-radius:999px}
.partly-cloudy-cloud::before,.partly-cloudy-cloud::after{content:"";position:absolute;bottom:0;
    background:inherit;border-radius:50%}
.partly-cloudy-cloud::before{left:23%;width:49%;height:174%}
.partly-cloudy-cloud::after{right:3%;width:40%;height:122%}
.snow-with-sun{position:relative;display:block;width:100%;height:100%;line-height:1}
.snow-with-sun img{position:absolute;top:7%;left:0;width:52%;height:52%}
.snow-with-sun .snow-cloud{position:absolute;top:34%;right:0;font-size:calc(var(--icon-size) * .68);line-height:1}
.snow-with-sun .snowflakes{position:absolute;bottom:0;right:10%;color:#96ddff;white-space:nowrap;
    font-size:calc(var(--icon-size) * .24);line-height:1}
.moon-cloud{position:relative;width:1em;height:1em;display:inline-block;line-height:1}
.moon-cloud span{position:absolute}
.moon-cloud span:first-child{font-size:.83em;top:0;left:0}
.moon-cloud span:last-child{right:0;bottom:0;font-size:.55em}
.moon-cloud.larger-cloud span:last-child{font-size:.78em}
.day-periods{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:12px}
.day-period,.day-card{background:linear-gradient(145deg,#2e5d98,#244775);
    border:1px solid #6e91bd;color:#fff;text-align:center}
.day-period{display:flex;flex-direction:column;align-items:center;gap:7px;padding:11px 2px;
    border-radius:14px}
.day-period strong{font-size:clamp(10px,3.1vw,15px)}
.day-period .period-date{font-size:.76rem;color:#dbeaff}
.day-period .weather-icon{--icon-size:clamp(28px,9vw,42px)}
.day-period .weather-with-sun img.sun-badge,.partly-cloudy img.sun-badge{top:12%;left:8%}
.day-period .period-temperature,.day-period .period-feel{font-size:.86rem;line-height:1.35;color:#e2e8fa}
.day-period .period-temperature b{display:block;color:#fff;font-size:1.12rem;font-variant-numeric:tabular-nums}
@media(max-width:520px){.day-periods{grid-template-columns:repeat(2,minmax(0,1fr))}}
.day-cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.day-card{border-radius:18px;padding:13px}
.day-card b{display:block;font-size:16px}.day-card strong{display:block;font-size:22px;margin-top:7px}
.temperature-map{max-width:900px;margin:auto;overflow:auto;max-height:72vh;overscroll-behavior:contain}
.temperature-map img{display:block;max-width:none;height:auto}
.temperature-map.is-fit{max-height:none;overflow:visible}
.temperature-map.is-fit img{max-height:72vh;object-fit:contain}
.forecast-day{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));align-items:center;
    background:linear-gradient(115deg,#153b78,#12274b);color:white;border:1px solid #648cc189;
    border-radius:16px;padding:12px;margin-bottom:6px;text-align:center;font-size:14px;gap:8px}
.forecast-day > div:not(:first-child){border-left:1px solid #aac8ef55;padding-left:6px}
.forecast-day .mobile-metric{display:none}
@media(max-width:600px){
    .forecast-day{grid-template-columns:.74fr 1.13fr .99fr .89fr 1.08fr 1.27fr;
        gap:0;padding:9px 4px;min-height:56px;font-size:clamp(9px,2.9vw,13px);
        -webkit-text-size-adjust:none;text-size-adjust:none;font-variant-numeric:tabular-nums}
    .forecast-day > div{padding:0 2px;line-height:1.25;overflow-wrap:normal}
    .forecast-day > div:not(:first-child){padding-left:2px}
    .forecast-day > div:nth-child(2){white-space:normal}
    .forecast-day .weather-icon{--icon-size:clamp(15px,4.2vw,22px)}
    .forecast-day > div:nth-child(3){font-weight:750}
    .forecast-day > div:nth-child(n+3){white-space:nowrap}
    .forecast-day > div:nth-child(2):last-child{grid-column:span 5;white-space:normal}
}
.risk{background:rgba(120,145,165,.07);border:1px solid rgba(135,153,176,.22);border-radius:17px;padding:16px 17px;margin:0 0 11px}
.risk .top{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.risk .name{font-weight:800;font-size:17px}
.risk .desc{font-size:13px;opacity:.82;margin-top:9px;line-height:1.5}
.risk .times{font-size:12px;opacity:.84;margin-top:9px}
.pill{display:inline-block;border-radius:100px;padding:5px 11px;font-weight:800;font-size:11px;white-space:nowrap}
.pill-none{background:#2f9c7830;color:#46b994}.pill-low{background:#62a7e52b;color:#62a7e5}
.pill-mid{background:#d6a22d30;color:#d9a53b}.pill-high{background:#e16a3630;color:#f38a58}
.pill-extreme{background:#d44e6430;color:#f47d91}
.mini{border:1px solid rgba(135,153,176,.25);border-radius:15px;padding:15px 14px;background:rgba(125,144,166,.06);min-height:108px}
.mini .label{font-size:12px;opacity:.72}.mini .value{font-size:clamp(21px,4vw,28px);font-weight:850;margin:7px 0 3px}.mini .hint{font-size:11px;opacity:.65}
.section{font-weight:800;font-size:19px;margin:19px 0 12px}
.forecast-trend-bar { margin:0 0 10px; container-type:inline-size }
.forecast-trend-bar > span {
    display:block;
    box-sizing:border-box;
    padding:6px clamp(4px,1.4cqi,10px);
    border:1px solid rgba(128,128,128,.55);
    border-radius:4px;
    background:rgba(128,128,128,.09);
    font-size:min(1.125rem,3.8vw);
    font-size:min(1.125rem,4.35cqi);
    line-height:1.4;
    white-space:nowrap;
    overflow-x:auto;
}
@media (max-width:480px) {
    .forecast-trend-bar > span {
        font-size:min(1.125rem,3.6vw);
        font-size:min(1.125rem,4cqi);
    }
}
@media (min-width:700px) and (hover:hover) and (pointer:fine),
       (min-width:600px) and (min-height:600px) and (pointer:coarse) {
    .forecast-trend-bar > span {
        max-width:34rem;
        padding:3px 10px;
        font-size:1rem;
        line-height:1.35;
    }
}
.note{font-size:12px;opacity:.75;line-height:1.6}
@media(max-width:650px), (max-width:950px) and (pointer:coarse){
    [data-testid="stMainBlockContainer"],.block-container{padding:2.3rem 10px 2rem!important}
    .hero{padding:27px clamp(15px,5.6vw,22px) 20px}
    .day-cards{grid-template-columns:1fr}
    .risk{padding:13px}.risk .name{font-size:15px}.mini{padding:12px;min-height:99px}
}

.st-key-bulletin_card {
    container-type: inline-size;
    padding: 16px;
    background: linear-gradient(155deg, #fff0d5 0%, #f6e2bf 45%, #ead1a7 100%);
    border: 1px solid #d5ae70;
    border-radius: 22px;
    box-shadow: 0 10px 26px #3a291a38;
    overflow: hidden;
}
.st-key-bulletin_card .bulletin-title {
    color: #000;
    text-align: center;
    font-weight: 800;
    font-size: clamp(10px, 4.3vw, 24px);
    font-size: min(5cqi, 24px);
    white-space: nowrap;
    line-height: 1.3;
}
/* Clear the Streamlit editor wrappers as well as the native input. */
.st-key-bulletin_card .bulletin-body {
    margin-top: 1.58em;
    color: #000;
    text-align: left;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-size: 16px;
    line-height: 1.58;
}

/* Jour : alerte locale dans le style du tableau Météo Alertes. */
.day-alert-card {
    --alert-border:#ffe019;
    --alert-start:#353219;
    --alert-end:#211e16;
    --alert-heading:#f6f2e9;
    --chip-bg:#ffe019;
    --chip-text:#171608;
    border:1.5px solid var(--alert-border);
    border-radius:17px;
    background:linear-gradient(115deg,var(--alert-start),var(--alert-end));
    padding:13px 15px;
    margin:10px 0 7px; /* 7 px + 3 px des éphémérides = 10 px */
}
.day-alert-card--3 {
    --alert-border:#ff982e;--alert-start:#382718;--alert-end:#251e18;
    --chip-bg:#ff982e;--chip-text:#281707;
}
.day-alert-card--4 {
    --alert-border:#ff5d63;--alert-start:#3b2027;--alert-end:#271b24;
    --chip-bg:#ff777b;--chip-text:#2d1014;
}
.day-alert-heading {
    color:var(--alert-heading);
    font-size:clamp(15px,3.8vw,18px);
    font-weight:800;
    line-height:1.3;
    margin:0 0 9px;
}
.day-alert-chips {display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.day-alert-chip {
    display:inline-flex;align-items:baseline;gap:6px;
    max-width:100%;
    padding:6px 12px;border-radius:999px;
    color:var(--chip-text);background:var(--chip-bg);
    font-size:13px;line-height:1.25;font-weight:800;
    overflow-wrap:anywhere;box-sizing:border-box;
}
.day-alert-chip--1,.day-alert-chip--2 {background:#ffe019;color:#171608}
.day-alert-chip--3 {background:#ff982e;color:#281707}
.day-alert-chip--4 {background:#ff777b;color:#2d1014}
.st-key-day_settings [data-testid="stExpander"] {margin:2px 0 0}
.st-key-day_settings [data-testid="stExpander"] details {
    border:1px solid rgba(135,153,176,.32);border-radius:11px;
}
.st-key-day_settings [data-testid="stExpander"] summary {
    padding:8px 11px;min-height:36px;
}
.st-key-day_settings [data-testid="stExpander"] summary p {
    font-size:13px;font-weight:650;line-height:1.35;
}
.st-key-day_settings [data-testid="stWidgetLabel"] p {font-size:13px}
@media (max-width:650px) {
    .day-alert-card{padding:10px 12px;border-radius:15px}
    .day-alert-heading{margin-bottom:7px}
    .day-alert-chip{padding:6px 10px}
}

.st-key-day_view_controls [data-testid="stHorizontalBlock"] {flex-wrap: nowrap}
.st-key-day_view_controls [data-testid="stColumn"] {min-width: 0; flex-shrink: 1}
.st-key-day_view_controls [data-testid="stColumn"]:last-child {flex: 0 0 max-content}
.st-key-day_view_controls button {white-space: nowrap}
@media (max-width: 520px) {
    .st-key-day_view_controls [data-testid="stHorizontalBlock"] {gap: .5rem}
    .st-key-day_view_controls [data-testid="stColumn"]:first-child {flex: 1 1 0; width: auto}
    .st-key-day_view_controls [data-testid="stColumn"]:last-child {width: auto}
    .st-key-day_view_controls button {padding-inline: .5rem}
}
</style>
'''
LIGHT_THEME_CSS = '''
<style>
[data-testid="stAppViewContainer"] {
    background: #f5f8fc;
    color: #17283e;
    color-scheme: light;
}
[data-testid="stMain"] :is([data-testid="stMarkdownContainer"], [data-testid="stHeading"],
    [data-testid="stWidgetLabel"], [data-testid="stSpinner"], [data-testid="stSlider"],
    [data-testid="stMetricLabel"], [data-testid="stMetricValue"]) {
    color: #17283e;
}
[data-testid="stMain"] :is([data-testid="stMarkdownContainer"], [data-testid="stHeading"],
    [data-testid="stWidgetLabel"], [data-testid="stSpinner"]) > :is(p, h1, h2, h3, h4, ol, ul, blockquote) {
    color: inherit;
}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {
    color: #46576c;
    opacity: 1;
}
[data-testid="stMain"] :is([data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"]) a {
    color: #174e90;
    text-decoration: underline;
}
[data-testid="stMain"] [data-baseweb="tab"] {color: #17283e}
[data-testid="stMain"] [data-baseweb="tab"] p {color: inherit}
[data-testid="stMain"] [data-baseweb="tab"][aria-selected="true"] {color: #a32d43}
[data-testid="stMain"] [data-baseweb="tab-list"] {background: #f5f8fc}
[data-testid="stMain"] :is(.stButton button, .stDownloadButton button, .stLinkButton a,
    [data-testid="stSegmentedControl"] button, [data-baseweb="select"] > div) {
    background: #fff;
    color: #17283e;
    border-color: #8398b0;
}
[data-testid="stMain"] :is(.stButton button, .stDownloadButton button, .stLinkButton a,
    [data-testid="stSegmentedControl"] button, [data-baseweb="select"]) :is(p, svg, input) {
    color: inherit;
}
[data-testid="stMain"] [data-testid="stSegmentedControl"] button:is([aria-checked="true"], [aria-pressed="true"]) {
    background: #dceafe;
    color: #173a68;
    border-color: #4774aa;
}
[data-testid="stMain"] :is(.stButton button, .stDownloadButton button, .stLinkButton a,
    [data-testid="stSegmentedControl"] button):hover {
    color: #173a68;
    border-color: #4774aa;
    background: #e6effc;
}
[data-testid="stMain"] [data-testid="stSlider"] [role="slider"] {
    color: #17283e;
}
[data-testid="stAlert"] {--alert-text: #173f68; --alert-background: #dfedfb}
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) {
    --alert-text: #16533c; --alert-background: #dff3e8;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) {
    --alert-text: #60430b; --alert-background: #fff0cd;
}
[data-testid="stAlert"]:has([data-testid="stAlertContentError"]) {
    --alert-text: #862439; --alert-background: #fbe4e9;
}
[data-testid="stAlert"] [data-baseweb="notification"] {
    color: var(--alert-text);
    background-color: var(--alert-background);
}
[data-testid="stMain"] [data-testid="stAlert"] :is([data-testid="stMarkdownContainer"], p, svg) {
    color: var(--alert-text);
}
[data-testid="stMain"] .risk, [data-testid="stMain"] .mini {
    background: #fff;
    border-color: #b6c4d5;
}
.pill-none{color:#17624b}.pill-low{color:#184e7c}.pill-mid{color:#735211}
.pill-high{color:#8e391b}.pill-extreme{color:#992e48}

/* Réglages et alertes sont également lisibles sur le fond clair. */
.day-alert-card {
    --alert-border:#d0a900;--alert-start:#fff8d7;--alert-end:#fffbee;
    --alert-heading:#332900;
}
.day-alert-card--3 {
    --alert-border:#dd7920;--alert-start:#fff0db;--alert-end:#fff8ed;
    --alert-heading:#64340e;
}
.day-alert-card--4 {
    --alert-border:#d74b58;--alert-start:#fde1e4;--alert-end:#fff3f4;
    --alert-heading:#772230;
}
.st-key-day_settings [data-testid="stExpander"] details {border-color:#b6c4d5;background:#fff}
.st-key-day_settings [data-testid="stExpander"] summary {color:#25384f;background:transparent}
.st-key-day_settings [data-testid="stExpander"] summary :is(p,svg) {color:#25384f}

/* Streamlit's segmented control can render as a button group. */
.st-key-day_view_controls .st-key-horizon :is(button, [role="radio"], [role="checkbox"]),
.st-key-day_view_controls :is([data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is(button, [role="radio"], [role="checkbox"]) {
    color: #17283e !important;
    background: #fff !important;
    border-color: #8398b0 !important;
}
.st-key-day_view_controls :is(.st-key-horizon, [data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is(button, [role="radio"], [role="checkbox"]) :is(p, span) {
    color: inherit !important;
}
.st-key-day_view_controls :is(.st-key-horizon, [data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is([aria-pressed="true"], [aria-checked="true"], [aria-selected="true"],
        [data-testid="stBaseButton-pillsActive"], [data-testid="stBaseButton-segmented_controlActive"]) {
    color: #173a68 !important;
    background: #dceafe !important;
    border-color: #4774aa !important;
}
.st-key-day_view_controls :is(.st-key-horizon, [data-testid="stButtonGroup"], [data-testid="stSegmentedControl"])
    :is(button, [role="radio"], [role="checkbox"]):focus-visible {
    outline: 2px solid #174e90;
    outline-offset: -2px;
}
[data-testid="stMain"] :is([data-testid="stAlertContentWarning"], [data-testid="stAlertContentError"]) {
    color: var(--alert-text, #60430b) !important;
    background-color: var(--alert-background, #fff0cd);
}
[data-testid="stMain"] [data-testid="stAlert"] :is(
    [data-baseweb="notification"], [data-testid="stAlertContainer"], [role="alert"]
) {
    color: var(--alert-text) !important;
    background-color: var(--alert-background) !important;
}
[data-testid="stMain"] [data-testid="stAlert"] :is(p, strong, b, span, svg, a) {
    color: var(--alert-text) !important;
    opacity: 1;
}
</style>
'''

st.set_page_config(page_title='Météo Alertes | Belgique',page_icon='⚠️',layout='wide')

# Streamlit Cloud places these two badges outside the app frame.
component_html(r"""
<script>
(() => {
    try {
        const page = window.top;
        if (page === window.parent ||
            page.location.origin !== "https://meteo-alertes-belgique-h4pxwbhn7tckec6w9f34z5.streamlit.app") {
            return;
        }

        const doc = page.document;
        const id = "meteo-hide-streamlit-badges";
        if (doc.getElementById(id)) return;

        const style = doc.createElement("style");
        style.id = id;
        style.textContent = `
            a[href="https://streamlit.io/cloud"][class*="_viewerBadge_"],
            div[class*="_profilePreview_"]:has(> a[href="https://share.streamlit.io/user/verda7"]) {
                display: none !important;
            }
        `;
        doc.head.appendChild(style);
    } catch (error) {
        if (error.name !== "SecurityError") throw error;
    }
})();
</script>
""", height=0, width=0)

if 'light_background' not in st.session_state:
    st.session_state.light_background = False
st.markdown(CSS + (LIGHT_THEME_CSS if st.session_state.light_background else ''), unsafe_allow_html=True)


def toggle_background():
    st.session_state.light_background = not st.session_state.light_background


def make_public_bulletin(alerts, start, end, locality_label):
    levels = {
        key: max(
            (event['level'] for event in events
             if event['start'] < end and event['end'] > start),
            default=0,
        )
        for key, events in alerts.items()
    }
    air, ground = levels.get('gel', 0), levels.get('gel_sol', 0)
    sentences = []
    if air and air == ground:
        sentences.append(f'un risque de gel {FROST_LEVELS[air].lower()} dans l’air et au sol.')
    elif air or ground:
        frost = [
            f'un risque de gel {FROST_LEVELS[level].lower()} {label}'
            for level, label in ((air, 'dans l’air'), (ground, 'au sol'))
            if level
        ]
        sentences.append(' et '.join(frost) + '.')

    for key, sentence in PUBLIC_RISKS.items():
        if levels.get(key, 0):
            sentences.append(sentence.replace(' également', '') if not sentences else sentence)
    if not sentences:
        return None

    hours = round((end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds() / 3600)
    intro = f'Sur les prochaines {hours} heures, '
    if air or ground:
        intro += 'les modèles indiquent '
    else:
        sentences[0] = sentences[0][0].lower() + sentences[0][1:]

    precaution = 'La prudence est de mise lors des déplacements'
    if levels.get('verglas') and levels.get('brouillard'):
        precaution += ', en particulier là où la visibilité diminue et où la chaussée est humide'
    elif levels.get('brouillard'):
        precaution += ', en particulier là où la visibilité diminue'
    elif levels.get('verglas'):
        precaution += ', en particulier là où la chaussée est humide'

    return '\n'.join([
        '⚠️ BULLETIN D’AVERTISSEMENTS ⚠️',
        '',
        f'📍 {locality_label}',
        '',
        intro + ' '.join(sentences),
        '',
        precaution + '.',
    ])


def number(x):
    if isinstance(x,dict):x=x.get('value')
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (TypeError,ValueError):return None


FORECAST_REFRESH = timedelta(hours=1)
FORECAST_RETRY = timedelta(minutes=5)
FORECAST_MAX_AGE = timedelta(hours=6)
FORECAST_LOG = logging.getLogger(__name__)


class ForecastQuotaExceeded(Exception):
    """Stop the remaining Open-Meteo requests after a quota response."""


@st.cache_resource
def forecast_quota():
    return Lock(), {'resume_at': datetime.min.replace(tzinfo=timezone.utc)}


def quota_resume_at():
    lock, quota = forecast_quota()
    with lock:
        return quota['resume_at']


def pause_forecasts(retry_after):
    now = datetime.now(timezone.utc)
    resume_at = now + FORECAST_RETRY
    if retry_after:
        try:
            if retry_after.isdecimal():
                resume_at = now + timedelta(seconds=int(retry_after))
            else:
                resume_at = parsedate_to_datetime(retry_after)
                if resume_at.tzinfo is None:
                    resume_at = resume_at.replace(tzinfo=timezone.utc)
            resume_at = max(resume_at, now + timedelta(minutes=1))
        except (ValueError, TypeError, OverflowError):
            resume_at = now + FORECAST_RETRY
    lock, quota = forecast_quota()
    with lock:
        quota['resume_at'] = max(quota['resume_at'], resume_at)
    FORECAST_LOG.warning('Open-Meteo HTTP 429. Reprise au plus tôt à %s.', resume_at.isoformat())


@st.cache_resource(max_entries=128)
def forecast_cache(latitude, longitude):
    return Lock(), {'models': {}, 'next_attempt': datetime.min.replace(tzinfo=timezone.utc)}


def open_model(endpoint, model, latitude, longitude, *, temperature_fields_only=False):
    url=f'https://api.open-meteo.com/v1/{endpoint}'
    base={'latitude':latitude,'longitude':longitude,'timezone':'Europe/Brussels','timeformat':'unixtime',
          'forecast_days': 2 if temperature_fields_only else 8,
          'models':model,'wind_speed_unit':'kmh','temperature_unit':'celsius','precipitation_unit':'mm'}
    # Reduce fields progressively: not every model supports every variable.
    groups=[list(PARAMS),[x for x in PARAMS if x not in ('cloud_cover_mid','cloud_cover_high')],
            [x for x in PARAMS if x not in ('visibility','dew_point_2m','cloud_cover_low','cloud_cover_mid','cloud_cover_high')],
            ['temperature_2m','apparent_temperature','sunshine_duration','is_day','relative_humidity_2m','precipitation','rain','snowfall','wind_speed_10m','wind_gusts_10m','weather_code','cloud_cover'],
            ['temperature_2m','precipitation','wind_gusts_10m']]
    if temperature_fields_only:
        groups = [['temperature_2m', 'apparent_temperature'], ['temperature_2m']]
    reasons=[]
    for group in groups:
        if quota_resume_at() > datetime.now(timezone.utc):
            raise ForecastQuotaExceeded
        try:
            response = requests.get(url, params={**base, 'hourly': ','.join(group)}, timeout=10)
        except requests.RequestException as exc:
            raise ValueError(f'Connexion Open-Meteo : {type(exc).__name__}') from exc
        if response.status_code == 429:
            pause_forecasts(response.headers.get('Retry-After'))
            raise ForecastQuotaExceeded
        if response.status_code not in (200, 400):
            raise ValueError(f'Open-Meteo HTTP {response.status_code}')
        try:
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError('Réponse Open-Meteo inattendue')
            if response.status_code!=200 or data.get('error'):
                reasons.append(str(data.get('reason',f'HTTP {response.status_code}'))[:130]);continue
            hourly=data.get('hourly') or {}
            dates=hourly.get('time') or []
            if not dates:reasons.append('Aucune prévision horaire');continue
            timestamps = pd.to_datetime(dates, unit='s', utc=True, errors='coerce').tz_convert(TZ)
            df=pd.DataFrame({'time':timestamps})
            for api,field in PARAMS.items():
                values=hourly.get(api)
                df[field]=pd.to_numeric(pd.Series(values),errors='coerce') if isinstance(values,list) and len(values)==len(dates) else float('nan')
            frame = df.dropna(subset=['time']).sort_values('time').reset_index(drop=True)
            if frame['temp'].notna().any():
                return frame
            reasons.append('Aucune température horaire exploitable')
        except (ValueError, TypeError) as exc:
            raise ValueError('Réponse Open-Meteo illisible') from exc
    raise ValueError(' / '.join(dict.fromkeys(reasons))[:260])



def locality_forecasts(latitude, longitude, reference_hour):
    lock, cache = forecast_cache(latitude, longitude)
    with lock:
        now = datetime.now(timezone.utc)
        models = cache['models']
        due = max(cache['next_attempt'], quota_resume_at())
        if now >= due:
            sources = [(name, endpoint, model, False) for name, (endpoint, model) in MODELS.items()]
            sources.append(('ALADIN', 'forecast', 'chmi_aladin_central_europe_2km', True))
            for name, endpoint, model, temperature_only in sources:
                previous = models.get(name)
                if previous is not None and now - previous[1] < FORECAST_REFRESH:
                    continue
                try:
                    frame = open_model(endpoint, model, latitude, longitude,
                                       temperature_fields_only=temperature_only)
                except ForecastQuotaExceeded:
                    break
                except ValueError as exc:
                    FORECAST_LOG.warning('Prévisions Open-Meteo indisponibles pour %s : %s', model, exc)
                else:
                    models[name] = (frame, datetime.now(timezone.utc))
            cache['next_attempt'] = datetime.now(timezone.utc) + FORECAST_RETRY

        now = datetime.now(timezone.utc)
        usable = {
            name: (frame, received_at)
            for name, (frame, received_at) in models.items()
            if now - received_at < FORECAST_MAX_AGE
            and (frame.loc[frame['temp'].notna(), 'time'] >= reference_hour).any()
        }
        fresh = {
            name: frame for name, (frame, received_at) in usable.items()
            if now - received_at < FORECAST_REFRESH
        }
        display = dict(fresh)
        if not any(name in fresh for name in WEEKLY_MODELS):
            display.update({name: frame for name, (frame, _) in usable.items()})
        saved_at = [
            received_at for name, (_, received_at) in usable.items()
            if name in display and name not in fresh and name in WEEKLY_MODELS
        ]
        due = min(
            (received_at + FORECAST_REFRESH for name, (_, received_at) in usable.items() if name in fresh),
            default=cache['next_attempt'],
        )
        expected_count = len(MODELS) + 1
        if len(fresh) < expected_count:
            due = min(due, cache['next_attempt'])
        # Refresh the display at expiry even if the quota prevents a network request.
        if saved_at:
            due = min(max(due, quota_resume_at()), min(saved_at) + FORECAST_MAX_AGE)
        else:
            due = max(due, quota_resume_at())
        return fresh, display, min(saved_at, default=None), due

def subset(df,start,end):
    return df.loc[(df.time>=start)&(df.time<end)].copy().reset_index(drop=True)


def series(df,key):
    if key not in df:return pd.Series(dtype=float)
    return pd.to_numeric(df[key],errors='coerce').dropna()


def aggregate(datasets, key, op, hours):
    """Calcule une valeur par modèle, en ignorant les données manquantes."""
    vals = []
    for name, df in datasets.items():
        s = series(df, key)
        if s.empty:
            continue
        if op == 'min':
            value = s.min()
        elif op == 'max':
            value = s.max()
        elif op == 'sum':
            if len(s) != hours:
                continue
            value = s.clip(lower=0).sum()
        else:
            raise ValueError(f'Opération non reconnue : {op}')
        value = number(value)
        if value is not None:
            vals.append((name, value))
    return vals


def choose_aggregate(datasets, key, op, method, hours):
    vals = aggregate(datasets, key, op, hours)
    if not vals:
        return None, 0
    values = [value for _, value in vals]
    if method == 'Prudente':
        result = min(values) if op == 'min' else max(values)
    else:
        result = sum(values) / len(values)
    return float(result), len(values)


def event_from_frame(df):
    """Hourly heuristic levels. No claims of observed ice/visibility when unmeasured."""
    x=df.copy()
    for col in PARAMS.values():
        if col not in x:x[col]=float('nan')
    temp=pd.to_numeric(x.temp,errors='coerce')
    rain=pd.to_numeric(x.rain,errors='coerce')
    snow=pd.to_numeric(x.snow,errors='coerce')
    gust=pd.to_numeric(x.gust,errors='coerce')
    rh=pd.to_numeric(x.rh,errors='coerce')
    codes=pd.to_numeric(x.code,errors='coerce')
    result = {key: pd.Series(0, index=x.index, dtype=int) for key, _, _ in EVENTS if key != 'pluie'}
    for key, temperatures in [('gel', temp), ('gel_sol', pd.to_numeric(x.ground, errors='coerce'))]:
        result[key] = pd.Series(0, index=x.index, dtype=int)
        for level, threshold in enumerate((0, -5, -10, -15), start=1):
            result[key] = result[key].mask(temperatures <= threshold, level)
    # Proxy: low air temp + moisture/precipitation; not a measurement of road ice.
    wet=(rain.fillna(0)>0.05) | (rh>=92)
    result['verglas']=pd.Series(0,index=x.index,dtype=int).mask((temp<=1)&wet,1).mask((temp<=0)&wet,2).mask((temp<=-2)&(rain.fillna(0)>0.05),3).mask(codes.isin([56,57,66,67]),3)
    result['neige']=pd.Series(0,index=x.index,dtype=int).mask(snow>0,1).mask(snow>=0.5,2).mask(snow>=2,3).mask(snow>=5,4)
    result['vent'] = (pd.Series(0, index=x.index, dtype=int)
                      .mask(gust >= 70, 2)
                      .mask(gust >= 90, 3)
                      .mask(gust >= 110, 4))
    result['orage']=pd.Series(0,index=x.index,dtype=int).mask(codes.isin([95,96,97,99]),2).mask(codes.isin([96,97,99]),3)
    return result


def segments(df,level_series):
    active=[]
    for i,v in enumerate(level_series):
        if int(v)>0:active.append(i)
    if not active:return []
    groups=[[active[0]]]
    for i in active[1:]:
        dt=(df.time.iloc[i]-df.time.iloc[groups[-1][-1]]).total_seconds()
        if i==groups[-1][-1]+1 and dt<=5400:groups[-1].append(i)
        else:groups.append([i])
    out=[]
    for g in groups:
        levels = [int(level_series.iloc[i]) for i in g]
        peak = max(levels)
        best = g[levels.index(peak)]
        out.append({'start':df.time.iloc[g[0]],'end':df.time.iloc[g[-1]]+pd.Timedelta(hours=1),
                    'peak_time':df.time.iloc[best],'level':peak,'varies':min(levels)<peak})
    return out


def heavy_rain_input(frame):
    liquid = frame['liquid'] + frame['showers']
    total_without_snow = frame['rain'].where(frame['snow'].eq(0))
    return liquid.where(liquid.notna(), total_without_snow).clip(lower=0)


def heavy_rain_levels(frame):
    # Cumuls liquides sur des heures consécutives et documentées.
    hourly = heavy_rain_input(frame).set_axis(pd.DatetimeIndex(frame.time)).asfreq('h')
    accumulations = [hourly, hourly.rolling(6, min_periods=6).sum(), hourly.rolling(24, min_periods=24).sum()]
    levels = pd.Series(0, index=hourly.index, dtype=int)
    for level, thresholds in enumerate(RAIN_THRESHOLDS, 1):
        checks = [data.gt(limit) if level == 3 else data.ge(limit)
                  for data, limit in zip(accumulations, thresholds)]
        exceeds = pd.concat(checks, axis=1)
        levels = levels.mask(exceeds.any(axis=1), level)
    return levels.reindex(frame.time).set_axis(frame.index)


def local_fog_levels(datasets):
    candidates = {}
    votes = pd.DatetimeIndex([])
    one_hour = pd.Timedelta(hours=1)
    for model, frame in datasets.items():
        visibility = frame['visibility']
        measured = visibility.ge(0) & visibility.lt(300)
        explicit_fog = frame['code'].isin([45, 48])
        dry = frame['rain'].fillna(0).le(0.1) & frame['snow'].fillna(0).le(0.1)
        evidence = (measured & (dry | explicit_fog)) | (visibility.isna() & explicit_fog)
        levels = fog_levels(frame).where(evidence, 0)
        times = pd.DatetimeIndex(frame['time'])
        measured_hours = times[measured & evidence].unique()
        persistent = times.isin(measured_hours) & (
            times.isin(measured_hours + one_hour) | times.isin(measured_hours - one_hour)
        )
        candidates[model] = (levels, times, persistent)
        signal_times = times[levels.gt(0)].unique()
        votes = votes.append(signal_times) if len(votes) else signal_times

    agreement = votes[votes.duplicated()].unique()
    return {
        model: levels.where(levels.ge(2) | persistent | times.isin(agreement), 0)
        for model, (levels, times, persistent) in candidates.items()
    }


def analyze(datasets, rain_datasets):
    events={k:[] for k,_,_ in EVENTS}
    fog_by_model = local_fog_levels(datasets)
    for model,df in datasets.items():
        lv=event_from_frame(df)
        lv['brouillard'] = fog_by_model[model]
        for key, levels in lv.items():
            for item in segments(df, levels):
                events[key].append({'model': model, **item})
    for model, frame in rain_datasets.items():
        # Open-Meteo horodate les cumuls à la fin de chaque heure.
        intervals = frame.assign(time=frame.time - pd.Timedelta(hours=1))
        for item in segments(intervals, heavy_rain_levels(frame)):
            events['pluie'].append({'model': model, **item})
    return events


def level_name(key, level):
    return (FROST_LEVELS if key in FROST_KEYS else LEVELS)[level]


def badge(key, level):
    label = level_name(key, level)
    klass = ['none', 'low', 'mid', 'high', 'extreme'][level]
    color_class = f'day-alert-chip--{level}' if key == 'vent' and level else f'pill-{klass}'
    return f'<span class="pill {color_class}">{label}</span>'


def short_time(t):return pd.Timestamp(t).strftime('%d/%m %Hh')


def card(key,emoji,title,items,available):
    if not items:
        label='Données insuffisantes' if not available else 'Aucun signal détecté'
        st.markdown(f'<div class="risk"><div class="top"><span class="name">{emoji} {title}</span>{badge(key, 0)}</div><div class="desc">{label} sur la période sélectionnée.</div></div>',unsafe_allow_html=True)
        return
    peak=max(items,key=lambda v:v['level'])
    displayed_peak = peak
    if key == 'brouillard':
        displayed_peak = min(
            (item for item in items if item['level'] == peak['level'] and item['varies']),
            key=lambda item: item['peak_time'],
            default=None,
        )
    peak_markup = (
        f" &nbsp;·&nbsp; Pic : <b>{short_time(displayed_peak['peak_time'])}</b>"
        if displayed_peak is not None else ''
    )
    start=min(i['start'] for i in items);end=max(i['end'] for i in items)
    names=sorted(set(i['model'] for i in items))
    desc={'gel':'Température de l’air à 2 m. ' + FROST_CRITERIA,
          'gel_sol':'Température de surface du sol. ' + FROST_CRITERIA,
          'verglas':'Risque indicatif de surfaces glissantes ; pas une prévision directe de température de chaussée.',
          'neige':'Chutes de neige prévues par au moins un modèle.',
          'vent':'Rafales prévues par au moins un modèle. Jaune dès 70 km/h, orange dès 90 km/h et rouge dès 110 km/h.',
          'pluie':'Seuil local atteint à partir de 20 mm en 1 h ou 6 h, ou 25 mm en 24 h.',
          'orage':'Signal orageux basé sur les codes météo disponibles ; pas une analyse CAPE/CIN.',
          'brouillard':'Vigilance fondée sur la visibilité prévue ou un code de brouillard confirmé par plusieurs modèles.'}[key]
    st.markdown(f'''<div class="risk"><div class="top"><span class="name">{emoji} {title}</span>{badge(key, peak['level'])}</div>
    <div class="times">🕒 Début : <b>{short_time(start)}</b>{peak_markup} &nbsp;·&nbsp; Fin : <b>{short_time(end)}</b></div>
    <div class="desc">{html.escape(desc)}<br>Modèles signalant le risque : {html.escape(', '.join(names))}.</div></div>''',unsafe_allow_html=True)


def mini(label,value,hint):
    st.markdown(f'<div class="mini"><div class="label">{html.escape(label)}</div><div class="value">{html.escape(value)}</div><div class="hint">{html.escape(hint)}</div></div>',unsafe_allow_html=True)


def locality_suggestions(query):
    query = query.strip()
    if len(query) < 2 or len(query) > 100:
        return []
    try:
        return [
            (' · '.join(filter(None, (place.name, place.municipality, place.province))), place)
            for place in search_localities(query)
        ]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        st.warning('Recherche de localités temporairement indisponible.')
        return []


hero = st.empty()
(
    day_tab, forecast_tab, summary_tab, graphs_tab, live_tab, radar_tab,
    public_tab, snow_tab, vigilance_tab, irm_tab,
) = st.tabs(
    ['🏠 Jour', 'Prévisions', '🗓️ Résumé 7j', '📈 Graphiques',
     'En direct', 'Radar pluie', 'Avertissements', 'Neige', 'Vigilance locale', 'Alertes IRM']
)

day_content = day_tab.empty()
day_alerts = day_tab.container()
day_ephemerides = day_tab.empty()
day_controls = day_tab.container()
with day_controls:
    with st.container(key='day_settings'):
        with st.expander('Réglages météo · Localité, période et fond', expanded=False):
            locality = st_searchbox(
                locality_suggestions, label='Localité en Belgique',
                placeholder='Ex. Namur ou 5000', debounce=350, edit_after_submit='option',
                default_options=[('Frasnes-lez-Gosselies · Hainaut', DEFAULT_LOCALITY)],
                key='locality_autocomplete',
            ) or DEFAULT_LOCALITY
            with st.container(key='day_view_controls'):
                horizon_column, background_column = st.columns([3, 1], vertical_alignment='bottom')
                with horizon_column:
                    horizon = st.segmented_control(
                        'Période de vigilance et des avertissements', ['24 heures', '48 heures'], default='24 heures', key='horizon',
                        format_func=lambda value: value.replace('heures', 'h'),
                    )
                with background_column:
                    st.button(
                        'Fond sombre' if st.session_state.light_background else 'Fond clair',
                        key='background_toggle', on_click=toggle_background,
                    )
latitude, longitude = locality.latitude, locality.longitude

now = pd.Timestamp.now(tz=TZ)
start = now.tz_convert('UTC').floor('h').tz_convert(TZ)
hours = 24 if horizon == '24 heures' else 48
end = start + pd.Timedelta(hours=hours)
with st.spinner('Analyse des prévisions en cours…'):
    current_models, display_models, saved_forecast_at, next_forecast_attempt = locality_forecasts(
        latitude, longitude, start,
    )
all_datasets = {name: current_models[name] for name in MODELS if name in current_models}

def show_forecast_status():
    if saved_forecast_at is not None:
        local_time = saved_forecast_at.astimezone(TZ)
        st.info(f'Prévisions conservées après une interruption. Plus ancienne récupération le {local_time:%d/%m à %H:%M}.')
    elif not any(name in display_models for name in WEEKLY_MODELS):
        st.info('Prévisions temporairement indisponibles. L’application réessaie automatiquement.')


def use_nearby_sky(observation, conditions):
    # Overcast at a neighbouring station may be a different cloud field.
    if observation and observation[0] == 3:
        cloud = conditions.get('cloud', float('nan'))
        if cloud < 70 or (pd.isna(cloud) and conditions.get('code') in (0, 1, 2)):
            return None
    return observation


def render_live_hero(current_time):
    current_hour = current_time.tz_convert('UTC').floor('h').tz_convert(TZ)
    hour_index = pd.DatetimeIndex([current_hour])
    next_hour = current_hour + pd.Timedelta(hours=1)
    sky_hour = current_hour
    sky = ensemble([all_datasets[name] for name in CONDITION_MODELS if name in all_datasets],
                   pd.DatetimeIndex([current_hour, next_hour]))
    conditions = sky.loc[sky_hour]
    has_sky_data = pd.notna(conditions.get('code')) or pd.notna(conditions.get('cloud'))
    if not has_sky_data:
        sky_hour = next_hour
        conditions = sky.loc[sky_hour]
    reports = belgian_reports()
    is_reves_area = locality.name.casefold() in {'rèves', 'frasnes-lez-gosselies', 'les bons villers'}
    sunrise, sunset = daylight_times(latitude, longitude, current_time)
    sky_sunrise, sky_sunset = daylight_times(*REVES_COORDINATES, current_time) if is_reves_area else (sunrise, sunset)
    sky_night = not sky_sunrise <= current_time < sky_sunset

    def best_sky(observation):
        if observation and observation[0] is not None and observation[0] > 3:
            return observation
        if is_reves_area and not sky_night:
            webcam_sky = reves_webcam_sky(current_time)
            if webcam_sky is not None:
                return webcam_sky
        satellite = satellite_sky(latitude, longitude, current_time, night=sky_night)
        if sky_night:
            return reves_night_sky(satellite, observation) if is_reves_area else satellite or observation
        selected = satellite or use_nearby_sky(observation, conditions)
        cloud = conditions.get('cloud', float('nan'))
        if pd.notna(cloud):
            code, label = day_cloud_condition(cloud)
            if satellite:
                if satellite[0] >= 2 or code < 2:
                    return satellite
            elif not observation or observation[0] not in (0, 1, 2, 3):
                return selected
            return code, label, 'Estimation des modèles locaux'
        if selected and selected[0] in (0, 1):
            if cloud >= 70:
                label = 'Couvert' if cloud >= 90 else 'Très nuageux'
                return 3, label, 'Estimation des modèles locaux'
            if cloud >= 40 or (pd.isna(cloud) and conditions.get('code') in (2, 3)):
                return 2, 'Partiellement nuageux', 'Estimation des modèles locaux'
            if satellite and observation and observation[0] in (2, 3):
                return 2, 'Partiellement nuageux', 'Satellite et observation voisine'
        return selected

    reves_observation = None
    if is_reves_area:
        reves_observation = nearby_observation(
            [report for report in reports if report.get('icaoId') == 'EBCI'],
            *REVES_COORDINATES, current_time, include_distance=False,
            max_age_minutes=45 if sky_night else 75,
        )
        reves_observation = best_sky(reves_observation)
        reves_sky = reves_banner_sky(reves_observation, current_time, sky_hour, conditions)
        observation = None
    else:
        reves_sky = None
        observation = best_sky(nearby_observation(reports, latitude, longitude, current_time))
    reading = reves_reading() if is_reves_area else None
    measured = None
    if reading and pd.Timedelta(minutes=-2) <= current_time - reading[0] <= pd.Timedelta(minutes=30):
        measured_at, temp, feel, feel_source, humidity = reading
        if feel is None:
            feel, _ = charleroi_feel(reports, temp, humidity, measured_at, current_time)
        measured = measured_at, temp, feel, feel_source, ''
    if not measured:
        measured = closest_temperature(network_readings(), reports, latitude, longitude, current_time)

    if measured:
        measured_at, temp, feel, feel_source, station = measured
        heading = f'Relevé du {measured_at.tz_convert(TZ):%d/%m à %H:%M}'
        if station:
            heading = f'{station} · {heading}'
        if feel is None:
            estimated = ensemble([all_datasets[name] for name in OPENING_MODELS if name in all_datasets],
                                 hour_index).iloc[0]
            feel = estimated.get('feel', float('nan'))
            if pd.notna(feel):
                feel_source = 'Estimation locale des modèles'
        values = {'temp': temp, 'feel': feel, 'feel_source': feel_source}
    else:
        heading = f'Estimation locale · {current_hour:%d/%m à %H:%M}'
        values = ensemble([all_datasets[name] for name in OPENING_MODELS if name in all_datasets],
                          hour_index).iloc[0]
    render_forecast_hero(st, locality.name, heading, values, conditions, observation, sky_hour,
                         reves_sky=reves_sky, night=not sunrise <= current_time < sunset,
                         background=sky_background(current_time, sunrise, sunset),
                         rain_totals=reves_rain_totals(current_time.tz_convert('UTC').floor('10min'))
                         if is_reves_area else None)

first_day = now.normalize()
days = pd.date_range(first_day, periods=7, freq='D')
week_index = pd.date_range(first_day, first_day + pd.DateOffset(days=7), freq='h')
weekly_frames = [display_models[name] for name in WEEKLY_MODELS if name in display_models]
week = ensemble(weekly_frames, week_index)
day_options = {}
day_parameters = signature(render_day).parameters
if 'period_models' in day_parameters or 'night_models' in day_parameters:
    arome = display_models.get('AROME France HD')
    aladin = display_models.get('ALADIN')
    model_frames = tuple(frame.set_index('time')[['temp', 'feel']]
                         for frame in (arome, aladin) if frame is not None)
    if 'period_models' in day_parameters:
        day_options['period_models'] = model_frames
    else:
        day_options['night_models'] = tuple(frame['temp'] for frame in model_frames)
_, forecast_fog = confirmed_fog_hours(weekly_frames, start)
datasets = {}
rain_datasets = {}
for name in VIGILANCE_MODELS:
    if name not in all_datasets:
        continue
    frame = all_datasets[name]
    rain_window = frame.loc[(frame.time > start) & (frame.time <= end)].copy()
    if not rain_window.empty:
        rain_datasets[name] = rain_window
    window = subset(frame, start, end)
    if window['temp'].notna().any():
        datasets[name] = window
mode = 'Prudente'
alerts = analyze(datasets, rain_datasets)
peaks = {key: max((item['level'] for item in alerts[key]), default=0) for key, _, _ in EVENTS}
max_level = max(peaks.values(), default=0)
@st.fragment(run_every=60)
def render_live_day():
    current_time = pd.Timestamp.now(tz=TZ)
    if current_time.normalize() != first_day or current_time >= next_forecast_attempt:
        st.rerun()
    with hero.container():
        render_live_hero(current_time)
    with day_content.container():
        show_forecast_status()
        render_day(week, current_time, latitude, longitude, weekly_frames, **day_options)
    with day_ephemerides.container():
        try:
            st.markdown(
                ephemerides_markup(latitude, longitude, current_time, st.session_state.light_background),
                unsafe_allow_html=True,
            )
        except (ValueError, OSError):
            st.caption('Éphémérides temporairement indisponibles.')


render_live_day()

def day_alert_markup(peaks):
    """Présentation des risques locaux, indépendamment du moteur de détection."""
    active = [
        ('Pluie' if key == 'pluie' else label, level_name(key, peaks[key]).lower(), peaks[key])
        for key, _, label in sorted(EVENTS, key=lambda event: -peaks.get(event[0], 0))
        if peaks.get(key, 0)
    ]
    if not active:
        return ''
    max_severity = max(severity for _, _, severity in active)
    title = 'Risque à surveiller' if len(active) == 1 else 'Risques à surveiller'
    chips = ''.join(
        f'<span class="day-alert-chip day-alert-chip--{severity}" '
        f'aria-label="{html.escape(label + " : " + level, quote=True)}">'
        f'{html.escape(label)}</span>'
        for label, level, severity in active
    )
    role = 'alert' if max_severity >= 3 else 'status'
    return (
        f'<div class="day-alert-card day-alert-card--{max_severity}" role="{role}">'
        f'<div class="day-alert-heading">{title}</div>'
        f'<div class="day-alert-chips">{chips}</div></div>'
    )


with day_alerts:
    if max_level:
        st.markdown(day_alert_markup(peaks), unsafe_allow_html=True)
    elif datasets:
        st.success('✅ Aucun signal de danger détecté dans les paramètres actuellement disponibles.')
    else:
        st.info('Données insuffisantes pour évaluer la vigilance locale.')

@st.fragment(run_every=60)
def render_live_media():
    minute = int(pd.Timestamp.now(tz=TZ).timestamp()) // 60
    st.subheader('Températures mesurées en Belgique')
    zoom = st.select_slider('Zoom de la carte', options=[100, 125, 150, 200, 250, 300],
                            value=100, format_func=lambda value: f'{value} %', key='temperature_zoom')
    map_class = 'temperature-map is-fit' if zoom == 100 else 'temperature-map'
    st.markdown(
        f'<div class="{map_class}" tabindex="0" role="region" aria-label="Carte des températures">'
        f'<img src="{TEMPERATURE_MAP}?minute={minute}" alt="Températures mesurées en Belgique" '
        f'loading="lazy" style="width:{zoom}%"></div>',
        unsafe_allow_html=True,
    )
    st.subheader('Webcam de Rèves')
    st.markdown(
        f'<img src="{REVES_WEBCAM}?minute={minute}" alt="Webcam de Rèves" loading="lazy" '
        'style="display:block;width:100%;max-width:900px;height:auto;margin:auto">',
        unsafe_allow_html=True,
    )
    st.caption('[Carte des températures](https://meteo-be.net/en/map-temperatures-in-belgium) · '
               '[Webcam de Rèves](https://reves.meteo-be.net/) · Meteo-BE.net / BMCB')


with live_tab:
    render_live_media()

def remove_temperature_frame(forecast_text: str) -> str:
    """Retirer le cadre de la rubrique Températures, sans toucher aux cumuls ni à la tendance."""
    pattern = re.compile(
        r'(<div\b[^>]*>\s*•\s*<u>\s*Températures\s*</u>\s*</div\s*>\s*)'
        r'<div\b(?P<attrs>[^>]*)>(?=\s*<ul\b)',
        flags=re.IGNORECASE | re.DOTALL,
    )
    def replace(match):
        if not re.search(r'\bborder\s*:', match['attrs'], flags=re.IGNORECASE):
            return match.group(0)
        return match.group(1) + '<div style="margin:0 0 10px">'
    return pattern.sub(replace, forecast_text, count=1)


@st.cache_resource
def _synoptic_touch_frontend() -> str:
    """Préparer la visionneuse autonome, servie dans un vrai composant Streamlit."""
    from tempfile import mkdtemp

    directory = Path(mkdtemp(prefix='meteo_reves_photos_'))
    directory.joinpath('index.html').write_text(r'''
<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>Carte synoptique — visionneuse tactile</title>
<style>
*{box-sizing:border-box}
html,body{width:100%;margin:0;padding:0;overflow:hidden;background:transparent}
#map{position:relative;width:100%;aspect-ratio:16/9;overflow:hidden;border-radius:9px;background:#081a31;
  touch-action:none;overscroll-behavior:contain;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;cursor:zoom-in}
#map.zoomed{cursor:grab}
#map.dragging{cursor:grabbing}
#map:focus-visible{outline:2px solid #5597de;outline-offset:-2px}
#map canvas{display:block;position:absolute;inset:0;width:100%;height:100%;touch-action:none;
  user-select:none;-webkit-user-select:none;-webkit-touch-callout:none}
#map img{display:block;position:absolute;top:0;left:0;max-width:none;touch-action:none;user-select:none;
  -webkit-user-select:none;-webkit-user-drag:none;-webkit-touch-callout:none}
#map [hidden]{display:none!important}
#map img:not([src]){visibility:hidden}
html.snow-gallery,html.snow-gallery body{overflow:visible}
html.snow-gallery #map:not(.zoomed){touch-action:pan-y;overscroll-behavior:auto}
html.snow-gallery #map:not(.zoomed) canvas,
html.snow-gallery #map:not(.zoomed) img{touch-action:auto}
</style>
</head>
<body>
<div id="map" role="region" tabindex="0" aria-label="Carte synoptique. Écartez deux doigts pour zoomer, rapprochez-les pour dézoomer, ou touchez deux fois. Déplacez la carte avec un doigt.">
  <canvas id="surface" role="img" aria-label="Carte synoptique européenne à 12h00"></canvas>
  <img id="image" alt="" aria-hidden="true" hidden draggable="false">
</div>
<script>
(function(){
"use strict";
var view=document.getElementById("map"), image=document.getElementById("image"), surface=document.getElementById("surface");
var allowPageScroll=false;
var ctx=surface.getContext("2d",{alpha:false}), drawPending=false;
// In the unlikely event that Canvas is unavailable, the original image is laid out
// at the actual zoomed dimensions (never magnified using a CSS transform).
if(!ctx){surface.hidden=true;image.hidden=false;image.removeAttribute("aria-hidden");image.alt="Carte synoptique européenne à 12h00";}
var scale=1, offsetX=0, offsetY=0, baseW=0, baseH=0, mapRatio=16/9;
var activeTouches=[], touchMode=null, touchTap=null, lastTap=null, lastTouchAt=-Infinity;
var mouseDrag=null, safariGesture=null, currentImage=null, lastHeight=-1;
var MAX=30;
function clamp(v,min,max){return Math.max(min,Math.min(max,v));}
function post(type,data){
  if(window.parent!==window)window.parent.postMessage(Object.assign({isStreamlitMessage:true,type:type},data),"*");
}
function setFrameHeight(){
  var h=Math.ceil(view.getBoundingClientRect().height);
  if(h>0&&h!==lastHeight){lastHeight=h;post("streamlit:setFrameHeight",{height:h});}
}
function paintViewport(){
  drawPending=false;
  var w=view.clientWidth,h=view.clientHeight;
  if(!w||!h||!baseW||!baseH)return;
  var dw=baseW*scale,dh=baseH*scale;
  var left=(w-dw)/2+offsetX,top=(h-dh)/2+offsetY;
  if(!ctx){
    image.style.left=left+"px";image.style.top=top+"px";
    image.style.width=dw+"px";image.style.height=dh+"px";
    return;
  }
  // Physical screen pixels, with a conservative 4096-pixel backing-store limit
  // for WebKit. Only the visible area is allocated, even at maximum zoom.
  var ratio=Math.min(Math.max(1,window.devicePixelRatio||1),4096/w,4096/h);
  var bw=Math.max(1,Math.round(w*ratio)),bh=Math.max(1,Math.round(h*ratio));
  if(surface.width!==bw)surface.width=bw;
  if(surface.height!==bh)surface.height=bh;
  ctx.setTransform(bw/w,0,0,bh/h,0,0);
  ctx.fillStyle="#081a31";ctx.fillRect(0,0,w,h);
  if(!image.complete||!image.naturalWidth||!image.naturalHeight)return;
  // Crop directly from the decoded original PNG, never from a reduced preview.
  var x0=Math.max(0,left),y0=Math.max(0,top),x1=Math.min(w,left+dw),y1=Math.min(h,top+dh);
  if(x1<=x0||y1<=y0)return;
  var iw=image.naturalWidth,ih=image.naturalHeight;
  var sx=clamp((x0-left)*iw/dw,0,iw),sy=clamp((y0-top)*ih/dh,0,ih);
  var sw=clamp((x1-x0)*iw/dw,0,iw-sx),sh=clamp((y1-y0)*ih/dh,0,ih-sy);
  if(sw<=0||sh<=0)return;
  ctx.imageSmoothingEnabled=true;
  // High-quality reduction but a restrained linear interpolation for enlarged
  // pixels, preserving the legibility of the source map's small text/lines.
  ctx.imageSmoothingQuality=(bw/w*(x1-x0)>sw||bh/h*(y1-y0)>sh)?"low":"high";
  ctx.drawImage(image,sx,sy,sw,sh,x0,y0,x1-x0,y1-y0);
}
function draw(){
  var w=view.clientWidth,h=view.clientHeight;
  var limitX=Math.max(0,(baseW*scale-w)/2),limitY=Math.max(0,(baseH*scale-h)/2);
  offsetX=clamp(offsetX,-limitX,limitX);offsetY=clamp(offsetY,-limitY,limitY);
  view.classList.toggle("zoomed",scale>1.001);
  // Coalesce multiple touch events into a single native-resolution redraw.
  if(!drawPending){drawPending=true;window.requestAnimationFrame(paintViewport);}
}
function measure(){
  var w=view.clientWidth,h=view.clientHeight;
  if(!w||!h)return;
  var prev=baseW;
  baseW=Math.min(w,h*mapRatio);baseH=baseW/mapRatio;
  if(prev>0){offsetX*=baseW/prev;offsetY*=baseW/prev;}
  draw();setFrameHeight();
}
function reset(){scale=1;offsetX=offsetY=0;draw();}
function zoomTo(value,point){
  var next=clamp(value,1,MAX),k=next/scale;
  var px=point.x-view.clientWidth/2,py=point.y-view.clientHeight/2;
  offsetX=px-(px-offsetX)*k;offsetY=py-(py-offsetY)*k;scale=next;
  if(scale<=1.001){scale=1;offsetX=offsetY=0;}
  draw();
}
function point(t){
  var r=view.getBoundingClientRect();return {x:t.clientX-r.left,y:t.clientY-r.top};
}
function midpoint(a,b){return {x:(a.x+b.x)/2,y:(a.y+b.y)/2};}
function distance(a,b){return Math.hypot(a.x-b.x,a.y-b.y);}
function touches(e){return Array.prototype.map.call(e.touches, function(t){return {id:t.identifier,p:point(t)};});}
function configureGesture(){
  if(activeTouches.length>=2){
    var a=activeTouches[0].p,b=activeTouches[1].p;
    touchMode={type:"pinch",dist:Math.max(1,distance(a,b)),mid:midpoint(a,b),scale:scale,x:offsetX,y:offsetY};
    touchTap=null;lastTap=null;
  }else if(activeTouches.length===1){touchMode={type:"pan",last:activeTouches[0].p};}
  else touchMode=null;
}
function onTap(p){
  var now=Date.now();
  if(lastTap&&now-lastTap.time<=360&&distance(lastTap.p,p)<=35){
    lastTap=null;zoomTo(scale>1.01?1:2.5,p);
  }else lastTap={time:now,p:p};
}
function prevent(e){if(e.cancelable)e.preventDefault();}
function touchStart(e){
  lastTouchAt=Date.now();
  activeTouches=touches(e);
  if(!allowPageScroll||scale>1||activeTouches.length>=2)prevent(e);
  if(activeTouches.length===1)touchTap={id:activeTouches[0].id,p:activeTouches[0].p,time:Date.now()};
  else touchTap=null;
  configureGesture();
}
function touchMove(e){
  lastTouchAt=Date.now();
  activeTouches=touches(e);
  if(!allowPageScroll||scale>1||activeTouches.length>=2)prevent(e);
  if(touchTap&&activeTouches.length===1&&distance(touchTap.p,activeTouches[0].p)>9){touchTap=null;lastTap=null;}
  if(activeTouches.length>=2){
    if(!touchMode||touchMode.type!=="pinch")configureGesture();
    var a=activeTouches[0].p,b=activeTouches[1].p,mid=midpoint(a,b);
    var next=clamp(touchMode.scale*distance(a,b)/touchMode.dist,1,MAX),k=next/touchMode.scale;
    var cx=view.clientWidth/2,cy=view.clientHeight/2;
    offsetX=(mid.x-cx)-(touchMode.mid.x-cx-touchMode.x)*k;
    offsetY=(mid.y-cy)-(touchMode.mid.y-cy-touchMode.y)*k;scale=next;
    if(scale<=1.001){scale=1;offsetX=offsetY=0;}
    draw();
  }else if(activeTouches.length===1){
    if(!touchMode||touchMode.type!=="pan")configureGesture();
    var p=activeTouches[0].p;
    if(scale>1){offsetX+=p.x-touchMode.last.x;offsetY+=p.y-touchMode.last.y;draw();}
    touchMode.last=p;
  }
}
function touchEnd(e){
  lastTouchAt=Date.now();
  if(!allowPageScroll||scale>1||activeTouches.length>=2)prevent(e);
  var ended=Array.prototype.map.call(e.changedTouches,function(t){return {id:t.identifier,p:point(t)};});
  activeTouches=touches(e);
  if(!activeTouches.length&&touchTap&&e.type!=="touchcancel"){
    var t=ended.find(function(v){return v.id===touchTap.id;});
    if(t&&Date.now()-touchTap.time<450&&distance(t.p,touchTap.p)<=9)onTap(t.p);
  }
  touchTap=null;
  if(e.type==="touchcancel")lastTap=null;
  configureGesture();
}
// Les événements Touch natifs sont utilisés sur iOS/iPadOS, sans capture Pointer.
view.addEventListener("touchstart",touchStart,{passive:false});
view.addEventListener("touchmove",touchMove,{passive:false});
view.addEventListener("touchend",touchEnd,{passive:false});
view.addEventListener("touchcancel",touchEnd,{passive:false});
// Gestes WebKit sur les trackpads Apple. Éviter le double traitement d'un pincement Touch.
view.addEventListener("gesturestart",function(e){
  prevent(e);
  if(!activeTouches.length&&Date.now()-lastTouchAt>700)safariGesture={scale:scale,p:point(e)};
},{passive:false});
view.addEventListener("gesturechange",function(e){
  prevent(e);
  if(safariGesture&&!activeTouches.length&&Date.now()-lastTouchAt>700&&Number.isFinite(e.scale))
    zoomTo(safariGesture.scale*e.scale,safariGesture.p);
},{passive:false});
view.addEventListener("gestureend",function(e){prevent(e);safariGesture=null;},{passive:false});
// Souris/trackpad, sans événements souris synthétisés après les gestes tactiles.
view.addEventListener("pointerdown",function(e){
  if(e.pointerType==="touch"||e.button!==0||Date.now()-lastTouchAt<700)return;
  mouseDrag={id:e.pointerId,p:point(e)};
  if(scale>1)view.classList.add("dragging");
  try{view.setPointerCapture(e.pointerId);}catch(err){}
});
view.addEventListener("pointermove",function(e){
  if(!mouseDrag||mouseDrag.id!==e.pointerId)return;
  var p=point(e);if(scale>1){offsetX+=p.x-mouseDrag.p.x;offsetY+=p.y-mouseDrag.p.y;draw();}
  mouseDrag.p=p;
});
function endMouse(e){if(mouseDrag&&mouseDrag.id===e.pointerId){mouseDrag=null;view.classList.remove("dragging");}}
view.addEventListener("pointerup",endMouse);view.addEventListener("pointercancel",endMouse);view.addEventListener("lostpointercapture",endMouse);
view.addEventListener("dblclick",function(e){if(Date.now()-lastTouchAt>700)zoomTo(scale>1.01?1:2.5,point(e));});
view.addEventListener("wheel",function(e){
  if(e.ctrlKey||e.metaKey||(!allowPageScroll&&scale>1)){prevent(e);zoomTo(scale*Math.exp(-e.deltaY*.008),point(e));}
},{passive:false});
view.addEventListener("keydown",function(e){
  var middle={x:view.clientWidth/2,y:view.clientHeight/2};
  if(e.key==="+"||e.key==="="){prevent(e);zoomTo(scale+.25,middle);}
  else if(e.key==="-"){prevent(e);zoomTo(scale-.25,middle);}
  else if(e.key==="0"||e.key==="Escape"){prevent(e);reset();}
  else if(scale>1&&["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].indexOf(e.key)>=0){
    prevent(e);if(e.key==="ArrowLeft")offsetX+=40;if(e.key==="ArrowRight")offsetX-=40;
    if(e.key==="ArrowUp")offsetY+=40;if(e.key==="ArrowDown")offsetY-=40;draw();
  }
});
view.addEventListener("contextmenu",function(e){prevent(e);});
image.addEventListener("load",function(){
  if(image.naturalWidth&&image.naturalHeight){
    mapRatio=image.naturalWidth/image.naturalHeight;
    view.style.aspectRatio=image.naturalWidth+" / "+image.naturalHeight;
  }
  measure();
});
window.addEventListener("resize",measure);
if("ResizeObserver" in window)new ResizeObserver(measure).observe(view);
window.addEventListener("message",function(e){
  if(e.source!==window.parent||!e.data||e.data.type!=="streamlit:render")return;
  var args=e.data.args||{}, data=args.image;
  if(typeof data!=="string"||!data.length)return;
  allowPageScroll=args.allow_page_scroll===true;
  document.documentElement.classList.toggle("snow-gallery",allowPageScroll);
  if(typeof args.label==="string"&&args.label){
    surface.setAttribute("aria-label",args.label);
    if(!ctx)image.alt=args.label;
    view.setAttribute("aria-label",args.label+". Écartez deux doigts pour zoomer ou touchez deux fois.");
  }
  // Le serveur fournit exclusivement les octets PNG de la carte validée.
  if(args.map_id!==currentImage){
    currentImage=args.map_id;scale=1;offsetX=offsetY=0;touchMode=null;activeTouches=[];touchTap=null;lastTap=null;
    image.src="data:image/png;base64,"+data;
  }
  measure();
});
post("streamlit:componentReady",{apiVersion:1});
setFrameHeight();
})();
</script>
</body>
</html>
''', encoding='utf-8')
    return str(directory)


def render_synoptic_zoom(
    image_bytes: bytes, *, key: str = 'meteo_reves_synoptic_photos_viewer',
    label: str | None = None, allow_page_scroll: bool = False,
) -> None:
    """Zoom tactile indépendant du bulletin, sans barre de commandes."""
    import base64
    import hashlib
    from streamlit.components.v1 import declare_component

    viewer = declare_component('meteo_reves_synoptic_photos', path=_synoptic_touch_frontend())
    viewer(
        image=base64.b64encode(image_bytes).decode('ascii'),
        map_id=hashlib.sha256(image_bytes).hexdigest(),
        label=label,
        allow_page_scroll=allow_page_scroll,
        key=key,
        default=None,
    )


def render_snow_maps(directory: Path) -> None:
    charts = []
    for chart in directory.glob('Neige_*.png'):
        match = re.fullmatch(r'Neige_(\d{4}-\d{2}-\d{2})_(\d{2})h(\d{2})\.png', chart.name)
        if match is None or not chart.is_file():
            continue
        try:
            valid_at = datetime.fromisoformat(f'{match[1]}T{match[2]}:{match[3]}')
        except ValueError:
            continue
        charts.append((valid_at, chart))

    st.subheader('Estimation de la hauteur de neige au sol')
    if not charts:
        st.info('Aucune carte disponible.')

    for valid_at, chart in sorted(charts):
        label = f'{valid_at:%d/%m/%Y à %H h %M}'
        st.markdown(f'**{label}**')
        render_synoptic_zoom(
            chart.read_bytes(), key=f'snow_zoom_{chart.stem}', label=label,
            allow_page_scroll=True,
        )


def style_forecast_trend_bars(forecast_text: str) -> str:
    """Appliquer la présentation commune aux lignes Min. / Max. / Rafales du bulletin."""
    pattern = re.compile(
        r'<div\b[^>]*>\s*<span\b[^>]*>'
        r'(?P<metrics>\s*Min\.[^<]*<strong>[^<]+</strong>\s*\|\s*'
        r'Max\.[^<]*<strong>[^<]+</strong>\s*\|\s*'
        r'Rafales)(?:\s+max\.)?(?P<gust>[^<]*<strong>[^<]+</strong>\s*)'
        r'</span>\s*</div>',
        flags=re.IGNORECASE,
    )
    return pattern.sub(
        r'<div class="forecast-trend-bar"><span>\g<metrics> max.\g<gust></span></div>',
        forecast_text,
    )


def render_public_forecast(forecast_text: str) -> None:
    """Insérer uniquement la carte validée de midi correspondant au bulletin du jour."""
    forecast_text = remove_temperature_frame(forecast_text)
    root = '<div class="public-weather-bulletin">'
    if not forecast_text.startswith(root):
        if forecast_text:
            escaped_forecast = html.escape(forecast_text).replace('\n', '&#10;')
            st.markdown(
                '<div style="white-space: pre-wrap; overflow-wrap: anywhere;">'
                f'{escaped_forecast}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.info('Aucun bulletin publié pour le moment.')
        return

    forecast_text = style_forecast_trend_bars(forecast_text)

    # Les bulletins mis en forme sont datés et le titre peut être sur une autre ligne.
    # Ne jamais afficher une carte ancienne ou une carte du jour avec le bulletin d'hier.
    today = datetime.now(BELGIAN_TIME).date()
    weekdays = ('LUNDI', 'MARDI', 'MERCREDI', 'JEUDI', 'VENDREDI', 'SAMEDI', 'DIMANCHE')
    months = ('JANVIER', 'FÉVRIER', 'MARS', 'AVRIL', 'MAI', 'JUIN',
              'JUILLET', 'AOÛT', 'SEPTEMBRE', 'OCTOBRE', 'NOVEMBRE', 'DÉCEMBRE')
    header = re.match(r'\s*<div\b[^>]*>(.*?)</div\s*>', forecast_text[len(root):],
                      flags=re.IGNORECASE | re.DOTALL)
    header_text = ' '.join(html.unescape(re.sub(r'<[^>]+>', '', header[1])).split()).upper() if header else ''
    valid_titles = {
        f'{weekdays[today.weekday()]} {day} {months[today.month - 1]}{year}'
        for day in {str(today.day), f'{today.day:02d}'}
        for year in ('', f' {today.year}')
    }
    if header_text not in valid_titles:
        st.html(forecast_text)
        return

    # La carte PNG doit être déposée à la racine du dépôt (ou dans cartes_synoptiques).
    # Échéance commune des modèles : 12h00 UTC, soit 13h00 CET / 14h00 CEST.
    chart_time = datetime(today.year, today.month, today.day, 12, tzinfo=timezone.utc).astimezone(BELGIAN_TIME)
    name = f'Carte_Meteo_Reves_{chart_time:%Y-%m-%d_%Hh%M}.png'
    directory = Path(__file__).resolve().parent
    chart = next((p for p in (directory / name, directory / 'cartes_synoptiques' / name)
                  if p.is_file()), None)

    # Insérer la carte entre les deux rubriques, sans altérer leur HTML ni leur mise en page.
    heading = re.search(
        r'<div\b[^>]*>\s*•\s*<u>\s*Prévisions pour aujourd[’\x27]hui\s*</u>\s*</div\s*>',
        forecast_text, flags=re.IGNORECASE | re.DOTALL,
    )
    if chart is None or heading is None or 'Situation générale' not in forecast_text[:heading.start()]:
        st.html(forecast_text)
        return

    try:
        from io import BytesIO
        from PIL import Image
        image_bytes = chart.read_bytes()
        with Image.open(BytesIO(image_bytes)) as img:
            if img.format != 'PNG' or img.width < 300 or img.height < 150:
                raise ValueError('Carte synoptique non valide')
            img.verify()
    except (OSError, ValueError):
        st.html(forecast_text)
        return

    st.html(forecast_text[:heading.start()].rstrip() + '</div>')
    render_synoptic_zoom(image_bytes)
    st.html(root + forecast_text[heading.start():])


with forecast_tab:
    try:
        forecast_text = Path(__file__).with_name('previsions.txt').read_text(encoding='utf-8-sig').strip()
    except (OSError, UnicodeError):
        forecast_text = ''
    render_public_forecast(forecast_text)

with summary_tab:
    show_forecast_status()
    render_summary(week, days, latitude, longitude, forecast_fog)

with graphs_tab:
    show_forecast_status()
    render_charts(week.iloc[:-1], days)

with radar_tab:
    coordinates = f'{latitude:.4f},{longitude:.4f}'
    radar_query = urlencode({
        'wrx': coordinates, 'wry': coordinates, 'wrm': 7,
        'lang': 'fr', 'language': 'fr', 'timeZone': 'Europe/Brussels',
    }, safe=',')
    iframe(f'https://radar.wo-cloud.com/desktop/wr/interactive?{radar_query}', height=650)

with snow_tab:
    render_snow_maps(Path(__file__).with_name('cartes_neige'))

with vigilance_tab:
    st.markdown('<div class="section">Vue d’ensemble</div>',unsafe_allow_html=True)
    min_temp, n_min_temp = choose_aggregate(datasets, 'temp', 'min', mode, hours)
    max_temp, n_max_temp = choose_aggregate(datasets, 'temp', 'max', mode, hours)
    gust, n_gust = choose_aggregate(datasets, 'gust', 'max', mode, hours)
    rain, n_rain = choose_aggregate(datasets, 'rain', 'sum', mode, hours)
    max_snow, n_snow = choose_aggregate(datasets, 'snow', 'sum', mode, hours)
    c1, c2 = st.columns(2)
    with c1:
        mini('🌡️ Température minimale', f'{min_temp:.1f} °C' if min_temp is not None else '—',
             f'{n_min_temp} modèle(s)')
    with c2:
        mini('🌡️ Température maximale', f'{max_temp:.1f} °C' if max_temp is not None else '—',
             f'{n_max_temp} modèle(s)')
    c3, c4 = st.columns(2)
    with c3:
        mini('💨 Rafales maximales', f'{gust:.0f} km/h' if gust is not None else '—', f'{n_gust} modèle(s)')
    with c4:
        mini('🌧️ Cumul de précipitations', f'{rain:.1f} mm' if rain is not None else '—', f'{n_rain} modèle(s)')
    c5, _ = st.columns(2)
    with c5:
        mini('🌨️ Cumul neige (indicatif)', f'{max_snow:.1f} cm' if max_snow is not None else '—',
             f'{n_snow} modèle(s)')
    with st.expander('Comprendre la vigilance locale'):
        st.markdown(
            f'L’analyse couvre les **{hours} prochaines heures** à partir de {start:%H h %M}, heure belge, '
            'pour la localité sélectionnée. Le minimum et le maximum correspondent aux températures '
            'les plus basse et haute prévues par les modèles actifs. Les cumuls retiennent les modèles '
            'qui couvrent toute la période.'
        )
        st.markdown(
            'Les cartes de risque indiquent la plage pendant laquelle au moins un modèle signale le phénomène '
            'et l’heure du signal le plus marqué. Pour le brouillard, un signal faible doit être confirmé '
            'par deux modèles à la même heure ou par deux heures consécutives de visibilité prévue sous 300 m. '
            'Une visibilité prévue sous 200 m peut déclencher une vigilance dès la première heure. '
            'Les avis officiels de l’IRM sont disponibles dans l’onglet **Alertes IRM**.'
        )

    st.markdown('<div class="section">Avertissements prioritaires</div>',unsafe_allow_html=True)
    ordered=sorted(EVENTS,key=lambda item:max((i['level'] for i in alerts[item[0]]),default=0),reverse=True)
    for key,emoji,title in ordered:
        available={'gel':'temp','gel_sol':'ground','verglas':'temp','neige':'snow','vent':'gust','pluie':'rain','orage':'code','brouillard':'visibility'}[key]
        has_data=any(not series(df,available).empty for df in datasets.values())
        if key == 'pluie':
            has_data = any(not heavy_rain_input(df).dropna().empty for df in rain_datasets.values())
        if key=='brouillard':
            has_data = has_data or any(not series(df, 'code').empty for df in datasets.values())
        card(key,emoji,title,alerts[key],has_data)

with irm_tab:
    st.markdown('[Consulter les avertissements officiels de l’IRM](https://www.meteo.be/fr/meteo/avertissements)')
    st.caption(f'Source · IRM via MeteoAlarm · niveau maximal sur la période sélectionnée ({hours} h)')
    try:
        feed = official_feed()
        warnings_by_zone = {zone: current_warnings(entries, now, end, TZ) for zone, entries in feed.items()}
    except (requests.RequestException, ParseError, ValueError):
        warnings_by_zone = None
        st.warning('Le flux officiel est temporairement indisponible. Consulte le site de l’IRM.')
    overview = []
    for zone in ZONES.values():
        if warnings_by_zone is None:
            indicator = '⚪ Indisponible'
        else:
            color = max((warning['Code'] for warning in warnings_by_zone[zone]),
                        key=IRM_COLORS.index, default='Vert')
            indicator = f'{COLOR_INDICATORS[color]} {color}'
        overview.append({'Zone': zone, 'Vigilance': indicator})
    st.dataframe(pd.DataFrame(overview), hide_index=True, use_container_width=True, height=390)
    zones = list(ZONES.values())
    if st.session_state.get('irm_locality') != locality:
        st.session_state.irm_locality = locality
        st.session_state.irm_selection_revision = st.session_state.get('irm_selection_revision', 0) + 1
    default_zone = zones.index(locality.irm_zone) if locality.irm_zone in zones else None
    zone = st.selectbox('Zone à consulter', zones, index=default_zone,
                        key=f'irm_zone_{st.session_state.irm_selection_revision}')
    if warnings_by_zone is not None and zone is not None:
        warnings = warnings_by_zone[zone]
        if warnings:
            details = pd.DataFrame(warnings)
            details['Code'] = details['Code'].map(lambda color: f'{COLOR_INDICATORS[color]} {color}')
            st.dataframe(details, hide_index=True, use_container_width=True)
        else:
            st.info(f'{zone} · Aucun avertissement signalé sur la période.')

with public_tab:
    st.subheader('Bulletin d’avertissements')
    public_text = make_public_bulletin(alerts, start, end, locality.name)
    if not any(not frame.empty for frame in datasets.values()):
        st.info('Données insuffisantes pour préparer le bulletin.')
    elif public_text is None:
        st.info('Aucun risque détecté sur la période avec les données disponibles.')
    else:
        title, rest = public_text.split('\n\n', 1)
        place, body = rest.split('\n\n', 1)
        with st.container(key='bulletin_card'):
            st.markdown(
                f'<div class="bulletin-title">{html.escape(title)}</div>'
                f'<div class="bulletin-body">{html.escape(place)}<br><br>{html.escape(body)}</div>',
                unsafe_allow_html=True,
            )


st.markdown('<div class="note" style="text-align:center;margin-top:30px;padding-top:17px;border-top:1px solid #8b9aad33">Données météo : Open-Meteo. Modèles selon disponibilité.<br>© 2026 David Vergucht — Tous droits réservés.<br>Outil indicatif : ne remplace pas les avertissements officiels de l’IRM.</div>',unsafe_allow_html=True)



