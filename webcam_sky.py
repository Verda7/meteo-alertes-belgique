"""Signal de ciel bleu dans le champ de la webcam météo de Rèves."""

from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from io import BytesIO

import requests
import streamlit as st
from PIL import Image, ImageOps

from weekly import day_cloud_condition

REVES_WEBCAM = 'https://cams.meteo-be.net/reves/default/_latest.jpg'
MAX_FRAME_AGE = timedelta(minutes=10)


def blue_sky_fraction(image):
    # Inclure la bande de ciel à droite près de l'horizon où passent les nuages bas.
    # Les rectangles évitent les arbres, les toits et les incrustations.
    regions = ((.10, .09, .55, .20), (.62, .08, .90, .48), (.64, .48, .94, .64))
    blue_pixels = cloud_pixels = total_pixels = 0
    for left, top, right, bottom in regions:
        area = image.crop((
            round(left * image.width), round(top * image.height),
            round(right * image.width), round(bottom * image.height),
        )).convert('RGB')
        area.thumbnail((160, 120))
        for red, green, blue in area.getdata():
            if blue >= 65 and blue - red >= 18 and green - red >= 7 and blue - green >= 5:
                blue_pixels += 1
            elif min(red, green, blue) >= 60 and max(red, green, blue) - min(red, green, blue) <= 35:
                cloud_pixels += 1
        total_pixels += area.width * area.height
    sky_pixels = blue_pixels + cloud_pixels
    if not sky_pixels or sky_pixels < .85 * total_pixels:
        return None
    return blue_pixels / sky_pixels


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
    if fraction is None:
        return None
    code, label = day_cloud_condition(100 * (1 - fraction))
    return code, label, 'Webcam de Rèves'
