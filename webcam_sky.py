"""Signal de ciel bleu dans le champ de la webcam météo de Rèves."""

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from io import BytesIO

import requests
import streamlit as st
from PIL import Image, ImageOps

REVES_WEBCAM = 'https://cams.meteo-be.net/reves/default/_latest.jpg'
MAX_FRAME_AGE = timedelta(minutes=10)


def blue_sky_fraction(image):
    # Deux zones au-dessus des arbres, des toits et des incrustations de la webcam.
    regions = ((.10, .09, .55, .20), (.62, .08, .90, .48))
    blue_pixels = total_pixels = 0
    for left, top, right, bottom in regions:
        area = image.crop((
            round(left * image.width), round(top * image.height),
            round(right * image.width), round(bottom * image.height),
        )).convert('RGB')
        area.thumbnail((160, 120))
        pixels = area.getdata()
        blue_pixels += sum(b >= 65 and b - r >= 18 and g - r >= 7 and b - g >= 5
                           for r, g, b in pixels)
        total_pixels += area.width * area.height
    return blue_pixels / total_pixels if total_pixels else 0


@st.cache_data(ttl=60, show_spinner=False)
def latest_reves_sky(url):
    try:
        response = requests.get(url, timeout=(3, 4))
        response.raise_for_status()
        modified = response.headers.get('Last-Modified')
        if not modified:
            return None
        captured_at = parsedate_to_datetime(modified).astimezone(timezone.utc)
        now = datetime.now(timezone.utc)
        if not timedelta(0) <= now - captured_at <= MAX_FRAME_AGE:
            return None
        with Image.open(BytesIO(response.content), formats=['JPEG']) as raw:
            image = ImageOps.exif_transpose(raw)
            if image.width < 160 or image.height < 90:
                return None
            return captured_at, blue_sky_fraction(image)
    except (requests.RequestException, OSError, ValueError, OverflowError, Image.DecompressionBombError):
        return None


def reves_webcam_sky(now):
    minute = int(now.timestamp()) // 60
    frame = latest_reves_sky(f'{REVES_WEBCAM}?minute={minute}')
    if frame is None:
        return None
    captured_at, fraction = frame
    if not timedelta(0) <= now - captured_at <= MAX_FRAME_AGE:
        return None
    if fraction >= .90:
        return 0, 'Ensoleillé', 'Webcam de Rèves'
    if fraction >= .45:
        return 2, 'Partiellement nuageux', 'Webcam de Rèves'
    return None
