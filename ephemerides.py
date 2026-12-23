"""Éphémérides locales : image recalculée selon la date et la localité belge."""
from __future__ import annotations

import base64
import html
import math
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont
from solar_display import daylight_times

BELGIUM = ZoneInfo('Europe/Brussels')
ASSETS = Path(__file__).with_name('ephemerides_assets')
WIDTH, HEIGHT = 1080, 206


def local_day(day: date):
    return datetime.combine(day, time(12), tzinfo=BELGIUM)


def rounded_time(value):
    return (value + timedelta(seconds=30)).strftime('%Hh%M')


def duration_text(total_seconds):
    minutes = round(total_seconds / 60)
    return f'{minutes // 60}h{minutes % 60:02d}'


def difference_text(seconds):
    if seconds == 0:
        return '0 s'
    sign = '+' if seconds > 0 else '−'
    minute, second = divmod(abs(seconds), 60)
    if minute == 0:
        return f'{sign}{second} s'
    if second == 0:
        return f'{sign}{minute} min'
    return f'{sign}{minute} min {second:02d} s'


def calculate_ephemerides(latitude: float, longitude: float, day: date):
    rise, set_ = daylight_times(latitude, longitude, local_day(day))
    prev_rise, prev_set = daylight_times(latitude, longitude, local_day(day - timedelta(days=1)))
    length = (set_ - rise).total_seconds()
    delta = round(length - (prev_set - prev_rise).total_seconds())
    return rounded_time(rise), rounded_time(set_), duration_text(length), delta


@lru_cache(maxsize=32)
def load_font(size, bold=False):
    return ImageFont.truetype(str(ASSETS / ('Inter_Bold.ttf' if bold else 'Inter_Regular.ttf')), size=size)


def sun_icon(draw, x, y, color, accent, down=False):
    """Demi-soleil au-dessus de l'horizon, flèche montante ou descendante."""
    r = 15
    cy = y + 6
    draw.arc((x-r, cy-r, x+r, cy+r), 180, 360, fill=color, width=4)
    draw.line((x-25, cy, x+25, cy), fill=color, width=4)
    for angle in (215, 270, 325):
        a = math.radians(angle)
        draw.line((x+19*math.cos(a), cy+19*math.sin(a),
                   x+24*math.cos(a), cy+24*math.sin(a)), fill=color, width=3)
    # Sens visible, indépendamment de la couleur.
    arrow_x = x+34
    draw.line((arrow_x, y-15, arrow_x, y+5), fill=accent, width=3)
    if down:
        draw.line((arrow_x-6, y-1, arrow_x, y+5, arrow_x+6, y-1), fill=accent, width=3)
    else:
        draw.line((arrow_x-6, y-9, arrow_x, y-15, arrow_x+6, y-9), fill=accent, width=3)


def delta_icon(draw, x, y, color, sign):
    if sign == 0:
        draw.line((x-15,y-4,x+15,y-4), fill=color, width=4)
        draw.line((x-15,y+6,x+15,y+6), fill=color, width=4)
        return
    top,bottom=y-17,y+14
    draw.line((x,bottom,x,top), fill=color, width=4)
    yy, tail = (top, top+11) if sign > 0 else (bottom, bottom-11)
    draw.line((x-10,tail,x,yy,x+10,tail), fill=color, width=4)


@lru_cache(maxsize=256)
def ephemerides_image(latitude: float, longitude: float, day: date, light: bool=False, width: int=WIDTH):
    rise, set_, length, delta = calculate_ephemerides(latitude, longitude, day)
    change = difference_text(delta)
    change_label = 'Gain depuis hier' if delta > 0 else 'Perte depuis hier' if delta < 0 else 'Durée stable'
    # Les couleurs du mode sombre reprennent le bandeau météo de l'application.
    if light:
        start, end = (244,249,255), (222,235,248)
        border, divider = '#c1d0e3', '#c6d3e2'
        main, secondary = '#142647', '#435976'
        sunrise_color, sunset_color = '#ad6800', '#b94f10'
        change_color = '#087355' if delta>0 else '#ae3d3f' if delta<0 else '#435976'
    else:
        start, end = (23,44,82), (8,19,40)
        border, divider = '#3a5378', '#385072'
        main, secondary = '#f6f8ff', '#bdcee5'
        sunrise_color, sunset_color = '#ffcb63', '#ff9d65'
        change_color = '#79e0b0' if delta>0 else '#ffaaa0' if delta<0 else '#bdcee5'
    image=Image.new('RGBA',(width,HEIGHT),(0,0,0,0))
    gradient=Image.new('RGB',(width,HEIGHT))
    grd=ImageDraw.Draw(gradient)
    for y in range(HEIGHT):
        t=y/(HEIGHT-1)
        rgb=tuple(round(a+(b-a)*t) for a,b in zip(start,end))
        grd.line((0,y,width,y),fill=rgb)
    mask=Image.new('L',(width,HEIGHT),0)
    ImageDraw.Draw(mask).rounded_rectangle((1,1,width-2,HEIGHT-2),radius=21,fill=255)
    image.paste(gradient,(0,0),mask)
    draw=ImageDraw.Draw(image)
    draw.rounded_rectangle((1,1,width-2,HEIGHT-2),radius=21,outline=border,width=2)
    draw.text((34,30),'Éphémérides',font=load_font(33,True),fill=main,anchor='lm')
    draw.text((width-34,30),f'Durée du jour : {length}',font=load_font(30),fill=secondary,anchor='rm')
    draw.line((33,61,width-33,61),fill=divider,width=2)
    for x in (width/3, 2*width/3):
        draw.line((x,78,x,185),fill=divider,width=2)
    # Trois informations directement comparables, même largeur et même alignement.
    cols=((width/6,'Lever',rise,sunrise_color),(width/2,'Coucher',set_,sunset_color),
          (5*width/6,change_label,change,change_color))
    for idx,(center,label,value,color) in enumerate(cols):
        label_font=load_font(31,True)
        icon_width=56 if idx<2 else 32
        label_width=draw.textlength(label,font=label_font)
        left=center-(icon_width+13+label_width)/2
        if idx<2:
            sun_icon(draw,left+21,91,color,color,down=(idx==1))
        else:
            delta_icon(draw,left+16,91,color,delta)
        draw.text((left+icon_width+13,91),label,font=label_font,fill=secondary,anchor='lm')
        size=57 if idx<2 else 53
        while draw.textlength(value,font=load_font(size,True))>width/3-52 and size>34:
            size-=1
        draw.text((center,151),value,font=load_font(size,True),fill=main if idx<2 else color,anchor='mm')
    buffer=BytesIO()
    image.save(buffer,format='PNG',optimize=True)
    aria=(f'Éphémérides du {day:%d/%m/%Y}. Lever du soleil : {rise}. '
          f'Coucher du soleil : {set_}. Durée du jour : {length}. '
          f'Variation depuis hier : {change}.')
    return buffer.getvalue(), aria


def ephemerides_markup(latitude: float, longitude: float, when, light: bool=False):
    # La date est déterminée dans le fuseau belge, même lors d'un changement d'heure.
    day = when.astimezone(BELGIUM).date()
    latitude, longitude, light = float(latitude), float(longitude), bool(light)
    png, caption = ephemerides_image(latitude, longitude, day, light)
    data = base64.b64encode(png).decode('ascii')
    # Chaque format est dessiné à sa vraie largeur (sans étirement du texte).
    # Les écrans larges gardent une hauteur d'environ 100 px au maximum.
    sources = []
    for breakpoint, width in ((1080, 2320), (960, 2160), (840, 1920), (720, 1680), (600, 1440)):
        wide_png, _ = ephemerides_image(latitude, longitude, day, light, width)
        wide_data = base64.b64encode(wide_png).decode('ascii')
        sources.append(f'<source media="(min-width: {breakpoint}px)" srcset="data:image/png;base64,{wide_data}">')
    return (
        '<style>.day-ephemerides-picture{display:block;width:100%;margin:3px auto 4px}'
        '@media(max-width:599px){.day-ephemerides-picture{max-width:535px}}'
        '</style>'
        '<picture class="day-ephemerides-picture">'
        + ''.join(sources)
        + f'<img src="data:image/png;base64,{data}" alt="{html.escape(caption, quote=True)}" '
        'style="display:block;width:100%;height:auto;margin:0"></picture>'
    )
