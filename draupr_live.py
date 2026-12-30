"""Draupr material studio and standalone render session for IngeTrazo.

The Material Studio lives inside IngeTrazo and uses the Draupr Material
Library look and flow: the Scene Editor with Surface / Maps / Mapping /
Advanced pages, and the Material Library with search, category picker,
TILES / LIST view, preview balls, Poly Haven and AmbientCG search and Apply.

It edits the project's named materials with IngeTrazo's undoable history
commands.  The standalone Draupr window only renders: it follows the model,
camera and lights, and reads the materials from ``materials.json`` written
beside ``scene.glb`` in the session folder.
"""

import hashlib
import json
import math
import os
import re
import shutil
import uuid
import zipfile
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import (QEvent, QPoint, QProcess, QRect, QRectF, QSize, QStandardPaths,
                            QTemporaryDir, QTimer, QUrl, Qt, Signal)
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QImage,
                           QPainter, QPainterPath, QPen)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QColorDialog, QDialog, QFileDialog, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)


# ---------------------------------------------------------------------------
# Draupr design tokens (same palette as shell_design.hpp)
# ---------------------------------------------------------------------------

C_BG = (9, 12, 18)
C_SURFACE = (16, 21, 30)
C_SURFACE_ALT = (22, 28, 39)
C_SURFACE_HOVER = (29, 37, 51)
C_BORDER = (42, 52, 67)
C_BORDER_SOFT = (33, 42, 55)
C_TEXT = (242, 245, 250)
C_MUTED = (192, 201, 214)
C_DIM = (155, 168, 188)
C_AMBER = (255, 153, 0)
C_AMBER_HOVER = (255, 170, 26)
C_AMBER_BRIGHT = (255, 229, 181)
C_GREEN = (55, 202, 135)

# Version of the published Draupr Render extension.
__version__ = "1.5"
# The standalone viewer (draupr_shell_app.exe) is Windows only. It ships in
# the release ZIP, not in this extension package.
DOWNLOAD_URL = "https://github.com/samgreat1402/draupr-render-ingetrazo/releases/latest"
VIEWER_NOTE = "Draupr Render (draupr_shell_app.exe) is a Windows only viewer."


def show_viewer_download_popup(parent=None):
    """Show the full viewer note with a clickable download link."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Draupr Render viewer")
    dialog.setFixedWidth(430)
    dialog.setStyleSheet("""
        QDialog { background: #0b0f16; }
        QLabel { color: #f2f5fa; font-family: 'Segoe UI'; font-size: 12px; }
        QLabel#title { font-size: 14px; font-weight: 600; }
        QLabel#note { color: #c0c9d6; }
        QLabel#link { color: #ff9900; font-weight: 600; }
        QPushButton#primary { background: #ff9900; color: #1a1202; border: none;
                              border-radius: 8px; padding: 10px 14px;
                              font-family: 'Segoe UI'; font-weight: 600; font-size: 12px; }
        QPushButton#primary:hover { background: #ffaa1a; }
        QPushButton#ghost { background: #161c27; color: #f2f5fa; border: 1px solid #2a3443;
                            border-radius: 8px; padding: 10px 14px;
                            font-family: 'Segoe UI'; font-weight: 600; font-size: 12px; }
        QPushButton#ghost:hover { background: #1d2533; }
    """)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    title = QLabel("Draupr Render viewer is not installed")
    title.setObjectName("title")
    layout.addWidget(title)
    note = QLabel(VIEWER_NOTE + " It is not installed on this computer. "
                  "Download the Windows ZIP, extract it, then run Install Draupr Render.bat.")
    note.setObjectName("note")
    note.setWordWrap(True)
    layout.addWidget(note)
    link = QLabel('<a href="' + DOWNLOAD_URL + '" style="color:#ff9900;">'
                  + DOWNLOAD_URL + '</a>')
    link.setObjectName("link")
    link.setWordWrap(True)
    link.setTextFormat(Qt.RichText)
    link.setTextInteractionFlags(Qt.TextBrowserInteraction)
    link.setOpenExternalLinks(True)
    link.setCursor(Qt.PointingHandCursor)
    layout.addWidget(link)
    row = QHBoxLayout()
    row.setSpacing(8)
    download = QPushButton("Download viewer")
    download.setObjectName("primary")
    download.setCursor(Qt.PointingHandCursor)
    download.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(DOWNLOAD_URL)))
    row.addWidget(download)
    close = QPushButton("Close")
    close.setObjectName("ghost")
    close.setCursor(Qt.PointingHandCursor)
    close.clicked.connect(dialog.close)
    row.addWidget(close)
    layout.addLayout(row)
    dialog.exec()

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp)"

CATEGORY_NAMES = ("Glass", "Metal", "Stone", "Wood", "Fabric", "Paint",
                  "Plastic", "Ceramic", "Concrete", "Water", "Vegetation",
                  "Custom")

CATEGORY_MENU_ITEMS = ("Scene materials", "All materials") + CATEGORY_NAMES
SOURCE_LABELS = ("All sources", "Poly Haven", "AmbientCG")
SOURCE_TABS = ("ALL SOURCES", "POLY HAVEN", "AMBIENTCG")

TILE_RES = 88
CARD_RES = 150
DRAG_RES = 56

WORKSPACE_STYLE = """
#drauprWorkspace { background: #10151e; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: #0c1017; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #2a3443; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: #0c1017; }
QToolTip { background: #161c27; color: #f2f5fa; border: 1px solid #2a3443; }
"""


def qcolor(rgb, alpha=255):
    return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]), alpha)


def make_font(size, bold=False, mono=False):
    if size <= 9:
        px = size + 5
    elif size <= 11:
        px = size + 4
    else:
        px = size + 3
    font = QFont("Cascadia Mono" if mono else "Segoe UI Variable Text")
    font.setPixelSize(px)
    font.setBold(bold)
    if not mono:
        font.setHintingPreference(QFont.PreferNoHinting)
    return font


def draw_rounded(painter, rect, fill=None, border=None, radius=5):
    if rect.width() <= 0 or rect.height() <= 0:
        return
    painter.setRenderHint(QPainter.Antialiasing, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    if fill is not None:
        painter.fillPath(path, qcolor(fill))
    if border is not None:
        painter.setPen(QPen(qcolor(border), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)


def draw_text(painter, rect, text, color, size=10, bold=False, mono=False,
              align=Qt.AlignLeft | Qt.AlignVCenter):
    if not text or rect.width() <= 0:
        return
    font = make_font(size, bold, mono)
    painter.setFont(font)
    painter.setPen(qcolor(color))
    metrics = QFontMetrics(font)
    elided = metrics.elidedText(str(text), Qt.ElideRight, rect.width())
    painter.drawText(rect, align, elided)


def linear_to_srgb(value):
    value = max(0.0, min(1.0, float(value)))
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def srgb_to_linear(value):
    value = max(0.0, min(1.0, float(value)))
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


# ---------------------------------------------------------------------------
# Preview ball renderer (same shading as MaterialLibrary::renderPreviewBall)
# ---------------------------------------------------------------------------

_TONE = [int((i / 4095.0) ** (1.0 / 2.2) * 255.0) for i in range(4096)]
_SRGB_DECODE = [
    (v / 255.0) / 12.92 if (v / 255.0) <= 0.04045
    else (((v / 255.0) + 0.055) / 1.055) ** 2.4
    for v in range(256)
]
_TEX_CACHE = {}
_GEOM_CACHE = {}
_BALL_CACHE = {}
_THUMB_CACHE = {}

_L = 1.0 / math.sqrt(3.0)
_H_NORM = math.sqrt(_L * _L + _L * _L + (_L + 1.0) * (_L + 1.0))
_HX = _L / _H_NORM
_HY = _L / _H_NORM
_HZ = (_L + 1.0) / _H_NORM


def _norm3(x, y, z):
    length = math.sqrt(x * x + y * y + z * z) or 1.0
    return x / length, y / length, z / length


_LKX, _LKY, _LKZ = _norm3(-0.45, 0.58, 0.68)
_LFX, _LFY, _LFZ = _norm3(0.72, -0.18, 0.67)
_HKX, _HKY, _HKZ = _norm3(_LKX, _LKY, _LKZ + 1.0)
_HFX, _HFY, _HFZ = _norm3(_LFX, _LFY, _LFZ + 1.0)
_SBX, _SBY, _SBZ = _LKX, _LKY, _LKZ
_STX, _STY, _STZ = _norm3(0.82, 0.22, 0.53)


def _env_light(x, y, z):
    top = 0.5 + 0.5 * y
    base = 0.10 + 0.26 * top
    r = base * 0.94
    g = base
    b = base * 1.08
    k = x * _SBX + y * _SBY + z * _SBZ
    if k > 0.0:
        k2 = k * k
        k4 = k2 * k2
        value = k4 * k4 * 2.1
        r += value
        g += value * 0.98
        b += value * 0.93
    s = x * _STX + y * _STY + z * _STZ
    if s > 0.0:
        s2 = s * s
        s4 = s2 * s2
        value = s4 * s4 * 0.85
        r += value * 0.85
        g += value * 0.93
        b += value
    bounce = 0.25 - y * 0.75
    if bounce > 0.0:
        value = bounce * bounce * 0.10
        r += value * 1.1
        g += value * 0.9
        b += value * 0.75
    return r, g, b


def _geometry(res):
    if res in _GEOM_CACHE:
        return _GEOM_CACHE[res]
    entries = []
    limit = 0.92 * 0.92
    inv = 1.0 / res
    edge_width = 1.4 * inv
    for y in range(res):
        ny = 1.0 - 2.0 * (y + 0.5) * inv
        for x in range(res):
            nx = 2.0 * (x + 0.5) * inv - 1.0
            r2 = nx * nx + ny * ny
            if r2 > limit:
                continue
            radius = math.sqrt(r2)
            alpha = int(max(0.0, min(1.0, (0.92 - radius) / edge_width)) * 255.0)
            if alpha <= 0:
                continue
            nz = math.sqrt(max(0.0, 1.0 - r2))
            u = 0.5 + math.atan2(nx, nz) / (2.0 * math.pi)
            v = math.acos(max(-1.0, min(1.0, ny))) / math.pi
            tl = math.hypot(nz, nx)
            if tl > 1e-6:
                tx, tz = nz / tl, -nx / tl
            else:
                tx, tz = 1.0, 0.0
            bx = ny * tz
            by = nz * tx - nx * tz
            bz = -ny * tx
            bl = math.sqrt(bx * bx + by * by + bz * bz)
            if bl > 1e-6:
                bx, by, bz = bx / bl, by / bl, bz / bl
            entries.append((y * res + x, nx, ny, nz, tx, tz,
                            bx, by, bz, u, v, alpha))
    _GEOM_CACHE[res] = entries
    return entries


def _texture(path):
    if not path:
        return None
    try:
        p = Path(str(path))
        st = p.stat()
    except OSError:
        return None
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key in _TEX_CACHE:
        return _TEX_CACHE[key]
    image = QImage(str(p))
    if image.isNull():
        _TEX_CACHE[key] = None
        return None
    image = image.scaled(128, 128, Qt.IgnoreAspectRatio,
                         Qt.SmoothTransformation).convertToFormat(QImage.Format_RGBA8888)
    try:
        data = bytes(image.constBits())
    except Exception:
        data = image.constBits().tobytes()
    value = (data, image.bytesPerLine(), image.width(), image.height())
    if len(_TEX_CACHE) > 160:
        _TEX_CACHE.clear()
    _TEX_CACHE[key] = value
    return value


def _sampler(path, channel=None, srgb=False):
    raw = _texture(path)
    if raw is None:
        return None
    data, bpl, w, h = raw
    ci = 0
    if channel == "g":
        ci = 1
    elif channel == "b":
        ci = 2
    return (data, bpl, w, h, ci, srgb)


def _sample_rgb(sampler, u, v):
    data, bpl, w, h, _ci, srgb = sampler
    x = int(u * w)
    if x >= w:
        x = w - 1
    elif x < 0:
        x = 0
    y = int(v * h)
    if y >= h:
        y = h - 1
    elif y < 0:
        y = 0
    i = y * bpl + x * 4
    if srgb:
        dec = _SRGB_DECODE
        return (dec[data[i]], dec[data[i + 1]], dec[data[i + 2]])
    inv = 1.0 / 255.0
    return (data[i] * inv, data[i + 1] * inv, data[i + 2] * inv)


def _sample_channel(sampler, u, v, ci=None):
    data, bpl, w, h, stored, _srgb = sampler
    if ci is None:
        ci = stored
    x = int(u * w)
    if x >= w:
        x = w - 1
    elif x < 0:
        x = 0
    y = int(v * h)
    if y >= h:
        y = h - 1
    elif y < 0:
        y = 0
    return data[y * bpl + x * 4 + ci] / 255.0


def _stamp(path):
    if not path:
        return ""
    try:
        st = Path(str(path)).stat()
        return "%s|%s|%s" % (path, st.st_mtime_ns, st.st_size)
    except OSError:
        return "%s|missing" % path


def _params_key(params, res):
    def r(value):
        return round(float(value), 5)

    rough_map = params.get("roughnessMap")
    metal_map = params.get("metallicMap")
    return (
        int(res),
        tuple(r(c) for c in params.get("baseColor", (0.8, 0.8, 0.8))),
        r(params.get("metallic", 0.0)),
        r(params.get("roughness", 0.5)),
        r(params.get("transmission", 0.0)),
        r(params.get("ior", 1.5)),
        r(params.get("specular", 0.5)),
        r(params.get("emissive", 0.0)),
        tuple(r(c) for c in params.get("emissiveColor", (1.0, 1.0, 1.0))),
        _stamp(params.get("baseTexture")),
        _stamp(params.get("normalTexture")),
        _stamp(params.get("metalRoughTexture")),
        _stamp(params.get("emissionTexture")),
        None if not rough_map else (_stamp(rough_map[0]), rough_map[1]),
        None if not metal_map else (_stamp(metal_map[0]), metal_map[1]),
        tuple(r(x) for x in params.get("scale", (1.0, 1.0))),
        tuple(r(x) for x in params.get("offset", (0.0, 0.0))),
        r(params.get("rotation", 0.0)),
    )


def _render_ball(params, res):
    geo = _geometry(res)
    out = bytearray(res * res * 4)
    base_color = params.get("baseColor") or (0.8, 0.8, 0.8)
    metallic_factor = float(params.get("metallic", 0.0))
    roughness_factor = float(params.get("roughness", 0.5))
    transmission = float(params.get("transmission", 0.0))
    ior = max(1.0, float(params.get("ior", 1.5)))
    specular = float(params.get("specular", 0.5))
    emissive = float(params.get("emissive", 0.0))
    emissive_color = params.get("emissiveColor") or (1.0, 1.0, 1.0)

    scale = params.get("scale") or (1.0, 1.0)
    offset = params.get("offset") or (0.0, 0.0)
    rotation = float(params.get("rotation", 0.0))
    cosr = math.cos(rotation)
    sinr = math.sin(rotation)
    scx = float(scale[0])
    scy = float(scale[1])
    offx = float(offset[0])
    offy = float(offset[1])

    base_s = _sampler(params.get("baseTexture"), None, True) if params.get("baseTexture") else None
    normal_s = _sampler(params.get("normalTexture")) if params.get("normalTexture") else None
    mr_s = _sampler(params.get("metalRoughTexture")) if params.get("metalRoughTexture") else None
    em_s = _sampler(params.get("emissionTexture"), None, True) if params.get("emissionTexture") else None
    rough_s = _sampler(params["roughnessMap"][0], params["roughnessMap"][1]) \
        if params.get("roughnessMap") else None
    metal_s = _sampler(params["metallicMap"][0], params["metallicMap"][1]) \
        if params.get("metallicMap") else None

    ratio = (ior - 1.0) / (ior + 1.0)
    dielectric = max(0.0, min(1.0, ratio * ratio * 2.0 * specular))
    tone = _TONE
    bcx, bcy, bcz = float(base_color[0]), float(base_color[1]), float(base_color[2])
    roughness_floor = max(0.04, roughness_factor)
    const_rough = rough_s is None and mr_s is None
    if const_rough:
        a0 = roughness_floor * roughness_floor
        a20 = a0 * a0
        k0 = (roughness_floor + 1.0) * (roughness_floor + 1.0) / 8.0
        kk0 = 1.0 - k0
    blur_r, blur_g, blur_b = 0.20, 0.22, 0.25
    floor = math.floor
    sqrt = math.sqrt
    pi = math.pi
    env_light = _env_light

    for entry in geo:
        (idx, nx, ny, nz, tx, tz, bx, by, bz, u, v, alpha) = entry
        uu = offx + (u * scx) * cosr - (v * scy) * sinr
        vv = offy + (u * scx) * sinr + (v * scy) * cosr
        uu -= floor(uu)
        if uu < 0.0:
            uu += 1.0
        vv -= floor(vv)
        if vv < 0.0:
            vv += 1.0

        if base_s is not None:
            tr, tg, tb = _sample_rgb(base_s, uu, vv)
        else:
            tr = tg = tb = 1.0
        cr = bcx * tr
        cg = bcy * tg
        cb = bcz * tb

        met = metallic_factor
        ro = roughness_factor
        if mr_s is not None:
            ro *= _sample_channel(mr_s, uu, vv, 1)
            met *= _sample_channel(mr_s, uu, vv, 2)
        if rough_s is not None:
            ro *= _sample_channel(rough_s, uu, vv)
        if metal_s is not None:
            met *= _sample_channel(metal_s, uu, vv)
        if const_rough:
            a2, k, kk = a20, k0, kk0
        else:
            rr = max(0.04, ro)
            a = rr * rr
            a2 = a * a
            k = (rr + 1.0) * (rr + 1.0) / 8.0
            kk = 1.0 - k

        nnx, nny, nnz = nx, ny, nz
        if normal_s is not None:
            nr, ng, nb = _sample_rgb(normal_s, uu, vv)
            nnx = tx * (nr * 2.0 - 1.0) + bx * (1.0 - ng * 2.0) + nx * (nb * 2.0 - 1.0)
            nny = by * (1.0 - ng * 2.0) + ny * (nb * 2.0 - 1.0)
            nnz = tz * (nr * 2.0 - 1.0) + bz * (1.0 - ng * 2.0) + nz * (nb * 2.0 - 1.0)
            ln = sqrt(nnx * nnx + nny * nny + nnz * nnz) or 1.0
            nnx /= ln
            nny /= ln
            nnz /= ln

        nv = max(1e-4, nnz)
        top = 0.5 + 0.5 * nny
        nl_k = nnx * _LKX + nny * _LKY + nnz * _LKZ
        if nl_k < 0.0:
            nl_k = 0.0
        nl_f = nnx * _LFX + nny * _LFY + nnz * _LFZ
        if nl_f < 0.0:
            nl_f = 0.0

        f0x = dielectric * (1.0 - met) + cr * met
        f0y = dielectric * (1.0 - met) + cg * met
        f0z = dielectric * (1.0 - met) + cb * met

        nh = nnx * _HKX + nny * _HKY + nnz * _HKZ
        if nh < 0.0:
            nh = 0.0
        d = nh * nh * (a2 - 1.0) + 1.0
        dist = a2 / max(1e-5, pi * d * d)
        geom = (nv / (nv * kk + k)) * (nl_k / (nl_k * kk + k))
        spec_k = dist * geom / max(1e-4, 4.0 * nv * nl_k)
        nh = nnx * _HFX + nny * _HFY + nnz * _HFZ
        if nh < 0.0:
            nh = 0.0
        d = nh * nh * (a2 - 1.0) + 1.0
        dist = a2 / max(1e-5, pi * d * d)
        geom = (nv / (nv * kk + k)) * (nl_f / (nl_f * kk + k))
        spec_f = dist * geom / max(1e-4, 4.0 * nv * nl_f)

        one_minus_nv = 1.0 - nv
        fres = one_minus_nv * one_minus_nv
        fres = fres * fres * one_minus_nv

        rx = 2.0 * nz * nnx
        ry = 2.0 * nz * nny
        rz = 2.0 * nz * nnz - 1.0
        er, eg, eb = env_light(rx, ry, rz)
        blur = min(0.78, ro * 0.72)
        keep = 1.0 - blur
        er = er * keep + blur_r * blur
        eg = eg * keep + blur_g * blur
        eb = eb * keep + blur_b * blur

        fr = f0x + (1.0 - f0x) * fres
        fg = f0y + (1.0 - f0y) * fres
        fb = f0z + (1.0 - f0z) * fres
        spec = spec_k * 1.5 + spec_f * 0.55

        diff_int = 0.11 + 0.14 * top + 0.92 * nl_k + 0.18 * nl_f
        diff_k = (1.0 - met) * (1.0 - transmission) * diff_int
        colr = cr * diff_k + fr * (er * 0.95 + spec)
        colg = cg * diff_k + fg * (eg * 0.95 + spec)
        colb = cb * diff_k + fb * (eb * 0.95 + spec)
        if transmission > 0.0:
            rr, rg, rb = env_light(-nnx * 0.35, -nny * 0.35 + 0.12, 0.9)
            glass = transmission * 0.58 * (0.30 + 0.22 * top)
            glass_env = transmission * 0.78
            colr += cr * glass + cr * rr * glass_env
            colg += cg * glass + cg * rg * glass_env
            colb += cb * glass + cb * rb * glass_env
            rim = one_minus_nv * one_minus_nv * 0.32 * transmission
            colr += rim
            colg += rim
            colb += rim
        edge = one_minus_nv * one_minus_nv * (0.10 + 0.12 * one_minus_nv)
        colr += edge
        colg += edge * 1.03
        colb += edge * 1.08

        if emissive > 0.0:
            er = emissive_color[0] * emissive
            eg = emissive_color[1] * emissive
            eb = emissive_color[2] * emissive
            if em_s is not None:
                tr, tg, tb = _sample_rgb(em_s, uu, vv)
                er *= tr
                eg *= tg
                eb *= tb
            colr += er
            colg += eg
            colb += eb

        base_index = idx * 4
        if colr > 0.0:
            m = colr / (1.0 + colr)
            ti = int(m * 4096.0)
            out[base_index] = tone[ti if ti < 4095 else 4095]
        if colg > 0.0:
            m = colg / (1.0 + colg)
            ti = int(m * 4096.0)
            out[base_index + 1] = tone[ti if ti < 4095 else 4095]
        if colb > 0.0:
            m = colb / (1.0 + colb)
            ti = int(m * 4096.0)
            out[base_index + 2] = tone[ti if ti < 4095 else 4095]
        out[base_index + 3] = alpha

    return QImage(bytes(out), res, res, res * 4, QImage.Format_RGBA8888).copy()


def preview_image(params, res):
    key = _params_key(params, res)
    cached = _BALL_CACHE.get(key)
    if cached is not None:
        return cached
    image = _render_ball(params, res)
    if len(_BALL_CACHE) > 350:
        _BALL_CACHE.clear()
    _BALL_CACHE[key] = image
    return image


def thumbnail_image(path, res):
    if not path:
        return None
    try:
        p = Path(str(path))
        st = p.stat()
    except OSError:
        return None
    key = (str(p), st.st_mtime_ns, st.st_size, int(res))
    if key in _THUMB_CACHE:
        return _THUMB_CACHE[key]
    image = QImage(str(p))
    if image.isNull():
        _THUMB_CACHE[key] = None
        return None
    if image.width() != int(res) or image.height() != int(res):
        image = image.scaled(int(res), int(res), Qt.IgnoreAspectRatio,
                             Qt.SmoothTransformation)
    image = image.convertToFormat(QImage.Format_ARGB32)
    if len(_THUMB_CACHE) > 200:
        _THUMB_CACHE.clear()
    _THUMB_CACHE[key] = image
    return image


# ---------------------------------------------------------------------------
# Built-in material library (same values as material_library.cpp)
# ---------------------------------------------------------------------------

PRESETS = (
    {"name": "Clear Glass", "description": "Clear architectural glass with low iron content", "category": "Glass", "baseColor": (0.95, 0.97, 1.0), "metallic": 0.0, "roughness": 0.05, "transmission": 0.95, "ior": 1.52},
    {"name": "Tinted Glass", "description": "Bronze-tinted architectural glass", "category": "Glass", "baseColor": (0.8, 0.7, 0.6), "metallic": 0.0, "roughness": 0.05, "transmission": 0.85, "ior": 1.52},
    {"name": "Frosted Glass", "description": "Frosted/etched glass for privacy", "category": "Glass", "baseColor": (0.9, 0.9, 0.95), "metallic": 0.0, "roughness": 0.3, "transmission": 0.7, "ior": 1.5},
    {"name": "Polished Steel", "description": "Polished stainless steel for fixtures", "category": "Metal", "baseColor": (0.7, 0.72, 0.75), "metallic": 1.0, "roughness": 0.05, "transmission": 0.0, "ior": 2.5},
    {"name": "Brushed Aluminum", "description": "Brushed aluminum for panels and frames", "category": "Metal", "baseColor": (0.85, 0.85, 0.88), "metallic": 1.0, "roughness": 0.35, "transmission": 0.0, "ior": 1.5},
    {"name": "Bronze", "description": "Architectural bronze for hardware and accents", "category": "Metal", "baseColor": (0.75, 0.55, 0.35), "metallic": 1.0, "roughness": 0.15, "transmission": 0.0, "ior": 2.0},
    {"name": "Copper", "description": "Raw copper for roofing and details", "category": "Metal", "baseColor": (0.8, 0.4, 0.2), "metallic": 1.0, "roughness": 0.2, "transmission": 0.0, "ior": 2.5},
    {"name": "Marble White", "description": "White Carrara marble for floors and walls", "category": "Stone", "baseColor": (0.92, 0.9, 0.88), "metallic": 0.0, "roughness": 0.1, "transmission": 0.0, "ior": 1.5},
    {"name": "Granite Dark", "description": "Dark granite for countertops and flooring", "category": "Stone", "baseColor": (0.15, 0.14, 0.13), "metallic": 0.0, "roughness": 0.2, "transmission": 0.0, "ior": 1.6},
    {"name": "Limestone", "description": "Light limestone for exterior cladding", "category": "Stone", "baseColor": (0.85, 0.82, 0.78), "metallic": 0.0, "roughness": 0.4, "transmission": 0.0, "ior": 1.55},
    {"name": "Travertine", "description": "Travertine stone with natural pores", "category": "Stone", "baseColor": (0.88, 0.83, 0.75), "metallic": 0.0, "roughness": 0.35, "transmission": 0.0, "ior": 1.5},
    {"name": "Oak Natural", "description": "Natural oak flooring and furniture", "category": "Wood", "baseColor": (0.65, 0.5, 0.35), "metallic": 0.0, "roughness": 0.4, "transmission": 0.0, "ior": 1.5},
    {"name": "Walnut Dark", "description": "Dark walnut for furniture and millwork", "category": "Wood", "baseColor": (0.35, 0.25, 0.18), "metallic": 0.0, "roughness": 0.35, "transmission": 0.0, "ior": 1.5},
    {"name": "Maple Light", "description": "Light maple for modern interiors", "category": "Wood", "baseColor": (0.85, 0.78, 0.65), "metallic": 0.0, "roughness": 0.3, "transmission": 0.0, "ior": 1.5},
    {"name": "Concrete Smooth", "description": "Smooth architectural concrete", "category": "Concrete", "baseColor": (0.65, 0.65, 0.63), "metallic": 0.0, "roughness": 0.5, "transmission": 0.0, "ior": 1.5},
    {"name": "Concrete Rough", "description": "Rough formwork concrete texture", "category": "Concrete", "baseColor": (0.55, 0.55, 0.53), "metallic": 0.0, "roughness": 0.7, "transmission": 0.0, "ior": 1.5},
    {"name": "White Matte Paint", "description": "Standard matte white wall paint", "category": "Paint", "baseColor": (0.95, 0.95, 0.93), "metallic": 0.0, "roughness": 0.85, "transmission": 0.0, "ior": 1.5},
    {"name": "White Eggshell Paint", "description": "Eggshell finish white paint", "category": "Paint", "baseColor": (0.95, 0.95, 0.93), "metallic": 0.0, "roughness": 0.45, "transmission": 0.0, "ior": 1.5},
    {"name": "Warm Gray Paint", "description": "Warm gray for modern interiors", "category": "Paint", "baseColor": (0.7, 0.68, 0.65), "metallic": 0.0, "roughness": 0.65, "transmission": 0.0, "ior": 1.5},
    {"name": "White Acrylic", "description": "White acrylic solid surface", "category": "Plastic", "baseColor": (0.95, 0.95, 0.95), "metallic": 0.0, "roughness": 0.15, "transmission": 0.0, "ior": 1.5},
    {"name": "Ceramic Tile White", "description": "Glossy white ceramic wall tile", "category": "Ceramic", "baseColor": (0.95, 0.95, 0.95), "metallic": 0.0, "roughness": 0.05, "transmission": 0.0, "ior": 1.55},
    {"name": "Porcelain Floor Tile", "description": "Matte porcelain floor tile", "category": "Ceramic", "baseColor": (0.7, 0.68, 0.65), "metallic": 0.0, "roughness": 0.4, "transmission": 0.0, "ior": 1.55},
    {"name": "Pool Water", "description": "Clear swimming pool water", "category": "Water", "baseColor": (0.1, 0.4, 0.6), "metallic": 0.0, "roughness": 0.02, "transmission": 0.9, "ior": 1.33},
    {"name": "Grass", "description": "Realistic grass for landscapes", "category": "Vegetation", "baseColor": (0.25, 0.55, 0.15), "metallic": 0.0, "roughness": 0.85, "transmission": 0.0, "ior": 1.5, "doubleSided": True},
    {"name": "Ficus Leaf", "description": "Ficus tree leaf material", "category": "Vegetation", "baseColor": (0.15, 0.45, 0.15), "metallic": 0.0, "roughness": 0.7, "transmission": 0.05, "ior": 1.4, "doubleSided": True},
)


def library_folder():
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "DrauprRenderer" / "material-library"


def polyhaven_folder():
    return library_folder() / "polyhaven"


def ambientcg_folder():
    return library_folder() / "ambientcg"


def online_cache_path(source, asset_id):
    folder = ambientcg_folder() if source == "ambientcg" else polyhaven_folder()
    return folder / (asset_id + ".jpg")


def online_thumb_path(source, asset_id):
    folder = ambientcg_folder() if source == "ambientcg" else polyhaven_folder()
    return folder / "thumbs" / (asset_id + ".png")


def emission_folder():
    return library_folder() / "emission"


def normal_to_emission_map(normal_path):
    """Make an emission map from a normal map.

    The map is grey: flat parts stay dark and slopes glow. The material
    emission colour tints it. The same normal map gives the same file.
    """
    try:
        source = Path(str(normal_path))
        info = source.stat()
    except OSError:
        return None
    if not source.is_file():
        return None
    key = hashlib.md5(("%s|%s|%s" % (source.as_posix(), info.st_mtime_ns, info.st_size)).encode("utf-8")).hexdigest()[:16]
    folder = emission_folder()
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", source.stem) or "normal"
    destination = folder / (key + "_" + stem + "_emission.png")
    try:
        if destination.is_file() and destination.stat().st_size > 0:
            return str(destination)
    except OSError:
        pass
    image = QImage(str(source))
    if image.isNull():
        return None
    if image.width() > 1024 or image.height() > 1024:
        image = image.scaled(1024, 1024, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    image = image.convertToFormat(QImage.Format_RGBA8888)
    width, height = image.width(), image.height()
    stride = image.bytesPerLine()
    raw = bytes(image.constBits())
    try:
        import numpy as np
    except ImportError:
        np = None
    if np is not None:
        pixels = np.frombuffer(raw, dtype=np.uint8).reshape(height, stride)[:, :width * 4].reshape(height, width, 4)
        rgb = pixels[..., :3].astype(np.float32) * (2.0 / 255.0) - 1.0
        slope = np.sqrt(rgb[..., 0] ** 2 + rgb[..., 1] ** 2)
        peak = float(slope.max())
        if peak <= 1e-4:
            glow = np.zeros((height, width), dtype=np.float32)
        else:
            glow = np.clip((slope / peak) ** 0.75, 0.0, 1.0)
        value = (glow * 255.0 + 0.5).astype(np.uint8)
        out = np.empty((height, width, 4), dtype=np.uint8)
        out[..., 0] = value
        out[..., 1] = value
        out[..., 2] = value
        out[..., 3] = 255
        result = QImage(out.tobytes(), width, height, width * 4, QImage.Format_RGBA8888).copy()
    else:
        if width > 512 or height > 512:
            image = image.scaled(512, 512, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            width, height = image.width(), image.height()
            stride = image.bytesPerLine()
            raw = bytes(image.constBits())
        slopes = []
        for y in range(height):
            row = y * stride
            for x in range(width):
                i = row + x * 4
                nx = raw[i] * (2.0 / 255.0) - 1.0
                ny = raw[i + 1] * (2.0 / 255.0) - 1.0
                slopes.append(math.sqrt(nx * nx + ny * ny))
        peak = max(slopes) if slopes else 0.0
        out = bytearray(width * height * 4)
        for index, slope in enumerate(slopes):
            level = 0 if peak <= 1e-4 else int(round(255.0 * min(1.0, slope / peak) ** 0.75))
            j = index * 4
            out[j] = level
            out[j + 1] = level
            out[j + 2] = level
            out[j + 3] = 255
        result = QImage(bytes(out), width, height, width * 4, QImage.Format_RGBA8888).copy()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        pending = destination.with_suffix(".tmp.png")
        if not result.save(str(pending), "PNG"):
            return None
        pending.replace(destination)
    except OSError:
        return None
    return str(destination)


def load_custom_presets():
    path = library_folder() / "custom-presets.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict) and isinstance(item.get("name"), str)]


def save_custom_preset(preset):
    folder = library_folder()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "custom-presets.json"
    items = [item for item in load_custom_presets() if item.get("name") != preset["name"]]
    items.append(preset)
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
    pending.replace(path)


def texture_uri(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        uri = value.get("uri") or (value.get("texture") or {}).get("path")
        if isinstance(uri, str) and uri:
            return uri
    return None


def _normalize_preset(preset, builtin):
    data = dict(preset)
    data["builtin"] = builtin
    if builtin:
        data.setdefault("description", "")
        data.setdefault("category", "Custom")
    else:
        data["category"] = "Custom"
        data.setdefault("description", "User material")
    color = data.get("baseColor") or (0.8, 0.8, 0.8)
    data["baseColor"] = tuple(float(c) for c in color[:3])
    data["metallic"] = float(data.get("metallic") or 0.0)
    data["roughness"] = float(data.get("roughness") if data.get("roughness") is not None else 0.5)
    data["transmission"] = float(data.get("transmission") or 0.0)
    data["ior"] = float(data.get("ior") or 1.5)
    data["specular"] = float(data.get("specular") if data.get("specular") is not None else 0.5)
    data["opacity"] = float(data.get("opacity") if data.get("opacity") is not None else 1.0)
    data["emissiveStrength"] = float(data.get("emissiveStrength") or 0.0)
    emissive = data.get("emissiveColor")
    if isinstance(emissive, (list, tuple)) and len(emissive) >= 3:
        data["emissiveColor"] = tuple(float(c) for c in emissive[:3])
    else:
        data["emissiveColor"] = (1.0, 1.0, 1.0)
    data["textureScaleX"] = float(data.get("textureScaleX") if data.get("textureScaleX") is not None else 1.0)
    data["textureScaleY"] = float(data.get("textureScaleY") if data.get("textureScaleY") is not None else 1.0)
    data["textureOffsetX"] = float(data.get("textureOffsetX") or 0.0)
    data["textureOffsetY"] = float(data.get("textureOffsetY") or 0.0)
    data["textureRotationRadians"] = float(data.get("textureRotationRadians") or 0.0)
    return data


def preset_finish(preset):
    transmission = float(preset.get("transmission") or 0.0)
    metallic = float(preset.get("metallic") or 0.0)
    roughness = float(preset.get("roughness") if preset.get("roughness") is not None else 0.5)
    if transmission >= 0.5:
        return "glass"
    if metallic >= 0.5:
        return "metal"
    if transmission > 0.05:
        return "leaves"
    if roughness <= 0.2:
        return "gloss"
    if roughness >= 0.7:
        return "matte"
    return "satin"


def look_from_preset(preset):
    color_linear = tuple(float(c) for c in (preset.get("baseColor") or (0.8, 0.8, 0.8))[:3])
    color = tuple(linear_to_srgb(c) for c in color_linear)
    finish = preset_finish(preset)
    render = {}
    for key in ("metallic", "roughness", "transmission", "ior"):
        if preset.get(key) is not None:
            render[key] = float(preset[key])
    specular = float(preset.get("specular") if preset.get("specular") is not None else 0.5)
    if abs(specular - 0.5) > 1e-6:
        render["specular"] = specular
    emissive = float(preset.get("emissiveStrength") or 0.0)
    if emissive > 0.0:
        render["emission"] = emissive
        render["own_light"] = 1.0
    opacity = float(preset.get("opacity") if preset.get("opacity") is not None else 1.0)
    opacity = None if opacity >= 0.999 else opacity
    texture = None
    base = texture_uri(preset.get("baseColorTexture"))
    if base:
        sx = float(preset.get("textureScaleX") or 1.0)
        sy = float(preset.get("textureScaleY") or 1.0)
        if sx <= 0.001:
            sx = 1.0
        if sy <= 0.001:
            sy = 1.0
        texture = {"path": str(base), "sw": 1.0 / sx, "sh": 1.0 / sy}
        rotation = float(preset.get("textureRotationRadians") or 0.0) * 180.0 / math.pi
        if abs(rotation) > 1e-6:
            texture["rot"] = rotation
    maps = {}
    normal = texture_uri(preset.get("normalTexture"))
    if normal:
        maps["normal"] = {"texture": {"path": str(normal)}}
    packed = texture_uri(preset.get("metallicRoughnessTexture"))
    if packed:
        maps["roughness"] = {"texture": {"path": str(packed)}, "channel": "g"}
        maps["metallic"] = {"texture": {"path": str(packed)}, "channel": "b"}
    emission = texture_uri(preset.get("emissionTexture"))
    emission_color = None
    if emissive > 0.0:
        raw = preset.get("emissiveColor") or (1.0, 1.0, 1.0)
        emission_color = tuple(linear_to_srgb(float(c)) for c in raw[:3])
    mapping = None
    mu = float(preset.get("textureOffsetX") or 0.0)
    mv = float(preset.get("textureOffsetY") or 0.0)
    if abs(mu) > 1e-6 or abs(mv) > 1e-6:
        mapping = {"u": mu, "v": mv}
    return {
        "finish": finish,
        "render": render or None,
        "color": color,
        "texture": texture,
        "maps": maps or None,
        "opacity": opacity,
        "emission": emission,
        "emission_color": emission_color,
        "mapping": mapping,
        "linear_color": color_linear,
    }


def same_look(left, right):
    return (left.color == right.color and left.texture == right.texture
            and left.opacity == right.opacity and left.finish == right.finish
            and (left.render or None) == (right.render or None)
            and (left.maps or None) == (right.maps or None))


def assign_look(viewport, faces, name, finish, render, color, texture, maps, opacity):
    from core.history import (CompoundCommand, SetFaceColorCommand, SetFaceMaterialTagCommand,
                              SetFaceOpacityCommand, SetFaceTextureCommand)
    from core.materials import Material, free_name
    scene = viewport.scene
    existing = scene.materials.get(name)
    if existing is not None:
        probe = Material(name, color=color, texture=texture, opacity=opacity,
                         finish=finish, render=render, maps=maps)
        if not same_look(existing, probe):
            name = free_name(name, scene.materials)
    material = Material(name, color=color, texture=texture, opacity=opacity,
                        finish=finish, render=render, maps=maps)
    commands = [
        SetFaceTextureCommand(faces, texture),
        SetFaceOpacityCommand(faces, opacity),
        SetFaceMaterialTagCommand(faces, name, material),
    ]
    if color is not None:
        commands.insert(0, SetFaceColorCommand(faces, color))
    viewport.history.execute(CompoundCommand(commands))
    viewport.update()
    return name


def plugin_state(scene):
    raw = (getattr(scene, "plugin_data", {}) or {}).get("draupr")
    return deepcopy(raw) if isinstance(raw, dict) else {}


def resolved_finish(material):
    from core.finish import resolve
    path = (material.texture or {}).get("path") if material.texture else None
    return resolve(material.finish, material.name, path, material.opacity)


def material_records(scene):
    """The sidecar for the standalone window: every material as it looks."""
    from core.finish import effective, kelvin_rgb

    raw = plugin_state(scene)
    emissions = raw.get("emission_textures") or {}
    mappings = raw.get("mapping") or {}
    emission_colors = raw.get("emission_colors") or {}
    records = []
    for name, material in (getattr(scene, "materials", None) or {}).items():
        record = {"name": name}
        if material.color is not None:
            record["color"] = [float(c) for c in material.color[:3]]
        if material.texture:
            record["texture"] = dict(material.texture)
        if material.opacity is not None:
            record["opacity"] = float(material.opacity)
        if material.finish is not None:
            record["finish"] = material.finish
        if material.render:
            record["render"] = dict(material.render)
        if material.maps:
            record["maps"] = deepcopy(material.maps)
        emission = emissions.get(name)
        if emission:
            record["emissionTexture"] = {"path": str(emission)}
        mapping = mappings.get(name) or {}
        offset = [float(mapping.get("u", 0.0)), float(mapping.get("v", 0.0))]
        if offset != [0.0, 0.0]:
            record["offset"] = offset
        finish = resolved_finish(material)
        values = effective(finish, material.render, material.maps)
        color = tuple(float(c) for c in (material.color or (0.8, 0.8, 0.8))[:3])
        strength = float(values.get("emission") or 0.0)
        if strength > 0.0:
            chosen = emission_colors.get(name)
            if isinstance(chosen, (list, tuple)) and len(chosen) >= 3:
                em = tuple(float(c) for c in chosen[:3])
            elif float(values.get("own_light") or 0.0) >= 0.5:
                em = color
            else:
                em = kelvin_rgb(float(values.get("emission_k") or 6500.0))
        else:
            em = (0.0, 0.0, 0.0)
        pbr = {
            "color": [round(srgb_to_linear(c), 6) for c in color],
            "opacity": float(material.opacity if material.opacity is not None else 1.0),
            "roughness": float(values.get("roughness", 0.5)),
            "metallic": float(values.get("metallic", 0.0)),
            "transmission": float(values.get("transmission", 0.0)),
            "ior": float(values.get("ior", 1.5)),
            "specular": float(values.get("specular", 0.5)),
            "emissiveColor": [round(srgb_to_linear(c), 6) for c in em],
            "emissiveStrength": strength,
            "offset": offset,
        }
        texture_path = (material.texture or {}).get("path") if material.texture else None
        if texture_path:
            pbr["texture"] = str(texture_path)
        normal_path = (((material.maps or {}).get("normal") or {}).get("texture") or {}).get("path")
        pbr["normalTexture"] = str(normal_path) if normal_path else ""
        pbr["normalScale"] = float(values.get("bump", 1.0)) if normal_path else 0.0
        if emission:
            pbr["emissionTexture"] = str(emission)
        elif strength > 0.0 and float(values.get("own_light") or 0.0) >= 0.5 and texture_path:
            pbr["emissionTexture"] = str(texture_path)
        record["pbr"] = pbr
        records.append(record)
    return {"version": 1, "materials": records}


def axes(vector):
    return vector.x(), vector.z(), -vector.y()


def host_lights(scene):
    """Render-tab lights in the renderer's axes: a list of plain records."""
    from core import render_blender
    raw = (getattr(scene, "plugin_data", {}) or {}).get("render_blender") or {}
    try:
        lights = render_blender.clean_lights(raw.get("lights"))
    except (TypeError, ValueError):
        return []

    def convert(point):
        return (float(point[0]), float(point[2]), -float(point[1]))

    result = []
    for index, light in enumerate(lights):
        if not light.get("on", True):
            continue
        position = convert(light["pos"])
        direction = convert(light["dir"])
        length = math.hypot(*direction) or 1.0
        direction = tuple(value / length for value in direction)
        spot = light.get("kind") == "spot"
        half = math.radians(max(1.0, min(179.0, float(light.get("angle", 60.0))))) / 2
        color = tuple(float(value) for value in light.get("color") or (1.0, 1.0, 1.0))[:3]
        intensity = max(0.0, float(light.get("power", 0.0))) / (4 * math.pi)
        result.append({"key": str(index), "kind": "spot" if spot else "point",
                       "pos": position, "dir": direction, "color": color,
                       "intensity": intensity, "range": 0.0,
                       "inner": half * .65, "outer": half})
    return result


class StandaloneSession(QWidget):
    def __init__(self, app, viewport, executable, status):
        super().__init__(status)
        self.app, self.viewport, self.status = app, viewport, status
        self.scene = None
        self.directory = QTemporaryDir()
        if not self.directory.isValid():
            raise OSError("Cannot create the Draupr session folder.")
        self.folder = Path(self.directory.path())
        self.executable = executable
        self.selection = None
        self.version = None
        self.pose = None
        self.token = ""
        self.lights = None
        self.history_length = 0
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(executable.parent))
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedChannels)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.process.finished.connect(self.closed)
        self.process.errorOccurred.connect(lambda _: self.status.setText(self.process.errorString()))
        self.bind()
        self.process.start(str(executable), ["--scene", str(self.folder / "scene.glb"),
                                             "--watch-scene", "--ingetrazo-session", str(self.folder)])
        self.timer.start(65)
        self.status.setText("Standalone Draupr is linked. The materials follow the Material Studio.")

    def bind(self):
        viewport = self.app.viewport
        if viewport is None or getattr(viewport, "scene", None) is None:
            return False
        if viewport is self.viewport and viewport.scene is self.scene:
            return True
        self.viewport, self.scene = viewport, viewport.scene
        self.selection, self.token = None, ""
        self.version, self.pose, self.lights = None, None, None
        try:
            self.history_length = len(viewport.history.undo_stack)
        except Exception:
            self.history_length = 0
        self.publish_scene()
        self.publish_inputs()
        return True

    def closed(self, *_):
        self.timer.stop()
        self.status.setText("Standalone Draupr is closed. Open it again from the Material Studio.")

    def write(self, name, payload):
        path = self.folder / name
        pending = path.with_suffix(".new")
        pending.write_text(payload, encoding="utf-8")
        pending.replace(path)

    def publish_scene(self):
        from formats.gltf import save_glb
        pending = self.folder / "scene.new.glb"
        save_glb(self.scene, pending, linear_colors=True)
        pending.replace(self.folder / "scene.glb")
        self.version = self.scene.content_version
        self.publish_materials()

    def publish_materials(self):
        self.write("materials.json", json.dumps(material_records(self.scene), indent=1))

    def publish_inputs(self):
        from core.mesh import Face
        selected = frozenset(face for face in self.scene.selection if isinstance(face, Face))
        identity = (self.scene.content_version, selected)
        if identity != self.selection:
            token = uuid.uuid4().hex if selected else ""
            self.write("selection.json", json.dumps(token))
            self.selection, self.token = identity, token
        camera = self.viewport.camera
        if camera.projection_mode() == "perspective":
            eye = axes(camera.eye())
            target = axes(camera.target)
            offset = tuple(eye_coord - target_coord for eye_coord, target_coord in zip(eye, target))
            distance = math.hypot(*offset)
            if distance > 0:
                pose = (*target, math.atan2(offset[0], offset[2]),
                        math.atan2(offset[1], math.hypot(offset[0], offset[2])), distance,
                        math.radians(camera.fov_deg),
                        float(camera.shift_x), float(camera.shift_y))
                if pose != self.pose and all(map(math.isfinite, pose)):
                    self.write("camera.txt", " ".join(map(str, pose)))
                    self.pose = pose
        lights = host_lights(self.scene)
        if lights != self.lights:
            self.write("lights.json", json.dumps({"lights": lights}))
            self.lights = lights

    def model_changed(self):
        try:
            from core.history import SetPluginDataCommand
            stack = self.viewport.history.undo_stack
        except Exception:
            return True
        delta = self.scene.content_version - self.version
        added = stack[self.history_length:] if len(stack) >= self.history_length else None
        mine = (added is not None and delta > 0 and len(added) == delta and
                all(isinstance(command, SetPluginDataCommand)
                    and command.key in ("render_blender", "draupr")
                    for command in added))
        self.history_length = len(stack)
        return not mine

    def poll(self):
        try:
            if not self.bind():
                return
            self.publish_inputs()
            if self.version != self.scene.content_version:
                if self.model_changed():
                    self.publish_scene()
                else:
                    self.version = self.scene.content_version
                    self.publish_materials()
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.status.setText(f"Draupr sync: {error}")


# ---------------------------------------------------------------------------
# Draupr painted widgets
# ---------------------------------------------------------------------------

class DButton(QWidget):
    clicked = Signal()

    def __init__(self, text="", primary=False, size=9, parent=None):
        super().__init__(parent)
        self._text = text
        self._primary = primary
        self._size = size
        self._hover = False
        self._pressed = False
        self.setMinimumHeight(28)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def setText(self, text):
        if text != self._text:
            self._text = text
            self.update()

    def text(self):
        return self._text

    def setPrimary(self, primary):
        self._primary = primary
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._pressed = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._pressed:
            self._pressed = False
            inside = self.rect().contains(event.position().toPoint())
            self.update()
            if inside and self.isEnabled():
                self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        rect = self.rect()
        enabled = self.isEnabled()
        if not enabled:
            bg, border, fg = C_SURFACE, C_BORDER_SOFT, C_DIM
        elif self._primary:
            bg = C_AMBER_HOVER if self._hover else C_AMBER
            border = bg
            fg = C_BG
        else:
            bg = C_SURFACE_HOVER if (self._hover or self._pressed) else C_SURFACE_ALT
            border = C_BORDER if self._hover else C_BORDER_SOFT
            fg = C_TEXT
        draw_rounded(painter, rect, bg, border, 5)
        draw_text(painter, rect.adjusted(4, 1, -4, -1), self._text, fg,
                  self._size, True, False, Qt.AlignCenter)


class TabRow(QWidget):
    changed = Signal(int)

    def __init__(self, labels, current=0, height=31, size=8, gap=4, parent=None):
        super().__init__(parent)
        self._labels = list(labels)
        self._current = int(current)
        self._size = size
        self._gap = gap
        self._hover = -1
        self.setFixedHeight(height)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)

    def set_current(self, index):
        index = max(0, min(len(self._labels) - 1, int(index)))
        if index != self._current:
            self._current = index
            self.update()

    def current(self):
        return self._current

    def _slot_rect(self, index):
        count = max(1, len(self._labels))
        width = self.width() // count
        left = index * width
        return QRect(left, 0, max(1, width - self._gap), self.height())

    def _index_at(self, x):
        count = max(1, len(self._labels))
        width = max(1, self.width() // count)
        index = x // width
        if 0 <= index < len(self._labels):
            if x <= index * width + width - self._gap:
                return index
        return -1

    def mouseMoveEvent(self, event):
        index = self._index_at(int(event.position().x()))
        if index != self._hover:
            self._hover = index
            self.update()

    def leaveEvent(self, event):
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            index = self._index_at(int(event.position().x()))
            if index >= 0 and index != self._current:
                self._current = index
                self.update()
                self.changed.emit(index)
            event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        for index, label in enumerate(self._labels):
            rect = self._slot_rect(index)
            selected = index == self._current
            if selected:
                bg, border, fg = C_SURFACE_HOVER, C_AMBER, C_TEXT
            else:
                bg = C_SURFACE_HOVER if index == self._hover else C_SURFACE_ALT
                border = C_BORDER if index == self._hover else C_BORDER_SOFT
                fg = C_MUTED
            draw_rounded(painter, rect, bg, border, 4)
            draw_text(painter, rect.adjusted(2, 1, -2, -1), label, fg,
                      self._size, selected, False, Qt.AlignCenter)


class SectionLabel(QWidget):
    def __init__(self, title, parent=None):
        super().__init__(parent)
        self._title = title
        self.setFixedHeight(24)

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_text(painter, QRect(2, 0, self.width() - 4, 17), self._title, C_AMBER,
                  9, True, True)
        painter.setPen(QPen(qcolor(C_BORDER_SOFT), 1))
        painter.drawLine(2, 20, self.width() - 2, 20)


class DrauprSlider(QWidget):
    valueChanging = Signal(int)
    valueCommitted = Signal(int)

    def __init__(self, label, lo, hi, value=0, fmt="percent", parent=None):
        super().__init__(parent)
        self._label = label
        self._lo = float(lo)
        self._hi = float(hi)
        self._value = float(value)
        self._fmt = fmt
        self._pressed = False
        self.setFixedHeight(40)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def set_label(self, label):
        self._label = label
        self.update()

    def set_format(self, fmt):
        self._fmt = fmt
        self.update()

    def set_value(self, value):
        lo, hi = self._lo, self._hi
        value = max(lo, min(hi, float(value)))
        if value != self._value:
            self._value = value
        self.update()

    def value(self):
        return self._value

    def _display(self):
        value = self._value
        fmt = self._fmt
        if fmt == "percent":
            return "%d%%" % round(value)
        if fmt == "ior":
            return "%.4f" % value
        if fmt == "times":
            return ("%.4f" % (value / 100.0))[:4] + "x"
        if fmt == "deg":
            return "%d deg" % round(value)
        if fmt == "signed":
            return ("%.4f" % (value / 100.0))[:4]
        if fmt == "kelvin":
            return "%d K" % round(value)
        if fmt == "mm":
            return "%d mm" % round(value)
        if fmt == "plain":
            return "%d" % round(value)
        return "%.3f" % value

    def _track_rect(self):
        return QRect(2, 22, max(1, self.width() - 4), 6)

    def _set_from_x(self, x):
        track = self._track_rect()
        width = max(1, track.width() - 1)
        offset = max(0, min(width, int(x) - track.left()))
        value = self._lo + (self._hi - self._lo) * offset / width
        value = round(value)
        value = max(self._lo, min(self._hi, value))
        if value != self._value:
            self._value = value
            self.update()
            self.valueChanging.emit(int(value))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._pressed = True
            self._set_from_x(event.position().x())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._pressed and self.isEnabled():
            self._set_from_x(event.position().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._pressed:
            self._pressed = False
            self._set_from_x(event.position().x())
            self.valueCommitted.emit(int(self._value))
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        enabled = self.isEnabled()
        label_color = C_TEXT if enabled else C_DIM
        accent = C_AMBER if enabled else C_DIM
        draw_text(painter, QRect(2, 0, self.width() - 80, 19), self._label,
                  label_color, 10, True)
        draw_text(painter, QRect(self.width() // 2, 0, self.width() - self.width() // 2 - 2, 19),
                  self._display(), accent, 10, True, False, Qt.AlignRight | Qt.AlignVCenter)
        track = self._track_rect()
        draw_rounded(painter, track, C_SURFACE_ALT, C_BORDER_SOFT, 3)
        span = self._hi - self._lo
        fraction = 0.0 if span <= 0 else (self._value - self._lo) / span
        fraction = max(0.0, min(1.0, fraction))
        px = track.left() + int(round(fraction * max(1, track.width() - 1)))
        fill = QRect(track.left(), track.top(), max(0, px - track.left()), track.height())
        if fill.width() > 0:
            draw_rounded(painter, fill, accent, accent, 3)
        thumb = QRect(px - 6, 18, 12, 14)
        draw_rounded(painter, thumb, accent, C_AMBER_BRIGHT if enabled else C_BORDER, 3)


class ColorRow(QWidget):
    clicked = Signal()

    def __init__(self, label, parent=None):
        super().__init__(parent)
        self._label = label
        self._color = (0.8, 0.8, 0.8)
        self._hover = False
        self.setFixedHeight(44)
        self.setCursor(Qt.PointingHandCursor)

    def set_color(self, color):
        self._color = tuple(float(c) for c in color[:3])
        self.setToolTip("#%02x%02x%02x" % tuple(
            max(0, min(255, round(c * 255))) for c in self._color))
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        enabled = self.isEnabled()
        bg = C_SURFACE_HOVER if (self._hover and enabled) else C_SURFACE_ALT
        border = C_BORDER if (self._hover and enabled) else C_BORDER_SOFT
        draw_rounded(painter, self.rect(), bg, border, 5)
        draw_text(painter, QRect(10, 0, self.width() - 60, self.height()),
                  self._label, C_TEXT if enabled else C_DIM, 10)
        swatch = QRect(self.width() - 45, 8, 35, self.height() - 16)
        draw_rounded(painter, swatch, tuple(int(round(c * 255)) for c in self._color),
                     C_BORDER, 4)


class FieldRow(QWidget):
    clicked = Signal()

    def __init__(self, label, value="", clickable=False, parent=None):
        super().__init__(parent)
        self._label = label
        self._value = value
        self._clickable = clickable
        self._hover = False
        self.setFixedHeight(38)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)

    def set_value(self, value):
        self._value = value
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._clickable and self.isEnabled():
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        enabled = self.isEnabled()
        bg = C_SURFACE_HOVER if (self._hover and self._clickable and enabled) else C_SURFACE_ALT
        border = C_BORDER if (self._hover and self._clickable and enabled) else C_BORDER_SOFT
        draw_rounded(painter, self.rect(), bg, border, 5)
        draw_text(painter, QRect(10, 0, 78, self.height()), self._label,
                  C_MUTED if enabled else C_DIM, 10)
        right = self.width() - (22 if self._clickable else 10)
        value_rect = QRect(86, 0, max(1, right - 86), self.height())
        draw_text(painter, value_rect, self._value, C_TEXT if enabled else C_DIM,
                  10, True, False, Qt.AlignRight | Qt.AlignVCenter)
        if self._clickable:
            draw_text(painter, QRect(self.width() - 18, 0, 12, self.height()), "v",
                      C_AMBER if enabled else C_DIM, 10, True, False,
                      Qt.AlignCenter)


class MapSlot(QWidget):
    clicked = Signal()

    def __init__(self, label, parent=None):
        super().__init__(parent)
        self._label = label
        self._value = "No map assigned"
        self._has = False
        self._hover = False
        self.setFixedHeight(48)
        self.setCursor(Qt.PointingHandCursor)

    def set_value(self, value, has):
        self._value = value
        self._has = has
        self.setToolTip(value)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        enabled = self.isEnabled()
        bg = C_SURFACE_HOVER if (self._hover and enabled) else C_SURFACE_ALT
        border = C_BORDER if (self._hover and enabled) else C_BORDER_SOFT
        draw_rounded(painter, self.rect(), bg, border, 5)
        draw_text(painter, QRect(10, 5, self.width() - 20, 17), self._label,
                  C_TEXT if enabled else C_DIM, 9, True)
        draw_text(painter, QRect(10, 21, self.width() - 20, 17), self._value,
                  C_GREEN if (self._has and enabled) else C_DIM, 8)


class HeaderBar(QWidget):
    def __init__(self, title, subtitle, parent=None):
        super().__init__(parent)
        self._title = title
        self._subtitle = subtitle
        self.setFixedHeight(52)
        self.pick = DButton("Pick Material", size=9, parent=self)
        self.pick.setFixedHeight(27)
        self.pick.setFixedWidth(134)
        self.pick.setCursor(Qt.PointingHandCursor)

    def set_header(self, title, subtitle):
        self._title = title
        self._subtitle = subtitle
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.pick.setGeometry(max(0, self.width() - 134), 0, 134, 27)

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_text(painter, QRect(0, 1, self.width() - 140, 22), self._title, C_TEXT,
                  13, True)
        draw_text(painter, QRect(0, 25, self.width(), 17), self._subtitle, C_GREEN,
                  9, True, True)
        painter.setPen(QPen(qcolor(C_BORDER_SOFT), 1))
        painter.drawLine(0, 47, self.width(), 47)


class PreviewCard(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = None
        self._name = ""
        self._status = "SCENE MATERIAL"
        self._status_color = C_GREEN
        self.setFixedHeight(250)

    def set_content(self, image, name, status, draft):
        self._image = image
        self._name = name
        self._status = status
        self._status_color = C_AMBER if draft else C_GREEN
        self.update()

    def set_image(self, image):
        self._image = image
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_rounded(painter, self.rect(), C_SURFACE_ALT, C_SURFACE, 5)
        side = min(176, self.width() - 24, self.height() - 66)
        if side > 10 and self._image is not None and not self._image.isNull():
            x = (self.width() - side) // 2
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
            painter.drawImage(QRect(x, 8, side, side), self._image)
        name_y = max(8 + side + 4, 188)
        draw_text(painter, QRect(14, name_y, self.width() - 24, 22), self._name,
                  C_TEXT, 11, True)
        draw_text(painter, QRect(14, name_y + 24, self.width() - 24, 20), self._status,
                  self._status_color, 9, True)


class SearchBox(QWidget):
    textChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self.label = QLabel("SEARCH", self)
        self.label.setStyleSheet(
            "background: transparent; color: #9ba8bc; font-family: 'Cascadia Mono';"
            " font-size: 11px; font-weight: bold;")
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Search materials...")
        self.edit.setStyleSheet(
            "QLineEdit { background: transparent; border: none; color: #f2f5fa;"
            " font-family: 'Segoe UI Variable Text'; font-size: 13px;"
            " selection-background-color: #ff9900; selection-color: #1a1202; }"
            "QLineEdit:focus { border: none; }")
        self.clear_button = QPushButton("X", self)
        self.clear_button.setCursor(Qt.PointingHandCursor)
        self.clear_button.setFixedSize(26, 26)
        self.clear_button.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #c0c9d6;"
            " font-family: 'Segoe UI Variable Text'; font-size: 12px; font-weight: bold; }"
            "QPushButton:hover { color: #f2f5fa; }")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(9, 0, 4, 0)
        layout.setSpacing(0)
        layout.addWidget(self.label)
        self.label.setFixedWidth(48)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.clear_button)
        self.clear_button.hide()
        self.edit.textChanged.connect(self._on_text)
        self.clear_button.clicked.connect(self.clear)

    def _on_text(self, text):
        self.clear_button.setVisible(bool(text))
        self.textChanged.emit(text)

    def clear(self):
        self.edit.clear()
        self.edit.setFocus()

    def set_text(self, text):
        self.edit.blockSignals(True)
        self.edit.setText(text)
        self.edit.blockSignals(False)
        self.clear_button.setVisible(bool(text))

    def text(self):
        return self.edit.text()

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_rounded(painter, self.rect(), C_SURFACE_ALT, C_BORDER_SOFT, 5)


class DropdownButton(QWidget):
    clicked = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._text = text
        self._hover = False
        self.setFixedHeight(32)
        self.setCursor(Qt.PointingHandCursor)

    def set_text(self, text):
        self._text = text
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        bg = C_SURFACE_HOVER if self._hover else C_SURFACE_ALT
        border = C_BORDER if self._hover else C_BORDER_SOFT
        draw_rounded(painter, self.rect(), bg, border, 5)
        draw_text(painter, QRect(12, 0, self.width() - 38, self.height()), self._text,
                  C_TEXT, 9, True)
        draw_text(painter, QRect(self.width() - 24, 0, 16, self.height()), "v",
                  C_AMBER, 11, True, False, Qt.AlignCenter)


class HintLine(QWidget):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._text = text
        self.setFixedHeight(20)

    def set_text(self, text):
        if text != self._text:
            self._text = text
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_text(painter, self.rect(), self._text, C_DIM, 8)


class StatusStrip(QWidget):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._text = text
        self.setFixedHeight(31)

    def set_text(self, text):
        self._text = text
        self.update()

    def setText(self, text):
        self.set_text(text)

    def text(self):
        return self._text

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_rounded(painter, self.rect(), C_SURFACE_ALT, C_BORDER_SOFT, 5)
        draw_text(painter, self.rect().adjusted(10, 1, -10, -1), self._text, C_MUTED, 9)


class PopupList(QWidget):
    picked = Signal(int)

    def __init__(self, items, current, anchor, width, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.items = list(items)
        self.current = int(current)
        self.hover = -1
        self.offset = 0
        self.row_height = 25
        self.visible_rows = min(len(self.items), 20)
        self.setMouseTracking(True)
        self.setFixedSize(max(160, int(width)), self.visible_rows * self.row_height + 8)
        self.move(anchor)
        if self.current >= self.visible_rows:
            self.offset = self.current - self.visible_rows + 1
        self.setCursor(Qt.PointingHandCursor)

    def _row_rect(self, row):
        return QRect(4, 4 + row * self.row_height, self.width() - 8, self.row_height)

    def _row_at(self, point):
        for row in range(self.visible_rows):
            if self._row_rect(row).contains(point):
                index = self.offset + row
                return index if 0 <= index < len(self.items) else -1
        return -1

    def mouseMoveEvent(self, event):
        row = self._row_at(event.position().toPoint())
        if row != self.hover:
            self.hover = row
            self.update()

    def leaveEvent(self, event):
        self.hover = -1
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            row = self._row_at(event.position().toPoint())
            self.hide()
            if row >= 0:
                self.picked.emit(row)
            event.accept()
            return
        if event.button() == Qt.RightButton:
            self.hide()
            event.accept()
            return
        super().mousePressEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            return
        max_offset = max(0, len(self.items) - self.visible_rows)
        self.offset = max(0, min(max_offset, self.offset - (1 if delta > 0 else -1)))
        self.update()
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_rounded(painter, self.rect(), C_SURFACE_ALT, C_BORDER, 5)
        for row in range(self.visible_rows):
            index = self.offset + row
            if index >= len(self.items):
                break
            rect = self._row_rect(row)
            hot = index == self.hover
            selected = index == self.current
            if hot:
                draw_rounded(painter, rect, C_SURFACE_HOVER, C_BORDER_SOFT, 4)
            draw_text(painter, rect.adjusted(8, 0, -8, 0), self.items[index],
                      C_AMBER if selected else C_TEXT, 9, selected or hot, False,
                      Qt.AlignLeft | Qt.AlignVCenter)


class LibraryGrid(QWidget):
    clicked = Signal(int)

    def __init__(self, panel, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.hover_slot = -1
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)

    def _visible_count(self):
        return 9 if self.panel.grid_view else 8

    def _card_rect(self, slot):
        column = slot % 3
        row = slot // 3
        width = self.width()
        available = width
        column_width = max(1, (available - 20) // 3)
        first_row = 22
        row_height = max(80, (self.height() - first_row - 10) // 3)
        top = first_row + row * (row_height + 6)
        bottom = top + row_height
        return QRect(column * (column_width + 10), top, column_width, bottom - top)

    def _list_rect(self, row):
        row_height = 26
        top = 25 + row * row_height
        return QRect(8, top, max(1, self.width() - 16), row_height - 4)

    def _slot_at(self, point):
        if not self.rect().contains(point):
            return -1
        if self.panel.grid_view:
            for slot in range(self._visible_count()):
                if self._card_rect(slot).contains(point):
                    return slot
        else:
            for row in range(self._visible_count()):
                if self._list_rect(row).contains(point):
                    return row
        return -1

    def mouseMoveEvent(self, event):
        slot = self._slot_at(event.position().toPoint())
        if slot != self.hover_slot:
            self.hover_slot = slot
            self.setCursor(Qt.PointingHandCursor if slot >= 0 else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, event):
        self.hover_slot = -1
        self.setCursor(Qt.ArrowCursor)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            slot = self._slot_at(event.position().toPoint())
            if slot >= 0:
                self.clicked.emit(slot)
                event.accept()
                return
        super().mousePressEvent(event)

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            return
        detents = delta / 120.0
        steps = int(detents) if abs(detents) >= 1 else (1 if delta > 0 else -1)
        step_size = 2 if self.panel.grid_view else 3
        self.panel.scroll_library(-steps * step_size)
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_rounded(painter, self.rect(), C_SURFACE_ALT, C_BORDER_SOFT, 6)
        entries = self.panel.library_entries
        offset = self.panel.library_offset
        selected_index = self.panel.grid_selected_index()
        count = len(entries)
        visible = self._visible_count()
        draw_text(painter, QRect(10, 5, 150, 15),
                  "MATERIALS" if self.panel.grid_view else "MATERIAL LIST",
                  C_DIM, 8, True)
        if count > visible:
            first = offset + 1
            last = min(first + visible - 1, count)
            pager = "%d - %d / %d" % (first, last, count)
            draw_text(painter, QRect(self.width() // 2, 4, self.width() - self.width() // 2 - 9, 16),
                      pager, C_DIM, 8, False, True, Qt.AlignRight | Qt.AlignVCenter)
        if self.panel.grid_view:
            for slot in range(visible):
                index = offset + slot
                if index >= count:
                    break
                entry = entries[index]
                card = self._card_rect(slot)
                selected = index == selected_index
                hot = slot == self.hover_slot
                draw_rounded(painter, card,
                             C_SURFACE_HOVER if selected else C_SURFACE,
                             C_AMBER if selected else (C_BORDER if hot else C_BORDER_SOFT), 5)
                diameter = min(110, card.width() - 20, card.height() - 53)
                cx = card.left() + card.width() // 2
                image = self.panel.entry_preview(entry)
                if image is not None:
                    if diameter < 24:
                        diameter = max(0, min(card.width() - 12, card.height() - 46))
                    if diameter > 4:
                        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
                        painter.drawImage(QRect(cx - diameter // 2, card.top() + 4,
                                                diameter, diameter), image)
                draw_text(painter, QRect(card.left() + 8, card.bottom() - 42,
                                         card.width() - 16, 19),
                          entry["name"], C_TEXT, 10, True)
                draw_text(painter, QRect(card.left() + 8, card.bottom() - 23,
                                         card.width() - 16, 18),
                          entry["category"], C_DIM, 9)
        else:
            for row in range(visible):
                index = offset + row
                if index >= count:
                    break
                entry = entries[index]
                rect = self._list_rect(row)
                selected = index == selected_index
                hot = row == self.hover_slot
                draw_rounded(painter, rect,
                             C_SURFACE_HOVER if (selected or hot) else C_SURFACE,
                             C_AMBER if selected else C_BORDER_SOFT, 4)
                size = max(12, rect.height() - 4)
                sphere = QRect(rect.left() + 4, rect.top() + 2, size, size)
                image = self.panel.entry_preview(entry)
                if image is not None:
                    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
                    painter.drawImage(sphere, image)
                else:
                    painter.setRenderHint(QPainter.Antialiasing, True)
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QBrush(qcolor(entry["rgb"])))
                    painter.drawEllipse(sphere)
                draw_text(painter, QRect(rect.left() + 30, rect.top() + 2,
                                         rect.width() - 36, rect.height() - 4),
                          entry["name"], C_TEXT if selected else C_MUTED, 8, selected)


# ---------------------------------------------------------------------------
# Material Studio
# ---------------------------------------------------------------------------

class MaterialStudio(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("drauprWorkspace")
        self.setStyleSheet(WORKSPACE_STYLE)
        self.scene = None
        self.viewport = None
        self.loading = False
        self.mode = "editor"
        self.editor_tab = 0
        self.current_material_name = None
        self.draft = None
        self.channel_values = {}
        self.base_params = None
        self.color_value = (0.8, 0.8, 0.8)
        self.category_index = 0
        self.search_text = ""
        self.grid_view = True
        self.library_offset = 0
        self.selected_library_index = 0
        self.material_signature = None
        self.status_message = ""
        self.library_presets = {}
        self.library_entries = []
        self.sliders = {}
        self.slider_channel = {}
        self.map_slots = {}
        self.network = QNetworkAccessManager(self)
        self.online_catalog = None
        self.online_assets = []
        self.online_state = 0
        self.online_requests = 0
        self.online_download_id = None
        self.online_download_source = None
        self.thumb_pending = set()
        self.thumb_failed = set()
        self.source_index = 0
        self.ambientcg_assets = []
        self.ambientcg_query = ""
        self.ambientcg_state = 0
        self.ambientcg_error = ""
        self.ambientcg_timer = QTimer(self)
        self.ambientcg_timer.setSingleShot(True)
        self.ambientcg_timer.timeout.connect(self._start_ambientcg_search)
        self.setMinimumWidth(330)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._build_ui()
        self._reload_presets()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.watch)
        self.timer.start(400)
        self.refresh()

    # ---- UI construction ----------------------------------------------------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), qcolor(C_SURFACE))

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        self.header = HeaderBar("SCENE EDITOR", "SELECTED MATERIAL")
        self.header.pick.clicked.connect(self.pick_from_face)
        root.addWidget(self.header)

        self.mode_tabs = TabRow(["SCENE EDITOR", "MATERIAL LIBRARY"], 0, height=30, size=9, gap=6)
        self.mode_tabs.changed.connect(self.set_mode)
        root.addWidget(self.mode_tabs)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # ---- Scene editor page ----
        editor_page = QWidget()
        editor_layout = QVBoxLayout(editor_page)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)
        self.editor_scroll = QScrollArea()
        self.editor_scroll.setWidgetResizable(True)
        self.editor_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.editor_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 2, 4, 6)
        body_layout.setSpacing(8)

        self.standalone_button = DButton("OPEN DRAUPR RENDER", size=9)
        self.standalone_button.setFixedHeight(30)
        self.standalone_button.clicked.connect(self.open_standalone)
        body_layout.addWidget(self.standalone_button)

        self.project_field = FieldRow("Project material", "\u2014", clickable=True)
        self.project_field.clicked.connect(self.open_project_menu)
        body_layout.addWidget(self.project_field)

        self.preview_card = PreviewCard()
        body_layout.addWidget(self.preview_card)

        self.editor_tabs = TabRow(["SURFACE", "MAPS", "MAPPING", "ADVANCED"], 0,
                                  height=35, size=8)
        self.editor_tabs.changed.connect(self.set_editor_tab)
        body_layout.addWidget(self.editor_tabs)

        self.editor_stack = QStackedWidget()
        body_layout.addWidget(self.editor_stack)
        body_layout.addStretch(0)
        self._build_surface_page()
        self._build_maps_page()
        self._build_mapping_page()
        self._build_advanced_page()

        self.editor_scroll.setWidget(body)
        editor_layout.addWidget(self.editor_scroll)
        self.stack.addWidget(editor_page)

        # ---- Material library page ----
        library_page = QWidget()
        library_layout = QVBoxLayout(library_page)
        library_layout.setContentsMargins(0, 0, 0, 0)
        library_layout.setSpacing(8)
        self.search_box = SearchBox()
        self.search_box.textChanged.connect(self.search_changed)
        library_layout.addWidget(self.search_box)
        self.source_tabs = TabRow(list(SOURCE_TABS), 0, height=26, size=8, gap=4)
        self.source_tabs.changed.connect(self.pick_source)
        library_layout.addWidget(self.source_tabs)
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(8)
        self.category_button = DropdownButton("All materials")
        self.category_button.clicked.connect(self.open_category_menu)
        filter_row.addWidget(self.category_button, 1)
        self.view_toggle = DButton("TILES", size=8)
        self.view_toggle.setFixedHeight(32)
        self.view_toggle.setFixedWidth(56)
        self.view_toggle.clicked.connect(self.toggle_view)
        filter_row.addWidget(self.view_toggle)
        library_layout.addLayout(filter_row)
        self.grid = LibraryGrid(self)
        self.grid.clicked.connect(self.grid_clicked)
        library_layout.addWidget(self.grid, 1)
        self.apply_button = DButton("SELECT A SCENE TARGET AND LIBRARY MATERIAL", primary=True, size=8)
        self.apply_button.setFixedHeight(36)
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply_draft)
        library_layout.addWidget(self.apply_button)
        self.library_hint = HintLine("Select faces in the model, then choose a material.")
        library_layout.addWidget(self.library_hint)
        self.stack.addWidget(library_page)

        self.status = StatusStrip("Select a material or paint one on the selected faces.")
        root.addWidget(self.status)

    def _page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(8)
        return page, layout

    def _add_slider(self, layout, key, channel, label, lo, hi, fmt):
        slider = DrauprSlider(label, lo, hi, 0, fmt)
        slider.valueChanging.connect(lambda value, k=key: self.slider_changing(k, value))
        slider.valueCommitted.connect(lambda value, k=key: self.slider_committed(k, value))
        self.sliders[key] = slider
        self.slider_channel[key] = channel
        layout.addWidget(slider)
        return slider

    def _build_surface_page(self):
        page, layout = self._page()
        self.color_row = ColorRow("Albedo")
        self.color_row.clicked.connect(self.choose_color)
        layout.addWidget(self.color_row)
        self.finish_field = FieldRow("Finish", "Automatic (from the name)", clickable=True)
        self.finish_field.clicked.connect(self.open_finish_menu)
        layout.addWidget(self.finish_field)
        self._add_slider(layout, "roughness", "roughness", "Roughness", 0, 100, "percent")
        self._add_slider(layout, "metallic", "metallic", "Metallic", 0, 100, "percent")
        self._add_slider(layout, "transmission", "transmission", "Transmission", 0, 100, "percent")
        self._add_slider(layout, "ior", "ior", "IOR", 0, 100, "ior")
        self.surface_model = FieldRow("Surface model", "Principled BSDF", clickable=False)
        layout.addWidget(self.surface_model)
        layout.addWidget(SectionLabel("MORE CHANNELS"))
        self._add_slider(layout, "emission_k", "emission_k", "Emission temperature", 1500, 12000, "kelvin")
        self._add_slider(layout, "coat", "coat", "Varnish coat", 0, 100, "percent")
        self._add_slider(layout, "coat_roughness", "coat_roughness", "Varnish roughness", 0, 100, "percent")
        self._add_slider(layout, "edge_radius", "edge_radius", "Edge rounding", 0, 50, "mm")
        self._add_slider(layout, "sheen", "sheen", "Cloth sheen", 0, 100, "percent")
        self._add_slider(layout, "sheen_roughness", "sheen_roughness", "Sheen roughness", 0, 100, "percent")
        self._add_slider(layout, "translucency", "translucency", "Translucency", 0, 100, "percent")
        self._add_slider(layout, "brushed", "brushed", "Brushed metal", 0, 100, "percent")
        self._add_slider(layout, "thin", "thin", "Thin sheet (0 or 1)", 0, 1, "plain")
        self._add_slider(layout, "own_light", "own_light", "Own light colour (0 or 1)", 0, 1, "plain")
        self.reset_button = DButton("RESET CHANNELS TO FINISH", size=8)
        self.reset_button.setFixedHeight(30)
        self.reset_button.clicked.connect(self.reset_channels)
        layout.addWidget(self.reset_button)
        layout.addStretch(0)
        self.editor_stack.addWidget(page)

    def _build_maps_page(self):
        page, layout = self._page()
        for key, label in (("base", "Base color map"),
                           ("metal_rough", "Metal / roughness map"),
                           ("normal", "Normal map"),
                           ("opacity", "Opacity map"),
                           ("emission", "Emission map")):
            slot = MapSlot(label)
            slot.clicked.connect(lambda k=key: self.choose_map(k))
            self.map_slots[key] = slot
            layout.addWidget(slot)
        self.normal_emission_button = DButton("AUTO EMISSION FROM NORMAL: OFF", size=8)
        self.normal_emission_button.setFixedHeight(34)
        self.normal_emission_button.clicked.connect(self.toggle_normal_emission)
        layout.addWidget(self.normal_emission_button)
        self.normal_emission_hint = HintLine("Flat areas stay dark. Slopes and edges glow. The emission colour tints the light.")
        layout.addWidget(self.normal_emission_hint)
        self._add_slider(layout, "map_roughness", "roughness", "Roughness strength", 0, 100, "percent")
        self._add_slider(layout, "map_bump", "bump", "Bump strength", 0, 100, "percent")
        self.clear_maps_button = DButton("CLEAR ALL TEXTURE MAPS", size=8)
        self.clear_maps_button.setFixedHeight(32)
        self.clear_maps_button.clicked.connect(self.clear_all_maps)
        layout.addWidget(self.clear_maps_button)
        layout.addStretch(0)
        self.editor_stack.addWidget(page)

    def _build_mapping_page(self):
        page, layout = self._page()
        self._add_slider(layout, "scale_x", "scale_x", "Texture scale X", 1, 500, "times")
        self._add_slider(layout, "scale_y", "scale_y", "Texture scale Y", 1, 500, "times")
        self._add_slider(layout, "rotation", "rotation", "Texture rotation", 0, 360, "deg")
        self._add_slider(layout, "offset_u", "offset_u", "Offset U", -100, 100, "signed")
        self._add_slider(layout, "offset_v", "offset_v", "Offset V", -100, 100, "signed")
        self.mapping_hint = HintLine("Assign a base color map to edit its UV mapping.")
        layout.addWidget(self.mapping_hint)
        layout.addStretch(0)
        self.editor_stack.addWidget(page)

    def _build_advanced_page(self):
        page, layout = self._page()
        self._add_slider(layout, "opacity", "opacity", "Opacity", 0, 100, "percent")
        self._add_slider(layout, "emission", "emission", "Emission strength", 0, 500, "times")
        self._add_slider(layout, "specular", "specular", "Specular (opaque)", 0, 100, "percent")
        self.emission_color_row = ColorRow("Emission color")
        self.emission_color_row.clicked.connect(self.choose_emission_color)
        layout.addWidget(self.emission_color_row)
        self.save_button = DButton("SAVE MATERIAL TO MY LIBRARY", size=8)
        self.save_button.setFixedHeight(40)
        self.save_button.clicked.connect(self.save_current_preset)
        layout.addWidget(self.save_button)
        layout.addStretch(0)
        self.editor_stack.addWidget(page)

    # ---- library data -------------------------------------------------------
    def _reload_presets(self):
        presets = {}
        for preset in PRESETS:
            data = _normalize_preset(preset, True)
            presets[data["name"]] = data
        for raw in load_custom_presets():
            data = _normalize_preset(raw, False)
            presets[data["name"]] = data
        self.library_presets = presets

    def _online_display(self, asset):
        return asset.get("source_label", "Online") + " \u00b7 " + asset["name"] + " [" + asset["id"] + "]"

    def _find_online_asset(self, display_name):
        bracket = display_name.rfind(" [")
        if bracket < 0 or not display_name.endswith("]"):
            return None
        asset_id = display_name[bracket + 2:-1]
        prefix = display_name[:bracket]
        for label, assets in (("Poly Haven \u00b7 ", self.online_assets),
                              ("AmbientCG \u00b7 ", self.ambientcg_assets)):
            if not prefix.startswith(label):
                continue
            for asset in assets:
                if asset["id"] == asset_id:
                    return asset
        return None

    def category_display_name(self):
        if self.category_index == -1:
            return "Scene materials"
        if self.category_index == 0:
            return "All materials"
        index = self.category_index - 1
        if 0 <= index < len(CATEGORY_NAMES):
            return CATEGORY_NAMES[index]
        return "All materials"

    def _online_word_match(self, text, token, prefix):
        position = 0
        while True:
            position = text.find(token, position)
            if position < 0:
                return False
            start_ok = position == 0 or not text[position - 1].isalnum()
            if start_ok:
                end = position + len(token)
                if prefix or end >= len(text) or not text[end].isalnum():
                    return True
            position += 1

    def _match_online_assets(self, assets, query, tokens):
        for prefix in (False, True):
            scored = []
            for asset in assets:
                if not all(self._online_word_match(asset["haystack"], token, prefix)
                           for token in tokens):
                    continue
                rank = 4 if prefix else 2
                if asset["nameLower"] == query:
                    rank = 0
                elif all(self._online_word_match(asset["nameLower"], token, prefix)
                         for token in tokens):
                    rank = 3 if prefix else 1
                scored.append((rank, asset))
            if scored:
                scored.sort(key=lambda item: (item[0], item[1]["nameLower"]))
                return [asset for _rank, asset in scored]
        return []

    def online_matches(self):
        if self.category_index == -1:
            return []
        query = self.search_text.casefold()
        tokens = [token for token in query.split() if token]
        want_poly = self.source_index != 2
        want_ambient = self.source_index != 1
        poly = []
        if want_poly and self.online_state == 2:
            if tokens:
                poly = self._match_online_assets(self.online_assets, query, tokens)
            elif self.source_index == 1:
                poly = sorted(self.online_assets, key=lambda asset: asset["nameLower"])
        ambient = []
        if want_ambient and self.ambientcg_state == 2 and self.ambientcg_query == query:
            ambient = sorted(
                self.ambientcg_assets,
                key=lambda asset: (0 if tokens and asset["nameLower"] == query else 1,
                                   asset["nameLower"]))
        poly = poly[:100 if self.source_index == 1 else 50]
        ambient = ambient[:100 if self.source_index == 2 else 50]
        if not ambient:
            return poly[:100]
        if not poly:
            return ambient[:100]
        out = []
        for index in range(max(len(poly), len(ambient))):
            if index < len(poly):
                out.append(poly[index])
            if index < len(ambient):
                out.append(ambient[index])
        return out[:100]

    def library_names(self):
        if not self.bind():
            return []
        query = self.search_text.casefold()
        if self.category_index == -1:
            names = []
            for name in self.scene.materials.keys():
                if not query or query in name.casefold():
                    names.append(name)
            return names
        if self.category_index == 0:
            candidates = list(self.library_presets.values()) if self.source_index == 0 else []
        else:
            index = self.category_index - 1
            category = CATEGORY_NAMES[index] if 0 <= index < len(CATEGORY_NAMES) else ""
            candidates = [preset for preset in self.library_presets.values()
                          if (preset.get("category") or "Custom") == category] \
                if self.source_index == 0 else []
        names = sorted(preset["name"] for preset in candidates
                       if not query or query in preset["name"].casefold())
        for asset in self.online_matches():
            names.append(self._online_display(asset))
        return names

    def _preset_params(self, preset):
        return {
            "baseColor": tuple(preset.get("baseColor") or (0.8, 0.8, 0.8)),
            "metallic": float(preset.get("metallic") or 0.0),
            "roughness": float(preset.get("roughness") if preset.get("roughness") is not None else 0.5),
            "transmission": float(preset.get("transmission") or 0.0),
            "ior": float(preset.get("ior") or 1.5),
            "specular": float(preset.get("specular") if preset.get("specular") is not None else 0.5),
            "emissive": float(preset.get("emissiveStrength") or 0.0),
            "emissiveColor": tuple(preset.get("emissiveColor") or (1.0, 1.0, 1.0)),
            "baseTexture": texture_uri(preset.get("baseColorTexture")),
            "normalTexture": texture_uri(preset.get("normalTexture")),
            "metalRoughTexture": texture_uri(preset.get("metallicRoughnessTexture")),
            "emissionTexture": texture_uri(preset.get("emissionTexture")),
            "roughnessMap": None,
            "metallicMap": None,
            "scale": (float(preset.get("textureScaleX") or 1.0),
                      float(preset.get("textureScaleY") or 1.0)),
            "offset": (float(preset.get("textureOffsetX") or 0.0),
                       float(preset.get("textureOffsetY") or 0.0)),
            "rotation": float(preset.get("textureRotationRadians") or 0.0),
        }

    def _cached_online_maps(self, source, asset_id):
        if source != "ambientcg":
            return None
        from core.material_maps import entry, clean
        folder = ambientcg_folder()
        maps = {}
        for kind, suffix, kwargs in (("normal", "_normal.jpg", {"flip": False}),
                                     ("roughness", "_rough.jpg", {}),
                                     ("metallic", "_metal.jpg", {})):
            path = folder / (asset_id + suffix)
            try:
                if path.is_file() and path.stat().st_size > 0:
                    maps[kind] = entry(kind, path, **kwargs)
            except OSError:
                pass
        return clean(maps)

    def _online_full_ready(self, source, asset_id):
        try:
            cached = online_cache_path(source, asset_id)
            return cached.is_file() and cached.stat().st_size > 0
        except OSError:
            return False

    def _online_params(self, asset):
        source = asset.get("source") or "polyhaven"
        texture_path = str(online_cache_path(source, asset["id"])) if self._online_full_ready(source, asset["id"]) else None
        normal_path = None
        rough_path = None
        metal_path = None
        if source == "ambientcg":
            folder = ambientcg_folder()
            for name, slot in (("_normal.jpg", "normal"), ("_rough.jpg", "rough"),
                               ("_metal.jpg", "metal")):
                candidate = folder / (asset["id"] + name)
                try:
                    if candidate.is_file() and candidate.stat().st_size > 0:
                        if slot == "normal":
                            normal_path = str(candidate)
                        elif slot == "rough":
                            rough_path = str(candidate)
                        else:
                            metal_path = str(candidate)
                except OSError:
                    pass
        return {
            "baseColor": (1.0, 1.0, 1.0) if texture_path else (0.82, 0.80, 0.77),
            "metallic": 1.0 if metal_path else 0.0,
            "roughness": 1.0 if rough_path else 0.65,
            "transmission": 0.0,
            "ior": 1.5,
            "specular": 0.5,
            "emissive": 0.0,
            "emissiveColor": (1.0, 1.0, 1.0),
            "baseTexture": texture_path,
            "normalTexture": normal_path,
            "metalRoughTexture": None,
            "emissionTexture": None,
            "roughnessMap": (rough_path, None) if rough_path else None,
            "metallicMap": (metal_path, None) if metal_path else None,
            "scale": (1.0, 1.0),
            "offset": (0.0, 0.0),
            "rotation": 0.0,
        }

    def _scene_params(self, material, overrides=None):
        from core.finish import effective, kelvin_rgb
        finish = resolved_finish(material)
        values = effective(finish, material.render, material.maps)
        if overrides:
            values.update(overrides)
        data = plugin_state(self.scene)
        emission_colors = data.get("emission_colors") or {}
        mapping = (data.get("mapping") or {}).get(material.name) or {}
        if material.color is not None:
            color_srgb = tuple(float(c) for c in material.color[:3])
        elif (material.texture or {}).get("path"):
            color_srgb = (1.0, 1.0, 1.0)
        else:
            color_srgb = (0.8, 0.8, 0.8)
        linear = tuple(srgb_to_linear(c) for c in color_srgb)
        tex = material.texture or {}
        maps = material.maps or {}
        base_path = tex.get("path")
        sw = float(tex.get("sw", 1.0) or 1.0)
        sh = float(tex.get("sh", 1.0) or 1.0)
        if sw <= 0.001:
            sw = 1.0
        if sh <= 0.001:
            sh = 1.0
        scale = (1.0 / sw, 1.0 / sh) if base_path else (1.0, 1.0)
        offset = (float(mapping.get("u", 0.0)), float(mapping.get("v", 0.0)))
        rotation = math.radians(float(tex.get("rot", 0.0) or 0.0))
        rough_item = maps.get("roughness") or {}
        metal_item = maps.get("metallic") or {}
        normal_item = maps.get("normal") or {}

        def map_path(item):
            return (((item.get("texture") or {}).get("path")) if item else None)

        rough_path = map_path(rough_item)
        metal_path = map_path(metal_item)
        emission_path = (data.get("emission_textures") or {}).get(material.name)
        strength = float(values.get("emission") or 0.0)
        own = float(values.get("own_light") or 0.0) >= 0.5
        if not emission_path and strength > 0.0 and own and base_path:
            emission_path = base_path
        chosen = emission_colors.get(material.name)
        if strength > 0.0:
            if isinstance(chosen, (list, tuple)) and len(chosen) >= 3:
                em_srgb = tuple(float(c) for c in chosen[:3])
            elif own:
                em_srgb = color_srgb
            else:
                em_srgb = tuple(kelvin_rgb(float(values.get("emission_k") or 6500.0)))
            em_linear = tuple(srgb_to_linear(c) for c in em_srgb[:3])
        else:
            em_linear = (0.0, 0.0, 0.0)
        return {
            "baseColor": linear,
            "metallic": float(values.get("metallic", 0.0)),
            "roughness": float(values.get("roughness", 0.5)),
            "transmission": float(values.get("transmission", 0.0)),
            "ior": float(values.get("ior", 1.5)),
            "specular": float(values.get("specular", 0.5)),
            "emissive": strength,
            "emissiveColor": em_linear,
            "baseTexture": base_path,
            "normalTexture": map_path(normal_item),
            "metalRoughTexture": None,
            "emissionTexture": emission_path,
            "roughnessMap": (rough_path, rough_item.get("channel")) if rough_path else None,
            "metallicMap": (metal_path, metal_item.get("channel")) if metal_path else None,
            "scale": scale,
            "offset": offset,
            "rotation": rotation,
        }

    def _draft_params(self, draft):
        from core.finish import effective, kelvin_rgb, resolve
        tex = draft.get("texture") or {}
        maps = draft.get("maps") or {}
        base_path = tex.get("path")
        preview_base = base_path
        finish = resolve(draft.get("finish"), draft.get("name"), base_path, draft.get("opacity"))
        values = effective(finish, draft.get("render"), draft.get("maps"))
        color_srgb = tuple(float(c) for c in (draft.get("color") or (0.8, 0.8, 0.8))[:3])
        linear = tuple(draft.get("linear_color") or
                       tuple(srgb_to_linear(c) for c in color_srgb))
        sw = float(tex.get("sw", 1.0) or 1.0)
        sh = float(tex.get("sh", 1.0) or 1.0)
        if sw <= 0.001:
            sw = 1.0
        if sh <= 0.001:
            sh = 1.0
        scale = (1.0 / sw, 1.0 / sh) if base_path else (1.0, 1.0)
        mapping = draft.get("mapping") or {}
        offset = (float(mapping.get("u", 0.0)), float(mapping.get("v", 0.0)))
        rotation = math.radians(float(tex.get("rot", 0.0) or 0.0))
        rough_item = maps.get("roughness") or {}
        metal_item = maps.get("metallic") or {}
        normal_item = maps.get("normal") or {}

        def map_path(item):
            return (((item.get("texture") or {}).get("path")) if item else None)

        rough_path = map_path(rough_item)
        metal_path = map_path(metal_item)
        emission_path = draft.get("emission")
        strength = float(values.get("emission") or 0.0)
        own = float(values.get("own_light") or 0.0) >= 0.5
        if not emission_path and strength > 0.0 and own and base_path:
            emission_path = base_path
        chosen = draft.get("emission_color")
        if strength > 0.0:
            if chosen:
                em_srgb = tuple(float(c) for c in chosen[:3])
            elif own:
                em_srgb = color_srgb
            else:
                em_srgb = tuple(kelvin_rgb(float(values.get("emission_k") or 6500.0)))
            em_linear = tuple(srgb_to_linear(c) for c in em_srgb[:3])
        else:
            em_linear = (0.0, 0.0, 0.0)
        return {
            "baseColor": linear,
            "metallic": float(values.get("metallic", 0.0)),
            "roughness": float(values.get("roughness", 0.5)),
            "transmission": float(values.get("transmission", 0.0)),
            "ior": float(values.get("ior", 1.5)),
            "specular": float(values.get("specular", 0.5)),
            "emissive": strength,
            "emissiveColor": em_linear,
            "baseTexture": preview_base,
            "normalTexture": map_path(normal_item),
            "metalRoughTexture": None,
            "emissionTexture": emission_path,
            "roughnessMap": (rough_path, rough_item.get("channel")) if rough_path else None,
            "metallicMap": (metal_path, metal_item.get("channel")) if metal_path else None,
            "scale": scale,
            "offset": offset,
            "rotation": rotation,
        }

    def _entry_for_name(self, name):
        if self.category_index == -1:
            material = self.scene.materials.get(name)
            if material is None:
                return None
            params = self._scene_params(material)
            linear = params["baseColor"]
            rgb = tuple(int(round(linear_to_srgb(c) * 255)) for c in linear)
            return {"kind": "scene", "name": name, "category": "Scene material",
                    "preview": params, "rgb": rgb, "material_name": name}
        preset = self.library_presets.get(name)
        if preset is not None:
            linear = tuple(preset.get("baseColor") or (0.8, 0.8, 0.8))
            rgb = tuple(int(round(linear_to_srgb(c) * 255)) for c in linear)
            return {"kind": "preset", "name": name,
                    "category": preset.get("category") or "Custom",
                    "preview": self._preset_params(preset), "rgb": rgb, "preset": preset}
        asset = self._find_online_asset(name)
        if asset is not None:
            return {"kind": "online", "name": name,
                    "category": asset.get("source_label") or "Online",
                    "preview": self._online_params(asset), "rgb": (209, 204, 196),
                    "online_id": asset["id"], "online_label": asset["name"],
                    "online_source": asset.get("source") or "polyhaven",
                    "thumb_url": asset.get("thumb_url") or ""}
        return None

    def _ensure_online_thumbnail(self, source, asset_id, url):
        if not url:
            return
        path = online_thumb_path(source, asset_id)
        try:
            if path.is_file() and path.stat().st_size > 0:
                return
        except OSError:
            pass
        key = (source, asset_id)
        if key in self.thumb_pending or key in self.thumb_failed:
            return
        parsed = QUrl(url)
        allowed = (("acg-media.struffelproductions.com",) if source == "ambientcg"
                   else ("cdn.polyhaven.com", "dl.polyhaven.org"))
        if parsed.scheme() != "https" or parsed.host() not in allowed:
            return
        self.thumb_pending.add(key)

        def loaded(data):
            self.thumb_pending.discard(key)
            try:
                image = QImage.fromData(data)
                if image.isNull():
                    raise ValueError("Invalid thumbnail")
                path.parent.mkdir(parents=True, exist_ok=True)
                pending = path.with_suffix(".tmp.png")
                if not image.convertToFormat(QImage.Format_ARGB32).save(str(pending), "PNG"):
                    raise ValueError("Could not save thumbnail")
                pending.replace(path)
                if self.draft is not None:
                    self.load_editor()
            except (OSError, ValueError):
                self.thumb_failed.add(key)
                return
            self.refresh_library()

        def failed(error):
            self.thumb_pending.discard(key)
            self.thumb_failed.add(key)

        self._fetch(url, loaded, 3 * 1024 * 1024, failed)

    def entry_preview(self, entry):
        params = entry.get("preview")
        if not params:
            return None
        if entry.get("kind") == "online" and entry.get("online_id"):
            source = entry.get("online_source") or "polyhaven"
            asset_id = entry["online_id"]
            self._ensure_online_thumbnail(source, asset_id, entry.get("thumb_url") or "")
            if not self._online_full_ready(source, asset_id):
                image = thumbnail_image(online_thumb_path(source, asset_id), TILE_RES)
                if image is not None:
                    return image
        return preview_image(params, TILE_RES)

    def _draft_preview_image(self, draft, res):
        asset_id = draft.get("online_id")
        if asset_id:
            source = draft.get("online_source") or "polyhaven"
            if not self._online_full_ready(source, asset_id):
                image = thumbnail_image(online_thumb_path(source, asset_id), res)
                if image is not None:
                    return image
        return preview_image(self._draft_params(draft), res)

    def grid_selected_index(self):
        if self.category_index == -1 or self.draft is not None:
            return self.selected_library_index
        return -1

    # ---- state --------------------------------------------------------------
    def bind(self):
        viewport = self.app.viewport
        if viewport is None or getattr(viewport, "scene", None) is None:
            return False
        if viewport is not self.viewport or viewport.scene is not self.scene:
            self.viewport, self.scene = viewport, viewport.scene
            self.current_material_name = None
            self.draft = None
            self.selected_library_index = 0
            self.library_offset = 0
            self.material_signature = None
        return True

    def execute(self, command):
        self.viewport.history.execute(command)
        self.viewport.update()

    def material_names(self):
        if not self.bind():
            return []
        return list(self.scene.materials.keys())

    def current_name(self):
        if not self.bind():
            return None
        names = self.material_names()
        if self.current_material_name in names:
            return self.current_material_name
        self.current_material_name = names[0] if names else None
        return self.current_material_name

    def current_material(self):
        if not self.bind():
            return None
        name = self.current_name()
        if not name:
            return None
        return self.scene.materials.get(name)

    def selected_faces(self):
        from core.mesh import Face
        if not self.bind():
            return []
        return [face for face in self.scene.selection if isinstance(face, Face)]

    def _selection_targets(self):
        from core.group import Group
        from core.mesh import Face
        if not self.bind():
            return [], []
        faces = [item for item in self.scene.selection if isinstance(item, Face)]
        groups = [item for item in self.scene.selection if isinstance(item, Group)]
        return faces, groups

    def _material_name_for(self, draft, material):
        base = " ".join(str(draft.get("material_name") or draft.get("name") or
                            "Library Material").split())[:60] or "Library Material"
        existing = self.scene.materials.get(base)
        if existing is None:
            return base
        try:
            same = existing.same_recipe(material) and existing.finish == material.finish
        except Exception:
            same = False
        if same:
            return base
        number = 2
        while "%s (%d)" % (base, number) in self.scene.materials:
            number += 1
        return "%s (%d)" % (base, number)

    def _arm_paint_bucket(self, name):
        material = self.scene.materials.get(name)
        window = getattr(self.app, "window", None)
        if window is None and self.viewport is not None:
            window = self.viewport.window()
        if material is None or window is None or not hasattr(window, "_activate_tool"):
            return False
        try:
            from tools.paint import PaintTool
        except ImportError:
            return False
        PaintTool.current_is_default = False
        PaintTool.current_texture_plane = None
        if material.texture:
            PaintTool.current_texture = dict(material.texture)
        else:
            PaintTool.current_texture = None
            PaintTool.current_color = tuple(material.color or (1.0, 1.0, 1.0))
        PaintTool.current_opacity = material.opacity
        PaintTool.current_material = material
        window._activate_tool("paint")
        tray = getattr(window, "tray", None)
        sync = getattr(getattr(tray, "materials", None), "sync_from_paint", None)
        if callable(sync):
            sync()
        return True

    def set_status(self, text):
        self.status_message = text or ""
        self.status.set_text(self.status_message or "Select a material or paint one on the selected faces.")
        hint = self.status_message or "Select faces, then choose a material. With no selection, Apply arms the paint bucket."
        self.library_hint.set_text(hint)

    def watch(self):
        if not self.bind():
            return
        try:
            names = tuple(self.material_names())
            records = json.dumps(material_records(self.scene), sort_keys=True)
            signature = (id(self.scene), names, records)
        except Exception:
            return
        if signature != self.material_signature:
            self.material_signature = signature
            self.refresh()

    def refresh(self):
        if not self.bind():
            return
        names = self.material_names()
        if self.current_material_name not in names:
            self.current_material_name = names[0] if names else None
        self.load_editor()
        self.refresh_library()

    # ---- mode and tabs ------------------------------------------------------
    def set_mode(self, index):
        self.mode = "editor" if index == 0 else "library"
        self.stack.setCurrentIndex(0 if self.mode == "editor" else 1)
        if self.mode == "editor":
            self.header.set_header("SCENE EDITOR", "SELECTED MATERIAL")
            self.status.setVisible(True)
            self.load_editor()
        else:
            self.header.set_header("MATERIAL LIBRARY", "BROWSE MATERIALS")
            self.status.setVisible(False)
            self.refresh_library()

    def set_editor_tab(self, index):
        self.editor_tab = int(index)
        self.editor_stack.setCurrentIndex(self.editor_tab)

    # ---- editor state -------------------------------------------------------
    def load_editor(self):
        if not self.bind():
            return
        self.loading = True
        try:
            if self.draft is not None:
                draft = self.draft
                params = self._draft_params(draft)
                self.base_params = params
                image = self._draft_preview_image(draft, CARD_RES)
                self.preview_card.set_content(image, draft.get("name") or "Library material",
                                              "LIBRARY MATERIAL - EDIT BEFORE APPLYING", True)
                color_srgb = tuple(draft.get("color") or (0.8, 0.8, 0.8))
                self.color_value = color_srgb
                self.color_row.set_color(color_srgb)
                self.finish_field.set_value(self._finish_label(draft.get("finish")))
                self.load_channel_values(draft.get("finish"), draft.get("render"),
                                         draft.get("maps"), draft.get("name"),
                                         (draft.get("texture") or {}).get("path"),
                                         draft.get("opacity"), draft.get("emission"))
                self.opacity_value = float(draft.get("opacity") if draft.get("opacity") is not None else 1.0)
                self.mapping_state(draft.get("texture"), draft.get("mapping") or {})
                emission_color = self._draft_emission_color(draft)
                self.emission_color_row.set_color(emission_color)
                for key, slot_key in (("base", "base"), ("metal_rough", "metal_rough"),
                                      ("normal", "normal"), ("opacity", "opacity"),
                                      ("emission", "emission")):
                    self._set_map_slot(slot_key, self._draft_map_path(draft, key))
                self._set_normal_emission_button(bool(draft.get("emission_from_normal")))
                self.save_button.setEnabled(False)
                self.set_controls_enabled(True)
                self.project_field.set_value(self.current_name() or "\u2014")
            else:
                material = self.current_material()
                if material is None:
                    self.base_params = None
                    self.preview_card.set_content(None, "No material selected",
                                                  "SCENE MATERIAL", False)
                    self.project_field.set_value("\u2014")
                    self.color_row.set_color((0.8, 0.8, 0.8))
                    self.finish_field.set_value("Automatic (from the name)")
                    self._set_normal_emission_button(False)
                    self.set_controls_enabled(False)
                    self.save_button.setEnabled(False)
                    return
                from core.finish import CHANNELS, effective
                finish = resolved_finish(material)
                values = effective(finish, material.render, material.maps)
                params = self._scene_params(material)
                self.base_params = params
                image = preview_image(params, CARD_RES)
                self.preview_card.set_content(image, material.name,
                                              "PROJECT OVERRIDE" if material.render else "SCENE MATERIAL",
                                              False)
                color = material.color or (0.8, 0.8, 0.8)
                self.color_value = tuple(float(c) for c in color[:3])
                if material.texture is not None and material.texture.get("tint"):
                    tint = material.texture.get("tint")
                    if isinstance(tint, (list, tuple)) and len(tint) >= 3:
                        self.color_value = tuple(float(c) for c in tint[:3])
                self.color_row.set_color(self.color_value)
                self.finish_field.set_value(self._finish_label(material.finish))
                self.channel_values = {key: float(values.get(key, 0.0)) for key in CHANNELS}
                self.load_channel_values(material.finish, material.render, material.maps,
                                         material.name, (material.texture or {}).get("path"),
                                         material.opacity, self._emission_path(material.name))
                self.opacity_value = float(material.opacity if material.opacity is not None else 1.0)
                data = plugin_state(self.scene)
                mapping = (data.get("mapping") or {}).get(material.name) or {}
                self.mapping_state(material.texture, mapping)
                self.emission_color_row.set_color(self._scene_emission_color(material))
                self._set_map_slot("base", (material.texture or {}).get("path"))
                maps = material.maps or {}
                rough_path = (((maps.get("roughness") or {}).get("texture") or {}).get("path"))
                metal_path = (((maps.get("metallic") or {}).get("texture") or {}).get("path"))
                self._set_map_slot("metal_rough", rough_path or metal_path)
                self._set_map_slot("normal", (((maps.get("normal") or {}).get("texture") or {}).get("path")))
                self._set_map_slot("opacity", (((maps.get("opacity") or {}).get("texture") or {}).get("path")))
                self._set_map_slot("emission", self._emission_path(material.name))
                self._set_normal_emission_button(
                    bool((data.get("emission_from_normal") or {}).get(material.name)))
                self.save_button.setEnabled(True)
                self.set_controls_enabled(True)
                self.project_field.set_value(material.name)
        finally:
            self.loading = False

    def _finish_label(self, finish):
        from core.finish import LABELS
        if finish is None:
            return "Automatic (from the name)"
        return LABELS.get(finish, str(finish))

    def _emission_path(self, name):
        data = plugin_state(self.scene)
        return (data.get("emission_textures") or {}).get(name)

    def _scene_emission_color(self, material):
        from core.finish import effective, kelvin_rgb
        data = plugin_state(self.scene)
        chosen = (data.get("emission_colors") or {}).get(material.name)
        if isinstance(chosen, (list, tuple)) and len(chosen) >= 3:
            return tuple(float(c) for c in chosen[:3])
        values = effective(resolved_finish(material), material.render, material.maps)
        if float(values.get("emission") or 0.0) <= 0.0:
            return (0.0, 0.0, 0.0)
        if float(values.get("own_light") or 0.0) >= 0.5:
            return tuple(float(c) for c in (material.color or (0.8, 0.8, 0.8))[:3])
        return tuple(kelvin_rgb(float(values.get("emission_k") or 6500.0)))

    def _draft_emission_color(self, draft):
        chosen = draft.get("emission_color")
        if chosen:
            return tuple(float(c) for c in chosen[:3])
        from core.finish import effective, kelvin_rgb, resolve
        tex = draft.get("texture") or {}
        finish = resolve(draft.get("finish"), draft.get("name"), tex.get("path"), draft.get("opacity"))
        values = effective(finish, draft.get("render"), draft.get("maps"))
        if float(values.get("emission") or 0.0) <= 0.0:
            return (0.0, 0.0, 0.0)
        if float(values.get("own_light") or 0.0) >= 0.5:
            return tuple(draft.get("color") or (0.8, 0.8, 0.8))
        return tuple(kelvin_rgb(float(values.get("emission_k") or 6500.0)))

    def load_channel_values(self, finish, render, maps, name, path, opacity, emission_path):
        from core.finish import CHANNELS, effective, resolve
        resolved = resolve(finish, name, path, opacity)
        values = effective(resolved, render, maps)
        self.channel_values = {key: float(values.get(key, 0.0)) for key in CHANNELS}
        normal = bool((maps or {}).get("normal"))
        self._set_slider("roughness", self.channel_values.get("roughness", 0.5) * 100.0)
        self._set_slider("map_roughness", self.channel_values.get("roughness", 0.5) * 100.0)
        self._set_slider("metallic", self.channel_values.get("metallic", 0.0) * 100.0)
        self._set_slider("transmission", self.channel_values.get("transmission", 0.0) * 100.0)
        ior = self.channel_values.get("ior", 1.5)
        self._set_slider("ior", (ior - 1.0) * 50.0)
        opacity_value = float(opacity if opacity is not None else 1.0)
        self._set_slider("opacity", opacity_value * 100.0)
        self._set_slider("emission", min(500.0, self.channel_values.get("emission", 0.0) * 100.0))
        self._set_slider("specular", self.channel_values.get("specular", 0.5) * 100.0)
        bump = self.channel_values.get("bump", 1.0 if normal else 0.0)
        self._set_slider("map_bump", bump * 100.0)
        self._set_slider("emission_k", self.channel_values.get("emission_k", 6500.0))
        self._set_slider("coat", self.channel_values.get("coat", 0.0) * 100.0)
        self._set_slider("coat_roughness", self.channel_values.get("coat_roughness", 0.0) * 100.0)
        self._set_slider("edge_radius", self.channel_values.get("edge_radius", 0.0) * 1000.0)
        self._set_slider("sheen", self.channel_values.get("sheen", 0.0) * 100.0)
        self._set_slider("sheen_roughness", self.channel_values.get("sheen_roughness", 0.5) * 100.0)
        self._set_slider("translucency", self.channel_values.get("translucency", 0.0) * 100.0)
        self._set_slider("brushed", self.channel_values.get("brushed", 0.0) * 100.0)
        self._set_slider("thin", self.channel_values.get("thin", 0.0))
        self._set_slider("own_light", self.channel_values.get("own_light", 0.0))
        self._update_map_strength_sliders()

    def _update_map_strength_sliders(self):
        self._set_slider("map_roughness", self.channel_values.get("roughness", 0.5) * 100.0)
        self._set_slider("map_bump", self.channel_values.get("bump", 0.0) * 100.0)

    def _set_slider(self, key, value):
        slider = self.sliders.get(key)
        if slider is not None:
            slider.set_value(value)

    def mapping_state(self, texture, mapping):
        tex = texture or {}
        has_texture = bool(tex.get("path"))
        sw = float(tex.get("sw", 1.0) or 1.0)
        sh = float(tex.get("sh", 1.0) or 1.0)
        rot = float(tex.get("rot", 0.0) or 0.0)
        self._set_slider("scale_x", sw * 100.0)
        self._set_slider("scale_y", sh * 100.0)
        self._set_slider("rotation", rot)
        self._set_slider("offset_u", float(mapping.get("u", 0.0)) * 100.0)
        self._set_slider("offset_v", float(mapping.get("v", 0.0)) * 100.0)
        for key in ("scale_x", "scale_y", "rotation"):
            self.sliders[key].setEnabled(has_texture)
        self.mapping_hint.setVisible(not has_texture)

    def _set_map_slot(self, kind, path):
        slot = self.map_slots.get(kind)
        if slot is None:
            return
        if path:
            name = Path(str(path)).name
            try:
                exists = Path(str(path)).is_file()
            except OSError:
                exists = False
            slot.set_value(name if exists else name + " (missing)", True)
        else:
            slot.set_value("No map assigned", False)

    def _draft_map_path(self, draft, kind):
        maps = draft.get("maps") or {}
        tex = draft.get("texture") or {}
        if kind == "base":
            return tex.get("path")
        if kind == "metal_rough":
            rough = (((maps.get("roughness") or {}).get("texture") or {}).get("path"))
            metal = (((maps.get("metallic") or {}).get("texture") or {}).get("path"))
            return rough or metal
        if kind == "normal":
            return (((maps.get("normal") or {}).get("texture") or {}).get("path"))
        if kind == "opacity":
            return (((maps.get("opacity") or {}).get("texture") or {}).get("path"))
        if kind == "emission":
            return draft.get("emission")
        return None

    def set_controls_enabled(self, enabled):
        self.color_row.setEnabled(enabled)
        self.finish_field.setEnabled(enabled)
        self.emission_color_row.setEnabled(enabled)
        for slider in self.sliders.values():
            slider.setEnabled(enabled)
        for slot in self.map_slots.values():
            slot.setEnabled(enabled)
        self.normal_emission_button.setEnabled(enabled)
        self.clear_maps_button.setEnabled(enabled)
        self.reset_button.setEnabled(enabled)
        if enabled:
            tex = None
            if self.draft is not None:
                tex = self.draft.get("texture")
            else:
                material = self.current_material()
                tex = material.texture if material else None
            has_texture = bool(tex and tex.get("path"))
            for key in ("scale_x", "scale_y", "rotation"):
                self.sliders[key].setEnabled(has_texture)
            self.mapping_hint.setVisible(not has_texture)

    # ---- slider edits -------------------------------------------------------
    def _raw_channel_value(self, key, value):
        channel = self.slider_channel.get(key, key)
        if channel == "ior":
            return 1.0 + 2.0 * float(value) / 100.0
        if channel == "emission":
            return float(value) / 100.0
        if channel in ("thin", "own_light"):
            return float(value)
        if channel == "edge_radius":
            return float(value) / 1000.0
        if channel == "emission_k":
            return float(value)
        return float(value) / 100.0

    def slider_changing(self, key, value):
        if self.loading:
            return
        if self.mode != "editor":
            return
        channel = self.slider_channel.get(key, key)
        if channel in ("scale_x", "scale_y", "rotation", "offset_u", "offset_v"):
            self._mapping_changing(key, value)
            return
        if channel == "opacity":
            raw = float(value) / 100.0
            if self.draft is not None:
                self.draft["opacity"] = None if raw >= 0.999 else raw
                self._refresh_draft_preview(DRAG_RES)
            else:
                params = deepcopy(self.base_params) if self.base_params else None
                if params is not None:
                    params["alpha"] = raw
                    self.preview_card.set_image(preview_image(params, DRAG_RES))
            return
        raw = self._raw_channel_value(key, value)
        channel = self.slider_channel.get(key)
        if channel is None:
            # Duplicate slider key such as map_roughness / map_bump.
            channel = "roughness" if key == "map_roughness" else "bump"
        self.channel_values[channel] = raw
        # Sync the twin slider.
        if channel == "roughness":
            for twin in ("roughness", "map_roughness"):
                if twin != key:
                    self._set_slider(twin, value)
        if channel == "bump":
            self._set_slider("map_bump", value)
        if self.draft is not None:
            self._update_draft_channel(channel, raw)
            self._refresh_draft_preview(DRAG_RES)
        else:
            params = deepcopy(self.base_params) if self.base_params else None
            if params is None:
                return
            if channel == "roughness":
                params["roughness"] = raw
            elif channel == "metallic":
                params["metallic"] = raw
            elif channel == "transmission":
                params["transmission"] = raw
            elif channel == "ior":
                params["ior"] = raw
            elif channel == "specular":
                params["specular"] = raw
            elif channel == "emission":
                params["emissive"] = raw
            self.preview_card.set_image(preview_image(params, DRAG_RES))

    def _mapping_changing(self, key, value):
        if self.draft is not None:
            draft = self.draft
            tex = dict(draft.get("texture") or {})
            mapping = dict(draft.get("mapping") or {"u": 0.0, "v": 0.0})
            if key == "scale_x":
                if not tex.get("path"):
                    return
                tex["sw"] = float(value) / 100.0
                draft["texture"] = tex
            elif key == "scale_y":
                if not tex.get("path"):
                    return
                tex["sh"] = float(value) / 100.0
                draft["texture"] = tex
            elif key == "rotation":
                if not tex.get("path"):
                    return
                tex["rot"] = float(value)
                draft["texture"] = tex
            elif key == "offset_u":
                mapping["u"] = float(value) / 100.0
                draft["mapping"] = mapping
            elif key == "offset_v":
                mapping["v"] = float(value) / 100.0
                draft["mapping"] = mapping
            self._refresh_draft_preview(DRAG_RES)
            return
        params = deepcopy(self.base_params) if self.base_params else None
        if params is None:
            return
        material = self.current_material()
        tex = dict((material.texture or {}) if material else {})
        mapping = params.get("offset") or (0.0, 0.0)
        if key == "scale_x":
            if not tex.get("path"):
                return
            tex["sw"] = float(value) / 100.0
            params["scale"] = (1.0 / max(0.001, tex["sw"]),
                               1.0 / max(0.001, tex.get("sh", 1.0) or 1.0))
        elif key == "scale_y":
            if not tex.get("path"):
                return
            tex["sh"] = float(value) / 100.0
            params["scale"] = (1.0 / max(0.001, tex.get("sw", 1.0) or 1.0),
                               1.0 / max(0.001, tex["sh"]))
        elif key == "rotation":
            if not tex.get("path"):
                return
            params["rotation"] = math.radians(float(value))
        elif key == "offset_u":
            params["offset"] = (float(value) / 100.0, float(mapping[1]))
        elif key == "offset_v":
            params["offset"] = (float(mapping[0]), float(value) / 100.0)
        self.preview_card.set_image(preview_image(params, DRAG_RES))

    def slider_committed(self, key, value):
        if self.loading:
            return
        if self.mode != "editor":
            return
        channel = self.slider_channel.get(key, key)
        if self.draft is not None:
            self.load_editor()
            return
        material = self.current_material()
        if material is None:
            return
        try:
            if channel in ("scale_x", "scale_y", "rotation"):
                if not material.texture:
                    self.set_status("The material has no picture to map.")
                    self.load_editor()
                    return
                from core.history import EditTexturedMaterialCommand
                tex = dict(material.texture)
                sw = float(self.sliders["scale_x"].value()) / 100.0
                sh = float(self.sliders["scale_y"].value()) / 100.0
                rot = float(self.sliders["rotation"].value())
                tint = tex.get("tint")
                mode = int(tex.get("tint_mode") or 0)
                self.execute(EditTexturedMaterialCommand(
                    material.name, tint if tint else None, mode, (sw, sh, rot)))
                self.set_status("Tile size updated.")
            elif channel in ("offset_u", "offset_v"):
                from core.history import SetPluginDataCommand
                data = plugin_state(self.scene)
                mapping = data.setdefault("mapping", {})
                u = float(self.sliders["offset_u"].value()) / 100.0
                v = float(self.sliders["offset_v"].value()) / 100.0
                if abs(u) < 1e-6 and abs(v) < 1e-6:
                    mapping.pop(material.name, None)
                else:
                    mapping[material.name] = {"u": u, "v": v}
                if not mapping:
                    data.pop("mapping", None)
                self.execute(SetPluginDataCommand("draupr", data or None))
                self.set_status("")
            elif channel == "opacity":
                from core.history import SetMaterialOpacityCommand
                raw = float(value) / 100.0
                self.execute(SetMaterialOpacityCommand(
                    material.name, None if raw >= 0.999 else raw))
                self.set_status("")
            else:
                self._commit_channel(material, channel, value)
        except Exception as error:
            self.set_status(f"Material change failed: {error}")
        self.refresh()

    def _commit_channel(self, material, channel, value):
        from core.finish import CHANNELS, clean, effective
        from core.history import SetMaterialRenderCommand
        raw = self._raw_channel_value(
            next((k for k, ch in self.slider_channel.items() if ch == channel), channel), value)
        if channel == "roughness" and "roughness" in self.slider_channel:
            raw = float(value) / 100.0
        self.channel_values[channel] = raw
        finish = resolved_finish(material)
        base = effective(finish, None, material.maps)
        overrides = {}
        for name, (lo, hi) in CHANNELS.items():
            current = float(self.channel_values.get(name, base.get(name, lo)))
            current = min(hi, max(lo, current))
            if abs(current - float(base.get(name, current))) > 1e-6:
                overrides[name] = current
        finish_value = material.finish if material.finish else finish
        self.execute(SetMaterialRenderCommand(
            material.name, finish_value, overrides or None))

    def _update_draft_channel(self, channel, raw):
        from core.finish import clean, effective, resolve
        draft = self.draft
        tex = draft.get("texture") or {}
        finish = resolve(draft.get("finish"), draft.get("name"), tex.get("path"),
                         draft.get("opacity"))
        base = effective(finish, None, draft.get("maps"))
        render = dict(draft.get("render") or {})
        base_value = float(base.get(channel, raw))
        if abs(raw - base_value) > 1e-6:
            render[channel] = raw
        else:
            render.pop(channel, None)
        draft["render"] = clean(render)
        self.channel_values[channel] = raw

    def _refresh_draft_preview(self, res):
        if self.draft is None:
            return
        params = self._draft_params(self.draft)
        self.base_params = params
        self.preview_card.set_image(self._draft_preview_image(self.draft, res))

    # ---- color, finish, project menus --------------------------------------
    def choose_color(self):
        if self.draft is not None:
            initial = QColor.fromRgbF(*self.color_value)
            color = QColorDialog.getColor(initial, self, "Choose material colour")
            if not color.isValid():
                return
            rgb = (color.redF(), color.greenF(), color.blueF())
            self.draft["color"] = rgb
            self.draft["linear_color"] = tuple(srgb_to_linear(c) for c in rgb)
            self.color_value = rgb
            self.color_row.set_color(rgb)
            self._refresh_draft_preview(CARD_RES)
            return
        material = self.current_material()
        if material is None:
            return
        initial = QColor.fromRgbF(*self.color_value)
        color = QColorDialog.getColor(initial, self, "Choose material colour")
        if not color.isValid():
            return
        rgb = (color.redF(), color.greenF(), color.blueF())
        try:
            if material.texture:
                from core.history import EditTexturedMaterialCommand
                self.execute(EditTexturedMaterialCommand(material.name, rgb, 0))
            else:
                from core.history import RestampMaterialCommand
                self.execute(RestampMaterialCommand(material.name, replace(material, color=rgb)))
        except Exception as error:
            self.set_status(f"Colour change failed: {error}")
        self.refresh()

    def choose_emission_color(self):
        if self.draft is not None:
            current = self.draft.get("emission_color") or (0.0, 0.0, 0.0)
            initial = QColor.fromRgbF(*current)
            color = QColorDialog.getColor(initial, self, "Choose emission colour")
            if not color.isValid():
                return
            rgb = (color.redF(), color.greenF(), color.blueF())
            self.draft["emission_color"] = rgb
            self.emission_color_row.set_color(rgb)
            self._refresh_draft_preview(DRAG_RES)
            return
        material = self.current_material()
        if material is None:
            return
        current = self._scene_emission_color(material)
        initial = QColor.fromRgbF(*current)
        color = QColorDialog.getColor(initial, self, "Choose emission colour")
        if not color.isValid():
            return
        rgb = (color.redF(), color.greenF(), color.blueF())
        try:
            from core.history import SetPluginDataCommand
            data = plugin_state(self.scene)
            colors = data.setdefault("emission_colors", {})
            colors[material.name] = [float(c) for c in rgb]
            self.execute(SetPluginDataCommand("draupr", data or None))
        except Exception as error:
            self.set_status(f"Emission colour change failed: {error}")
        self.refresh()

    def finish_options(self):
        from core.finish import GROUPS, LABELS
        items = [("Automatic (from the name)", None)]
        for group_title, finishes in GROUPS:
            for finish in finishes:
                items.append((f"{group_title} \u00b7 {LABELS[finish]}", finish))
        return items

    def open_finish_menu(self):
        if not self.isEnabled():
            return
        options = self.finish_options()
        current_finish = self.draft.get("finish") if self.draft is not None else \
            (self.current_material().finish if self.current_material() else None)
        labels = [label for label, _value in options]
        current = 0
        for index, (_label, value) in enumerate(options):
            if value == current_finish:
                current = index
                break
        anchor = self.finish_field.mapToGlobal(QPoint(0, self.finish_field.height()))
        popup = PopupList(labels, current, anchor, self.finish_field.width(), self)
        popup.picked.connect(lambda index: self.pick_finish(options[index][1]))
        popup.show()

    def pick_finish(self, value):
        if self.draft is not None:
            self.draft["finish"] = value
            self.load_editor()
            return
        material = self.current_material()
        if material is None:
            return
        try:
            from core.history import SetMaterialFinishCommand
            self.execute(SetMaterialFinishCommand(material.name, value))
        except Exception as error:
            self.set_status(f"Finish change failed: {error}")
        self.refresh()

    def open_project_menu(self):
        names = self.material_names()
        if not names:
            self.set_status("No named material in the model yet. Apply a material to a face first.")
            return
        current = self.current_name()
        index = names.index(current) if current in names else 0
        anchor = self.project_field.mapToGlobal(QPoint(0, self.project_field.height()))
        popup = PopupList(names, index, anchor, self.project_field.width(), self)
        popup.picked.connect(self.pick_project_material)
        popup.show()

    def pick_project_material(self, index):
        names = self.material_names()
        if 0 <= index < len(names):
            self.current_material_name = names[index]
            self.draft = None
            self.set_status(f"Editing \u201c{names[index]}\u201d.")
            self.refresh()

    def pick_from_face(self):
        faces = self.selected_faces()
        if not faces:
            self.set_status("Select a face in the model first.")
            return
        attrs = faces[0].attrs
        name = attrs.get("mat")
        if name and name in self.scene.materials:
            self.current_material_name = name
            self.draft = None
            self.set_status(f"Selected material \u201c{name}\u201d from the face.")
            self.refresh()
            return
        self.set_status("The selected face has no named material. Apply a material first.")

    def reset_channels(self):
        if self.draft is not None:
            self.draft["render"] = None
            self.load_editor()
            return
        material = self.current_material()
        if material is None:
            return
        try:
            from core.history import SetMaterialRenderCommand
            finish_value = material.finish if material.finish else resolved_finish(material)
            self.execute(SetMaterialRenderCommand(material.name, finish_value, None))
            self.set_status("Channels reset to the finish.")
        except Exception as error:
            self.set_status(f"Reset failed: {error}")
        self.refresh()

    # ---- maps ---------------------------------------------------------------
    def _set_normal_emission_button(self, active):
        self.normal_emission_button.setText(
            "AUTO EMISSION FROM NORMAL: " + ("ON" if active else "OFF"))

    def _normal_path_for(self, material=None):
        if self.draft is not None:
            maps = self.draft.get("maps") or {}
            return (((maps.get("normal") or {}).get("texture") or {}).get("path"))
        if material is None:
            material = self.current_material()
        if material is None:
            return None
        return (((material.maps or {}).get("normal") or {}).get("texture") or {}).get("path")

    def _apply_normal_emission_draft(self):
        draft = self.draft
        if draft is None:
            return False
        normal = self._normal_path_for()
        if not normal:
            return False
        emission = normal_to_emission_map(normal)
        if not emission:
            return False
        from core.finish import clean as clean_render, effective, resolve
        draft["emission"] = emission
        draft["emission_from_normal"] = True
        tex = draft.get("texture") or {}
        finish = resolve(draft.get("finish"), draft.get("name"), tex.get("path"), draft.get("opacity"))
        base = effective(finish, None, draft.get("maps"))
        render = dict(draft.get("render") or {})
        if float(render.get("emission", base.get("emission", 0.0)) or 0.0) <= 0.0:
            render["emission"] = 2.0
        render["own_light"] = 1.0
        draft["render"] = clean_render(render)
        return True

    def _apply_normal_emission_scene(self, material):
        normal = self._normal_path_for(material)
        if not normal:
            return False
        emission = normal_to_emission_map(normal)
        if not emission:
            return False
        from core.finish import effective
        from core.history import CompoundCommand, SetMaterialRenderCommand, SetPluginDataCommand
        data = plugin_state(self.scene)
        emissions = dict(data.get("emission_textures") or {})
        emissions[material.name] = emission
        data["emission_textures"] = emissions
        flags = dict(data.get("emission_from_normal") or {})
        flags[material.name] = True
        data["emission_from_normal"] = flags
        values = effective(resolved_finish(material), material.render, material.maps)
        render = dict(material.render or {})
        if float(render.get("emission", values.get("emission", 0.0)) or 0.0) <= 0.0:
            render["emission"] = 2.0
        render["own_light"] = 1.0
        finish = material.finish if material.finish else resolved_finish(material)
        self.execute(CompoundCommand([
            SetPluginDataCommand("draupr", data),
            SetMaterialRenderCommand(material.name, finish, render),
        ]))
        return True

    def toggle_normal_emission(self):
        if self.draft is not None:
            draft = self.draft
            if draft.get("emission_from_normal"):
                draft["emission_from_normal"] = False
                emission = draft.get("emission")
                if emission:
                    try:
                        if Path(str(emission)).parent == emission_folder():
                            draft["emission"] = None
                    except OSError:
                        pass
                self.set_status("Automatic emission from the normal map is off.")
                self.load_editor()
                self._refresh_draft_preview(CARD_RES)
                return
            if not self._normal_path_for():
                self.set_status("Assign a normal map first.")
                self.load_editor()
                return
            if self._apply_normal_emission_draft():
                self.set_status("Made an emission map from the normal map. Flat areas stay dark; slopes glow.")
            else:
                self.set_status("Could not make an emission map from the normal map.")
            self.load_editor()
            self._refresh_draft_preview(CARD_RES)
            return
        material = self.current_material()
        if material is None:
            return
        data = plugin_state(self.scene)
        flags = dict(data.get("emission_from_normal") or {})
        if flags.get(material.name):
            flags.pop(material.name, None)
            if flags:
                data["emission_from_normal"] = flags
            else:
                data.pop("emission_from_normal", None)
            emissions = dict(data.get("emission_textures") or {})
            emission = emissions.get(material.name)
            if emission:
                try:
                    if Path(str(emission)).parent == emission_folder():
                        emissions.pop(material.name, None)
                except OSError:
                    pass
            if emissions:
                data["emission_textures"] = emissions
            else:
                data.pop("emission_textures", None)
            try:
                from core.history import SetPluginDataCommand
                self.execute(SetPluginDataCommand("draupr", data or None))
                self.set_status("Automatic emission from the normal map is off.")
            except Exception as error:
                self.set_status(f"Emission option failed: {error}")
            self.refresh()
            return
        if not self._normal_path_for(material):
            self.set_status("Assign a normal map first.")
            self.load_editor()
            return
        try:
            if self._apply_normal_emission_scene(material):
                self.set_status("Made an emission map from the normal map. Flat areas stay dark; slopes glow.")
            else:
                self.set_status("Could not make an emission map from the normal map.")
        except Exception as error:
            self.set_status(f"Emission option failed: {error}")
        self.refresh()

    def _ask_image(self, title):
        path, _ = QFileDialog.getOpenFileName(self, title, "", IMAGE_FILTER)
        return path

    def choose_map(self, key):
        if self.draft is not None:
            self._choose_draft_map(key)
            return
        material = self.current_material()
        if material is None:
            return
        if key == "emission":
            path = self._ask_image("Choose emission map")
            if not path:
                return
            try:
                from core.history import (CompoundCommand, SetMaterialRenderCommand,
                                          SetPluginDataCommand)
                data = plugin_state(self.scene)
                emissions = data.setdefault("emission_textures", {})
                emissions[material.name] = str(Path(path))
                flags = dict(data.get("emission_from_normal") or {})
                flags.pop(material.name, None)
                if flags:
                    data["emission_from_normal"] = flags
                else:
                    data.pop("emission_from_normal", None)
                finish = material.finish if material.finish else resolved_finish(material)
                render = dict(material.render or {})
                if float(render.get("emission", 0.0)) <= 0.0:
                    render["emission"] = 2.0
                render.setdefault("own_light", 1.0)
                self.execute(CompoundCommand([
                    SetPluginDataCommand("draupr", data),
                    SetMaterialRenderCommand(material.name, finish, render),
                ]))
                self.set_status("")
            except Exception as error:
                self.set_status(f"Emission map failed: {error}")
            self.refresh()
            return
        path = self._ask_image("Choose " + {
            "base": "base color map",
            "metal_rough": "metal / roughness map",
            "normal": "normal map",
            "opacity": "opacity map",
        }.get(key, "map"))
        if not path:
            return
        try:
            self._set_scene_map(material, key, path)
            if key == "normal":
                data = plugin_state(self.scene)
                if (data.get("emission_from_normal") or {}).get(material.name):
                    fresh = self.current_material()
                    if fresh is not None:
                        self._apply_normal_emission_scene(fresh)
            self.set_status("")
        except Exception as error:
            self.set_status(f"Map change failed: {error}")
        self.refresh()

    def _set_scene_map(self, material, key, path):
        from core.history import (ReplaceMaterialImageCommand, RestampMaterialCommand,
                                  SetMaterialMapsCommand, SetMaterialRenderCommand)
        from core.material_maps import clean, cut_out, entry
        if key == "base":
            if material.texture:
                self.execute(ReplaceMaterialImageCommand(material.name, path))
            else:
                texture = {"path": str(Path(path)), "sw": 1.0, "sh": 1.0}
                self.execute(RestampMaterialCommand(
                    material.name, replace(material, texture=texture)))
            return
        if key == "opacity":
            from core import material_maps
            maps = deepcopy(material.maps or {})
            base = (material.texture or {}).get("path")
            if not base and material.color is not None:
                base = material_maps.plain_picture(material.color)
            if not base:
                raise ValueError("Add a base colour or picture before the opacity map.")
            cut = cut_out(base, path, flip=False)
            if not cut:
                raise ValueError("The opacity map could not be applied.")
            maps["opacity"] = entry("opacity", path)
            maps["opacity"]["texture"]["base"] = base
            self.execute(SetMaterialMapsCommand(
                material.name, cut, material.finish, material.render, clean(maps)))
            return
        maps = deepcopy(material.maps or {})
        if key == "metal_rough":
            maps["roughness"] = entry("roughness", path, flip=False, channel="g")
            maps["metallic"] = entry("metallic", path, flip=False, channel="b")
        elif key == "normal":
            maps["normal"] = entry("normal", path, flip=False)
        self.execute(SetMaterialRenderCommand(
            material.name, material.finish, material.render, clean(maps)))

    def _choose_draft_map(self, key):
        if key == "emission":
            path = self._ask_image("Choose emission map")
            if not path:
                return
            self.draft["emission"] = str(Path(path))
            self.draft["emission_from_normal"] = False
            from core.finish import clean, effective, resolve
            tex = self.draft.get("texture") or {}
            finish = resolve(self.draft.get("finish"), self.draft.get("name"),
                             tex.get("path"), self.draft.get("opacity"))
            base = effective(finish, None, self.draft.get("maps"))
            render = dict(self.draft.get("render") or {})
            if float(render.get("emission", base.get("emission", 0.0)) or 0.0) <= 0.0:
                render["emission"] = 2.0
            render["own_light"] = 1.0
            self.draft["render"] = clean(render)
            self._set_map_slot("emission", self.draft["emission"])
            self._refresh_draft_preview(CARD_RES)
            self.load_editor()
            return
        path = self._ask_image("Choose " + {
            "base": "base color map",
            "metal_rough": "metal / roughness map",
            "normal": "normal map",
            "opacity": "opacity map",
        }.get(key, "map"))
        if not path:
            return
        from core.material_maps import clean, entry
        if key == "base":
            tex = dict(self.draft.get("texture") or {"sw": 1.0, "sh": 1.0})
            tex["path"] = str(Path(path))
            self.draft["texture"] = tex
        else:
            maps = deepcopy(self.draft.get("maps") or {})
            if key == "metal_rough":
                maps["roughness"] = entry("roughness", path, flip=False, channel="g")
                maps["metallic"] = entry("metallic", path, flip=False, channel="b")
            elif key == "normal":
                maps["normal"] = entry("normal", path, flip=False)
            elif key == "opacity":
                maps["opacity"] = entry("opacity", path, flip=False)
            self.draft["maps"] = clean(maps)
            if key == "normal" and self.draft.get("emission_from_normal"):
                self._apply_normal_emission_draft()
        self._set_map_slot(key, self._draft_map_path(self.draft, key))
        self.load_editor()

    def clear_all_maps(self):
        if self.draft is not None:
            self.draft["texture"] = None
            self.draft["maps"] = None
            self.draft["emission"] = None
            self.draft["emission_from_normal"] = False
            self.load_editor()
            return
        material = self.current_material()
        if material is None:
            return
        try:
            from core.history import CompoundCommand, RestampMaterialCommand, SetPluginDataCommand
            data = plugin_state(self.scene)
            emissions = data.get("emission_textures") or {}
            emissions.pop(material.name, None)
            if emissions:
                data["emission_textures"] = emissions
            else:
                data.pop("emission_textures", None)
            flags = data.get("emission_from_normal") or {}
            flags.pop(material.name, None)
            if flags:
                data["emission_from_normal"] = flags
            else:
                data.pop("emission_from_normal", None)
            mapping = data.get("mapping") or {}
            mapping.pop(material.name, None)
            if mapping:
                data["mapping"] = mapping
            else:
                data.pop("mapping", None)
            updated = replace(material, texture=None, maps=None)
            self.execute(CompoundCommand([
                RestampMaterialCommand(material.name, updated),
                SetPluginDataCommand("draupr", data or None),
            ]))
            self.set_status("Cleared all texture maps.")
        except Exception as error:
            self.set_status(f"Clear maps failed: {error}")
        self.refresh()

    # ---- library page -------------------------------------------------------
    def refresh_library(self):
        if not self.bind():
            return
        names = self.library_names()
        visible = 9 if self.grid_view else 8
        max_offset = max(0, len(names) - visible)
        self.library_offset = max(0, min(self.library_offset, max_offset))
        if names:
            self.selected_library_index = max(0, min(self.selected_library_index, len(names) - 1))
        else:
            self.selected_library_index = 0
        entries = []
        for name in names:
            entry = self._entry_for_name(name)
            if entry is not None:
                entries.append(entry)
        self.library_entries = entries
        self.category_button.set_text(self.category_display_name())
        self.view_toggle.setText("TILES" if self.grid_view else "LIST")
        apply_enabled = bool(self.scene is not None and self.draft is not None)
        faces, groups = self._selection_targets() if self.scene is not None else ([], [])
        selected_count = len(faces) + len(groups)
        if self.draft is None:
            label = "SELECT A LIBRARY MATERIAL TO APPLY"
        elif selected_count:
            label = ("PAINT SELECTED FACES WITH THIS MATERIAL" if not groups
                     else "PAINT %d SELECTED ITEMS WITH THIS MATERIAL" % selected_count)
        else:
            label = "USE PAINT BUCKET: CLICK FACES TO APPLY"
        self.apply_button.setText(label)
        self.apply_button.setEnabled(apply_enabled)
        if self.category_index != -1 and self.source_index == 2:
            if self.ambientcg_state == 1:
                hint = "Searching AmbientCG materials..."
            elif self.ambientcg_state == 3:
                hint = "AmbientCG unavailable: %s" % (self.ambientcg_error or "request failed")
            elif self.ambientcg_state == 2:
                hint = "AmbientCG: %d materials." % len(self.ambientcg_assets)
            else:
                hint = self.status_message
        else:
            hint = self.status_message
        if not hint:
            hint = "Select faces, then choose a material. With no selection, Apply arms the paint bucket."
        self.library_hint.set_text(hint)
        self.grid.update()

    def scroll_library(self, delta):
        names = self.library_names()
        visible = 9 if self.grid_view else 8
        max_offset = max(0, len(names) - visible)
        self.library_offset = max(0, min(max_offset, self.library_offset + delta))
        self.grid.update()

    def _reset_ambientcg(self):
        self.ambientcg_timer.stop()
        self.ambientcg_assets = []
        self.ambientcg_query = ""
        self.ambientcg_state = 0
        self.ambientcg_error = ""

    def _wants_ambientcg(self):
        return self.category_index != -1 and self.source_index in (0, 2) and (
            bool(self.search_text.strip()) or self.source_index == 2)

    def search_changed(self, text):
        self.search_text = text or ""
        self.selected_library_index = 0
        self.library_offset = 0
        self.thumb_failed.clear()
        self._reset_ambientcg()
        if self.category_index != -1:
            if self.source_index != 2:
                self.ensure_online_catalog()
            if self._wants_ambientcg():
                self.ambientcg_timer.start(350)
            names = self.library_names()
            if names:
                self.select_library_draft(names[0])
            else:
                self.draft = None
        self.refresh_library()
        if self.mode == "editor":
            self.load_editor()

    def open_category_menu(self):
        current_item = self.category_index + 1
        anchor = self.category_button.mapToGlobal(QPoint(0, self.category_button.height()))
        popup = PopupList(list(CATEGORY_MENU_ITEMS), current_item, anchor,
                          max(220, self.category_button.width()), self)
        popup.picked.connect(self.pick_category)
        popup.show()

    def pick_category(self, item_index):
        if item_index < 0 or item_index >= len(CATEGORY_MENU_ITEMS):
            return
        self.category_index = max(-1, min(len(CATEGORY_NAMES), item_index - 1))
        self.library_offset = 0
        self.thumb_failed.clear()
        self._reset_ambientcg()
        if self.category_index == -1:
            self.draft = None
            names = self.library_names()
            current = self.current_name()
            if current in names:
                self.selected_library_index = names.index(current)
            else:
                self.selected_library_index = 0
            visible = 9
            self.library_offset = max(0, self.selected_library_index - visible + 1)
        else:
            self.selected_library_index = 0
            if self.source_index != 2:
                self.ensure_online_catalog()
            if self._wants_ambientcg():
                self.ambientcg_timer.start(350)
            names = self.library_names()
            if names:
                self.select_library_draft(names[0])
            else:
                self.draft = None
        self.refresh_library()

    def pick_source(self, index):
        self.source_index = max(0, min(len(SOURCE_LABELS) - 1, int(index)))
        self.library_offset = 0
        self.selected_library_index = 0
        self.thumb_failed.clear()
        self.set_status("")
        self._reset_ambientcg()
        if self.category_index != -1:
            if self.source_index != 2:
                self.ensure_online_catalog()
            if self._wants_ambientcg():
                self.ambientcg_timer.start(20 if self.source_index == 2 else 150)
            names = self.library_names()
            if names:
                self.select_library_draft(names[0])
            else:
                self.draft = None
        self.refresh_library()
        if self.mode == "editor":
            self.load_editor()

    def toggle_view(self):
        self.grid_view = not self.grid_view
        self.library_offset = 0
        self.refresh_library()

    def grid_clicked(self, slot):
        names = self.library_names()
        index = self.library_offset + slot
        if index < 0 or index >= len(names):
            return
        self.selected_library_index = index
        if self.category_index == -1:
            self.current_material_name = names[index]
            self.draft = None
            self.set_status("")
        else:
            self.select_library_draft(names[index])
            self.set_status("")
        self.refresh_library()
        if self.mode == "editor":
            self.load_editor()

    def select_library_draft(self, name):
        preset = self.library_presets.get(name)
        if preset is not None:
            look = look_from_preset(preset)
            self.draft = {
                "name": preset["name"],
                "color": look["color"],
                "linear_color": look["linear_color"],
                "finish": look["finish"],
                "render": dict(look["render"] or {}),
                "texture": deepcopy(look["texture"]),
                "maps": deepcopy(look["maps"]),
                "opacity": look["opacity"],
                "emission": look["emission"],
                "emission_color": look["emission_color"],
                "mapping": dict(look["mapping"] or {"u": 0.0, "v": 0.0}),
                "material_name": preset["name"],
                "online_id": None,
                "online_source": None,
            }
            return
        asset = self._find_online_asset(name)
        if asset is None:
            return
        source = asset.get("source") or "polyhaven"
        cached = online_cache_path(source, asset["id"])
        texture = None
        try:
            if cached.is_file() and cached.stat().st_size > 0:
                texture = {"path": str(cached), "sw": 1.0, "sh": 1.0}
        except OSError:
            texture = None
        maps = self._cached_online_maps(source, asset["id"])
        roughness = 1.0 if maps and "roughness" in maps else 0.65
        metallic = 1.0 if maps and "metallic" in maps else 0.0
        linear = (1.0, 1.0, 1.0)
        color = tuple(linear_to_srgb(c) for c in linear)
        self.draft = {
            "name": name,
            "color": color,
            "linear_color": linear,
            "finish": "satin",
            "render": {"metallic": metallic, "roughness": roughness},
            "texture": texture,
            "maps": maps,
            "opacity": None,
            "emission": None,
            "emission_color": None,
            "mapping": {"u": 0.0, "v": 0.0},
            "material_name": asset["name"],
            "online_id": asset["id"],
            "online_source": source,
        }

    # ---- apply draft --------------------------------------------------------
    def apply_draft(self):
        if not self.bind():
            return
        if self.draft is None:
            self.set_status("Select a library material first.")
            return
        online_id = self.draft.get("online_id")
        online_source = self.draft.get("online_source") or "polyhaven"
        if online_id:
            cached = online_cache_path(online_source, online_id)
            try:
                ready = cached.is_file() and cached.stat().st_size > 0
            except OSError:
                ready = False
            if not ready:
                self.start_online_download(online_source, online_id)
                return
            if not (self.draft.get("texture") or {}).get("path"):
                self.draft["texture"] = {"path": str(cached), "sw": 1.0, "sh": 1.0}
            if online_source == "ambientcg" and not self.draft.get("maps"):
                cached_maps = self._cached_online_maps(online_source, online_id)
                if cached_maps:
                    self.draft["maps"] = cached_maps
        try:
            from core.history import (CompoundCommand, RestampMaterialCommand,
                                      SetFaceColorCommand, SetFaceMaterialTagCommand,
                                      SetFaceOpacityCommand, SetFaceTextureCommand,
                                      SetGroupMaterialCommand, SetPluginDataCommand)
            from core.materials import Material
            from core import material_maps
            draft = self.draft
            if draft.get("emission_from_normal"):
                self._apply_normal_emission_draft()
            color = draft.get("color")
            color = tuple(float(c) for c in color[:3]) if color is not None else None
            texture = deepcopy(draft.get("texture"))
            maps = deepcopy(draft.get("maps"))
            opacity = draft.get("opacity")
            finish = draft.get("finish")
            render = draft.get("render") or None
            if maps:
                base = (texture or {}).get("path")
                if not base:
                    picture = material_maps.plain_picture(color or (0.8, 0.8, 0.8))
                    if picture:
                        texture = {"path": picture, "sw": 1.0, "sh": 1.0}
                        base = picture
                opacity_map = maps.get("opacity")
                if opacity_map and base:
                    mask = ((opacity_map.get("texture") or {}).get("path"))
                    if mask:
                        cut = material_maps.cut_out(base, mask,
                                                   flip=bool(opacity_map.get("flip")))
                        if cut:
                            texture["path"] = cut
                            opacity_map["texture"]["base"] = base
            placeholder = Material("Material", color=color, texture=texture, opacity=opacity,
                                   finish=finish, render=render,
                                   maps=material_maps.clean(maps))
            name = self._material_name_for(draft, placeholder)
            new_material = replace(placeholder, name=name)
            data = plugin_state(self.scene)
            emissions = dict(data.get("emission_textures") or {})
            emission = draft.get("emission")
            if emission:
                emissions[name] = str(emission)
            else:
                emissions.pop(name, None)
            if emissions:
                data["emission_textures"] = emissions
            else:
                data.pop("emission_textures", None)
            flags = dict(data.get("emission_from_normal") or {})
            if draft.get("emission_from_normal"):
                flags[name] = True
            else:
                flags.pop(name, None)
            if flags:
                data["emission_from_normal"] = flags
            else:
                data.pop("emission_from_normal", None)
            colors = dict(data.get("emission_colors") or {})
            if draft.get("emission_color"):
                colors[name] = [float(c) for c in draft["emission_color"][:3]]
            else:
                colors.pop(name, None)
            if colors:
                data["emission_colors"] = colors
            else:
                data.pop("emission_colors", None)
            mapping = dict(data.get("mapping") or {})
            mv = draft.get("mapping") or {}
            if abs(float(mv.get("u", 0.0))) > 1e-6 or abs(float(mv.get("v", 0.0))) > 1e-6:
                mapping[name] = {"u": float(mv.get("u", 0.0)), "v": float(mv.get("v", 0.0))}
            else:
                mapping.pop(name, None)
            if mapping:
                data["mapping"] = mapping
            else:
                data.pop("mapping", None)
            faces, groups = self._selection_targets()
            commands = []
            if name in self.scene.materials:
                commands.append(RestampMaterialCommand(name, new_material))
            else:
                commands.append(SetFaceMaterialTagCommand([], name, new_material))
            if faces:
                if new_material.texture:
                    commands.append(SetFaceTextureCommand(faces, dict(new_material.texture)))
                else:
                    commands.append(SetFaceColorCommand(
                        faces, tuple(new_material.color or (0.8, 0.8, 0.8))))
                    commands.append(SetFaceTextureCommand(faces, None))
                commands.append(SetFaceOpacityCommand(faces, new_material.opacity))
                commands.append(SetFaceMaterialTagCommand(faces, name, new_material))
            for group in groups:
                commands.append(SetGroupMaterialCommand(group, new_material.face_attrs()))
            commands.append(SetPluginDataCommand("draupr", data or None))
            self.execute(CompoundCommand(commands) if len(commands) > 1 else commands[0])
            painted = len(faces) + len(groups)
            self.current_material_name = name
            self.draft = None
            self.editor_tab = 0
            self.editor_tabs.set_current(0)
            self.editor_stack.setCurrentIndex(0)
            if painted:
                word = "face" if painted == 1 else "faces"
                self.set_status("Painted %d selected %s with %s." % (painted, word, name))
            elif self._arm_paint_bucket(name):
                self.set_status("Paint bucket ready: click faces to paint %s." % name)
            else:
                self.set_status("Added material %s. Use the Paint tool to paint faces." % name)
        except Exception as error:
            self.set_status(f"Material apply failed: {error}")
        self.refresh()

    # ---- save preset --------------------------------------------------------
    def save_current_preset(self):
        if self.draft is not None:
            self.set_status("Apply the library draft to a scene material before saving it.")
            return
        material = self.current_material()
        if material is None:
            self.set_status("Select a material to save as a preset first.")
            return
        name, ok = QInputDialog.getText(self, "Save Material Preset",
                                        "Name this material preset:", text=material.name)
        name = " ".join(str(name or "").split())[:60]
        if not ok or not name:
            return
        from core.finish import effective, kelvin_rgb
        values = effective(resolved_finish(material), material.render, material.maps)
        color_srgb = tuple(float(c) for c in (material.color or (1.0, 1.0, 1.0))[:3])
        color_linear = [srgb_to_linear(c) for c in color_srgb]
        data = plugin_state(self.scene)
        emission_strength = float(values.get("emission", 0.0))
        if emission_strength > 0.0:
            chosen = (data.get("emission_colors") or {}).get(material.name)
            if isinstance(chosen, (list, tuple)) and len(chosen) >= 3:
                em_srgb = tuple(float(c) for c in chosen[:3])
            elif float(values.get("own_light") or 0.0) >= 0.5:
                em_srgb = color_srgb
            else:
                em_srgb = tuple(kelvin_rgb(float(values.get("emission_k") or 6500.0)))
            emissive_color = [srgb_to_linear(c) for c in em_srgb[:3]]
        else:
            emissive_color = [0.0, 0.0, 0.0]
        assets = library_folder() / "assets"

        def localize(path):
            if not path:
                return None
            try:
                source = Path(str(path))
                if not source.is_file():
                    return str(path)
                assets.mkdir(parents=True, exist_ok=True)
                key = hashlib.md5(str(path).encode("utf-8")).hexdigest()[:16]
                destination = assets / (key + "_" + source.name)
                if not destination.is_file():
                    shutil.copy2(source, destination)
                return str(destination)
            except OSError:
                return str(path)

        tex = material.texture or {}
        maps = material.maps or {}
        base_path = localize(tex.get("path"))
        normal_path = localize((((maps.get("normal") or {}).get("texture") or {}).get("path")))
        packed_path = localize((((maps.get("roughness") or {}).get("texture") or {}).get("path")))
        if not packed_path:
            packed_path = localize((((maps.get("metallic") or {}).get("texture") or {}).get("path")))
        emission_path = localize(self._emission_path(material.name))
        mapping = (data.get("mapping") or {}).get(material.name) or {}
        sw = float(tex.get("sw", 1.0) or 1.0)
        sh = float(tex.get("sh", 1.0) or 1.0)
        scale_x = (1.0 / sw) if sw > 0.001 else 1.0
        scale_y = (1.0 / sh) if sh > 0.001 else 1.0
        rotation = math.radians(float(tex.get("rot", 0.0) or 0.0))

        def tex_json(path, color_space):
            if not path:
                return {}
            return {"uri": str(path), "colorSpace": color_space,
                    "scale": [scale_x, scale_y],
                    "offset": [float(mapping.get("u", 0.0)), float(mapping.get("v", 0.0))],
                    "rotationRadians": rotation}

        preset = {
            "name": name,
            "description": "Saved from the Draupr scene material editor",
            "baseColor": color_linear,
            "metallic": float(values.get("metallic", 0.0)),
            "roughness": float(values.get("roughness", 0.5)),
            "transmission": float(values.get("transmission", 0.0)),
            "ior": float(values.get("ior", 1.5)),
            "specular": float(values.get("specular", 0.5)),
            "opacity": float(material.opacity if material.opacity is not None else 1.0),
            "emissiveStrength": emission_strength,
            "emissiveColor": emissive_color,
            "textureScaleX": scale_x,
            "textureScaleY": scale_y,
            "textureOffsetX": float(mapping.get("u", 0.0)),
            "textureOffsetY": float(mapping.get("v", 0.0)),
            "textureRotationRadians": rotation,
            "baseColorTexture": tex_json(base_path, "srgb") if base_path else {},
            "metallicRoughnessTexture": tex_json(packed_path, "linear") if packed_path else {},
            "normalTexture": tex_json(normal_path, "linear") if normal_path else {},
            "emissionTexture": tex_json(emission_path, "srgb") if emission_path else {},
        }
        try:
            save_custom_preset(preset)
        except OSError as error:
            QMessageBox.warning(self, "Save Material Preset", f"Could not save the preset: {error}")
            return
        self._reload_presets()
        self.category_index = 1 + CATEGORY_NAMES.index("Custom")
        names = self.library_names()
        if name in names:
            self.selected_library_index = names.index(name)
            visible = 9 if self.grid_view else 8
            self.library_offset = max(0, self.selected_library_index - visible + 1)
            self.select_library_draft(name)
        self.set_status("Saved material preset to your local library")
        self.refresh_library()
        if self.mode == "editor":
            self.load_editor()

    # ---- Online library: Poly Haven and AmbientCG ---------------------------
    def _fetch(self, url, callback, limit, on_error=None):
        self.online_requests += 1
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"User-Agent", b"DrauprRenderer-IngeTrazo/0.2")
        request.setTransferTimeout(30000)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        reply = self.network.get(request)
        reply.downloadProgress.connect(
            lambda received, total: reply.abort() if max(received, total) > limit else None)

        def finished():
            try:
                if reply.error() != QNetworkReply.NetworkError.NoError:
                    raise ValueError(reply.errorString())
                payload = bytes(reply.readAll())
                if len(payload) > limit:
                    raise ValueError("Download exceeds the size limit.")
                callback(payload)
            except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
                if on_error is not None:
                    on_error(error)
                else:
                    self._download_failed(error)
            finally:
                reply.deleteLater()
                self.online_requests -= 1
                self.refresh_library()

        reply.finished.connect(finished)

    def _catalog_failed(self, error):
        self.online_state = 3
        self.set_status(f"Poly Haven unavailable: {error}")

    def ensure_online_catalog(self):
        if self.category_index == -1 or self.source_index == 2 or self.online_state != 0:
            return
        self.online_state = 1
        self.set_status("Loading Poly Haven materials...")
        self._fetch("https://api.polyhaven.com/assets?t=textures",
                    self._load_catalog, 8 * 1024 * 1024, self._catalog_failed)

    def _load_catalog(self, data):
        catalog = json.loads(data)
        assets = []
        for asset_id, entry in catalog.items():
            if not re.fullmatch(r"[a-zA-Z0-9_-]+", asset_id):
                continue
            label = asset_id
            if isinstance(entry, dict) and isinstance(entry.get("name"), str) and entry["name"]:
                label = entry["name"]
            searchable = asset_id.replace("-", " ").replace("_", " ") + " " + label
            if isinstance(entry, dict):
                for key in ("categories", "tags", "category", "attributes"):
                    if key in entry:
                        searchable += " " + json.dumps(entry[key])
            thumb_url = ""
            if isinstance(entry, dict):
                raw_thumb = entry.get("thumbnail_url")
                if isinstance(raw_thumb, str) and raw_thumb:
                    candidate = raw_thumb.split("?", 1)[0] + "?width=256&height=256"
                    parsed_thumb = QUrl(candidate)
                    if parsed_thumb.scheme() == "https" and parsed_thumb.host() in (
                            "cdn.polyhaven.com", "dl.polyhaven.org"):
                        thumb_url = candidate
            assets.append({
                "id": asset_id,
                "name": label,
                "source": "polyhaven",
                "source_label": "Poly Haven",
                "nameLower": label.casefold(),
                "haystack": searchable.casefold(),
                "thumb_url": thumb_url,
            })
        self.online_catalog = catalog
        self.online_assets = assets
        self.online_state = 2
        self.set_status("Online library ready: Poly Haven %d, AmbientCG %d" %
                        (len(assets), len(self.ambientcg_assets)))
        names = self.library_names()
        if self.category_index != -1 and names:
            if self.draft is None or self.selected_library_index >= len(names):
                self.selected_library_index = 0
                self.library_offset = 0
                self.select_library_draft(names[0])
        self.refresh_library()

    def _start_ambientcg_search(self):
        if not self._wants_ambientcg():
            return
        query = self.search_text.strip()
        from urllib.parse import quote_plus
        key = query.casefold()
        self.ambientcg_query = key
        self.ambientcg_state = 1
        self.ambientcg_error = ""
        self.set_status("Searching AmbientCG materials...")
        url = ("https://ambientcg.com/api/v2/full_json?type=Material&sort=Popular"
               "&limit=80&include=downloadData")
        if query:
            url += "&q=" + quote_plus(query)
        self._fetch(url, lambda data, q=key: self._load_ambientcg(q, data),
                    8 * 1024 * 1024,
                    lambda error, q=key: self._ambientcg_failed(q, error))

    def _ambientcg_failed(self, query, error):
        if query != self.ambientcg_query:
            return
        self.ambientcg_state = 3
        self.ambientcg_error = str(error)
        self.set_status("AmbientCG unavailable: %s" % error)

    def _load_ambientcg(self, query, data):
        if query != self.ambientcg_query:
            return
        result = json.loads(data)
        assets = []
        for item in result.get("foundAssets") or []:
            if not isinstance(item, dict):
                continue
            asset_id = str(item.get("assetId") or "")
            if not re.fullmatch(r"[A-Za-z0-9]+", asset_id):
                continue
            label = str(item.get("displayName") or asset_id).strip() or asset_id
            tags = " ".join(str(tag) for tag in (item.get("tags") or []) if tag)
            category = str(item.get("displayCategory") or item.get("category") or "")
            searchable = " ".join((asset_id, label, category, tags))
            download_url = ""
            folders = item.get("downloadFolders") or {}
            default = folders.get("default") if isinstance(folders, dict) else None
            categories = (default or {}).get("downloadFiletypeCategories") if isinstance(default, dict) else None
            zips = (categories or {}).get("zip") if isinstance(categories, dict) else None
            downloads = (zips or {}).get("downloads") if isinstance(zips, dict) else None
            for download in downloads or []:
                if not isinstance(download, dict):
                    continue
                if str(download.get("attribute") or "").upper() != "1K-JPG":
                    continue
                candidate = download.get("fullDownloadPath") or download.get("downloadLink") or ""
                if not isinstance(candidate, str) or not candidate:
                    continue
                url = QUrl(candidate)
                if url.scheme() == "https" and url.host() in ("ambientcg.com", "www.ambientcg.com"):
                    download_url = url.toString()
                    break
            if not download_url:
                download_url = "https://ambientcg.com/get?file=" + asset_id + "_1K-JPG.zip"
            thumb_url = ""
            previews = item.get("previewImage")
            if isinstance(previews, dict):
                for key in ("256-PNG", "256-JPG-FFFFFF", "256-JPG-242424", "256-JPG-000000"):
                    candidate = previews.get(key)
                    if not isinstance(candidate, str) or not candidate:
                        continue
                    parsed_thumb = QUrl(candidate)
                    if parsed_thumb.scheme() == "https" and parsed_thumb.host() in (
                            "acg-media.struffelproductions.com", "ambientcg.com"):
                        thumb_url = parsed_thumb.toString()
                        break
            assets.append({
                "id": asset_id,
                "name": label,
                "source": "ambientcg",
                "source_label": "AmbientCG",
                "nameLower": label.casefold(),
                "haystack": searchable.casefold(),
                "category": category,
                "download_url": download_url,
                "thumb_url": thumb_url,
            })
        self.ambientcg_assets = assets
        self.ambientcg_state = 2
        self.ambientcg_error = ""
        self.set_status("Online library ready: Poly Haven %d, AmbientCG %d" %
                        (len(self.online_assets), len(assets)))
        names = self.library_names()
        if self.category_index != -1 and names:
            if self.draft is None or self.selected_library_index >= len(names):
                self.selected_library_index = 0
                self.library_offset = 0
                self.select_library_draft(names[0])
        self.refresh_library()

    def start_online_download(self, source, asset_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", asset_id or ""):
            self._download_failed(ValueError("Invalid asset id"))
            return
        if self.online_requests and self.online_download_id == asset_id and \
                self.online_download_source == source:
            return
        self.online_download_id = asset_id
        self.online_download_source = source
        if source == "ambientcg":
            asset = next((item for item in self.ambientcg_assets if item["id"] == asset_id), None)
            url = (asset or {}).get("download_url") or \
                ("https://ambientcg.com/get?file=" + asset_id + "_1K-JPG.zip")
            parsed = QUrl(url)
            if parsed.scheme() != "https" or parsed.host() not in ("ambientcg.com", "www.ambientcg.com"):
                self._download_failed(ValueError("Unexpected download host"))
                return
            self.set_status("Downloading AmbientCG material package...")
            self._fetch(url, lambda data, aid=asset_id: self._ambientcg_zip(aid, data),
                        64 * 1024 * 1024,
                        lambda error: self._download_failed(error))
            return
        self.set_status("Downloading Poly Haven base color...")
        self._fetch(f"https://api.polyhaven.com/files/{asset_id}",
                    lambda data, aid=asset_id: self._online_files(aid, data),
                    4 * 1024 * 1024,
                    lambda error: self._download_failed(error))

    def _download_failed(self, error):
        source = self.online_download_source
        self.online_download_id = None
        self.online_download_source = None
        label = "AmbientCG" if source == "ambientcg" else "Poly Haven"
        self.set_status(f"{label} download failed: {error}")

    def _online_files(self, asset_id, data):
        files = json.loads(data)

        def pick(name):
            entry = files.get(name)
            if not isinstance(entry, dict):
                return None
            options = entry.get("1k") or {}
            chosen = options.get("jpg") or options.get("png")
            if not isinstance(chosen, dict):
                return None
            url = QUrl(chosen.get("url", ""))
            if url.scheme() != "https" or url.host() not in (
                    "cdn.polyhaven.com", "dl.polyhaven.org"):
                raise ValueError("Unexpected texture download host")
            return url.toString()

        url = pick("Diffuse") or pick("diff")
        if not url:
            raise ValueError("No 1K base color map available")
        self._fetch(url, lambda image: self._online_image(asset_id, image),
                    24 * 1024 * 1024,
                    lambda error: self._download_failed(error))

    def _attach_online_draft(self, source, asset_id):
        self.online_download_id = None
        self.online_download_source = None
        if self.draft is not None and self.draft.get("online_id") == asset_id and \
                (self.draft.get("online_source") or "polyhaven") == source:
            path = online_cache_path(source, asset_id)
            if path.is_file():
                self.draft["texture"] = {"path": str(path), "sw": 1.0, "sh": 1.0}
            if source == "ambientcg":
                maps = self._cached_online_maps(source, asset_id)
                if maps:
                    self.draft["maps"] = maps
                    render = dict(self.draft.get("render") or {})
                    render["metallic"] = 1.0 if "metallic" in maps else 0.0
                    if "roughness" in maps:
                        render["roughness"] = 1.0
                    self.draft["render"] = render
            self.apply_draft()
        else:
            self.refresh_library()

    def _online_image(self, asset_id, data):
        image = QImage.fromData(data)
        if image.isNull():
            raise ValueError("The provider returned an invalid image")
        folder = polyhaven_folder()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (asset_id + ".jpg")
        pending = folder / (asset_id + ".tmp")
        if not image.convertToFormat(QImage.Format_RGB32).save(str(pending), "JPEG", 95):
            raise ValueError("Could not cache the texture")
        pending.replace(path)
        self._attach_online_draft("polyhaven", asset_id)

    def _ambientcg_zip(self, asset_id, data):
        import io
        folder = ambientcg_folder()
        folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.namelist()

            def find(token):
                for name in entries:
                    base = name.rsplit("/", 1)[-1].lower()
                    if token in base and base.endswith((".jpg", ".jpeg", ".png")):
                        return name
                return None

            def store(entry_name, destination):
                image = QImage.fromData(archive.read(entry_name))
                if image.isNull():
                    return False
                pending = destination.with_suffix(".tmp")
                if not image.convertToFormat(QImage.Format_RGB32).save(str(pending), "JPEG", 95):
                    return False
                pending.replace(destination)
                return True

            color = find("_color")
            if not color or not store(color, folder / (asset_id + ".jpg")):
                raise ValueError("No 1K base color map in package")
            normal = find("_normalgl") or find("_normal")
            if normal:
                store(normal, folder / (asset_id + "_normal.jpg"))
            roughness = find("_roughness")
            if roughness:
                store(roughness, folder / (asset_id + "_rough.jpg"))
            metalness = find("_metalness")
            if metalness:
                store(metalness, folder / (asset_id + "_metal.jpg"))
        self._attach_online_draft("ambientcg", asset_id)

    # ---- standalone ---------------------------------------------------------
    def open_standalone(self):
        session = getattr(self, "standalone", None)
        if session and session.process.state() != QProcess.ProcessState.NotRunning:
            self.set_status("Standalone Draupr is already linked.")
            return
        if session:
            session.deleteLater()
        install = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "DrauprRenderer"
        executable = Path(os.environ.get("DRAUPR_STANDALONE", str(install / "draupr_shell_app.exe")))
        if not executable.is_file():
            self.set_status("Draupr Render viewer is not installed.")
            show_viewer_download_popup(self.window())
            return
        try:
            self.standalone = StandaloneSession(self.app, self.app.viewport, executable, self.status)
        except (OSError, RuntimeError, ValueError) as error:
            self.set_status(f"Could not open Standalone Draupr: {error}")

    def visibility(self, active):
        if active:
            self.refresh()
            self.timer.start()
        else:
            self.timer.stop()


def setup(app):
    panel = MaterialStudio(app)
    dock = app.add_panel("Draupr Render", panel, icon="panel_render", start_hidden=True)
    dock.visibilityChanged.connect(panel.visibility)
    QTimer.singleShot(0, panel, lambda: panel.visibility(dock.isVisible()))
    app.add_menu_action("Draupr Render\u2026", lambda: app.show_panel(dock))
    app.add_menu_action("Draupr Materials\u2026", lambda: app.show_panel(dock))
    app.add_menu_action("Open Draupr Render\u2026", panel.open_standalone)
