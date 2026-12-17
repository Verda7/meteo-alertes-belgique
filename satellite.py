"""Couverture nuageuse locale à partir du masque MSG d’EUMETSAT."""

from datetime import datetime, timedelta
from io import BytesIO
from math import cos, radians
from xml.etree import ElementTree

import requests
import streamlit as st
from PIL import Image

from weekly import day_cloud_condition

WMS = 'https://view.eumetsat.int/geoserver/wms'
LAYER = 'msg_fes:clm'
MAX_IMAGE_AGE = timedelta(minutes=20)
MAX_NIGHT_IMAGE_AGE = timedelta(minutes=30)
# Palette de la légende WMS, valeurs approchées pour tolérer le rééchantillonnage.
CLEAR_COLORS = ((0, 192, 0), (0, 0, 255))
CLOUD_COLOR = (255, 255, 255)


@st.cache_data(ttl=60, show_spinner=False)
def latest_cloud_image():
    try:
        response = requests.get(WMS, params={'service': 'WMS', 'version': '1.3.0',
                                             'request': 'GetCapabilities', 'namespace': 'msg_fes'}, timeout=6)
        response.raise_for_status()
        for layer in ElementTree.fromstring(response.content).findall('.//{*}Layer'):
            if layer.findtext('{*}Name') != LAYER:
                continue
            dimension = layer.find("{*}Dimension[@name='time']")
            if dimension is not None:
                timestamp = datetime.fromisoformat(dimension.attrib['default'].replace('Z', '+00:00'))
                return timestamp if timestamp.tzinfo is not None else None
    except (requests.RequestException, ElementTree.ParseError, KeyError, ValueError):
        return None
    return None


def cloud_fraction(image):
    clear = cloudy = 0
    for red, green, blue, alpha in image.convert('RGBA').getdata():
        if alpha < 240:
            continue
        rgb = (red, green, blue)
        if all(abs(a - b) <= 75 for a, b in zip(rgb, CLOUD_COLOR)):
            cloudy += 1
        elif any(all(abs(a - b) <= 75 for a, b in zip(rgb, color)) for color in CLEAR_COLORS):
            clear += 1
    valid = clear + cloudy
    if valid < image.width * image.height * .75:
        return None
    return cloudy / valid


def local_cloud_coverage(image):
    # Le centre couvre environ 7 km de côté dans la fenêtre satellite de 14 km.
    margin = 8
    center = image.crop((margin, margin, image.width - margin, image.height - margin))
    fraction = cloud_fraction(center)
    return cloud_fraction(image) if fraction is None else fraction


@st.cache_data(ttl=300, max_entries=256, show_spinner=False)
def local_cloud_fraction(latitude, longitude, timestamp):
    # Un carré d’environ 14 km de côté centré sur la localité.
    lat_radius = .063
    lon_radius = lat_radius / cos(radians(latitude))
    bounds = (longitude - lon_radius, latitude - lat_radius,
              longitude + lon_radius, latitude + lat_radius)
    try:
        response = requests.get(WMS, params={
            'service': 'WMS', 'version': '1.1.1', 'request': 'GetMap',
            'layers': LAYER, 'styles': '', 'srs': 'EPSG:4326',
            'bbox': ','.join(f'{value:.6f}' for value in bounds),
            'width': 33, 'height': 33, 'format': 'image/png', 'transparent': 'true',
            'time': timestamp.isoformat().replace('+00:00', 'Z'),
        }, timeout=6)
        response.raise_for_status()
        with Image.open(BytesIO(response.content), formats=['PNG']) as image:
            if image.size == (33, 33):
                return local_cloud_coverage(image)
    except (requests.RequestException, OSError, Image.DecompressionBombError):
        return None
    return None


def satellite_sky(latitude, longitude, now, *, night):
    timestamp = latest_cloud_image()
    max_age = MAX_NIGHT_IMAGE_AGE if night else MAX_IMAGE_AGE
    if timestamp is None or not timedelta(0) <= now - timestamp <= max_age:
        return None
    fraction = local_cloud_fraction(latitude, longitude, timestamp)
    if fraction is None:
        return None
    if not night:
        code, description = day_cloud_condition(fraction * 100)
        return code, description, 'Satellite EUMETSAT'
    code, description = day_cloud_condition(fraction * 100)
    if code == 0:
        description = 'Ciel serein'
    source = f'Satellite EUMETSAT · {timestamp.astimezone(now.tzinfo):%H:%M}'
    return code, description, source


def reves_night_sky(satellite, observation):
    """Croise le masque de Rèves avec un relevé récent de l’aéroport de Charleroi."""
    if not observation or observation[0] is None:
        return satellite or observation

    observed_code, observed_description, observed_source = observation
    observed_at = observed_source.rsplit(' · ', 1)[-1]
    if not satellite:
        return observed_code, observed_description, f'Observation à Charleroi · {observed_at}'

    code, description, source = satellite
    if observed_code == code and (code != 3 or description == 'Couvert'):
        return code, description, f'{source} · Accord avec Charleroi à {observed_at}'
    if abs(observed_code - code) >= 2:
        airport_sky = observed_description or ('ciel dégagé', 'peu nuageux', 'nuages présents', 'couvert')[observed_code]
        return code, description, f'{source} · Charleroi à {observed_at} ({airport_sky})'
    return satellite
