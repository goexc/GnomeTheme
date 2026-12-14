#!/usr/bin/env python3
"""
Aero7 Glass - Shared Zero-Copy / Direct GdkPixbuf -> Cairo ImageSurface Bridge

Provides a single canonical pixel conversion utility shared across Photo Viewer,
Snipping Tool, Desktop Gadgets, and Control Panel, eliminating 3x memory PNG
encode-decode round-trips on GTK 4.10+ (via Gdk.TextureDownloader).
"""

from __future__ import annotations

import io
import sys
from typing import Any

import cairo
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf  # noqa: E402


def texture_to_cairo_surface(texture: Any) -> cairo.ImageSurface | None:
    """Convert a Gdk.Texture directly to a premultiplied Cairo ARGB32 ImageSurface."""
    if texture is None:
        return None
    try:
        w = int(texture.get_width())
        h = int(texture.get_height())
    except Exception:
        return None
    if w <= 0 or h <= 0:
        return None
    if not (hasattr(Gdk, "TextureDownloader") and hasattr(Gdk, "MemoryFormat")):
        return None
    try:
        downloader = Gdk.TextureDownloader.new(texture)
        mem_fmt = (
            Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED
            if sys.byteorder == "little"
            else Gdk.MemoryFormat.A8R8G8B8_PREMULTIPLIED
        )
        downloader.set_format(mem_fmt)
        gbytes, stride = downloader.download_bytes()
        raw = gbytes.get_data() if gbytes is not None else None
        if raw is None or stride < w * 4:
            return None
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        surf.flush()
        dst = surf.get_data()
        dst_stride = surf.get_stride()
        if stride == dst_stride and len(raw) == dst_stride * h:
            dst[:] = raw
        else:
            src_mv = memoryview(raw)
            row_bytes = w * 4
            for y in range(h):
                src_off = y * stride
                dst_off = y * dst_stride
                dst[dst_off : dst_off + row_bytes] = src_mv[src_off : src_off + row_bytes]
        surf.mark_dirty()
        return surf
    except Exception:
        return None


def pixbuf_to_cairo_surface(pixbuf: GdkPixbuf.Pixbuf | None) -> cairo.ImageSurface | None:
    """Convert any GdkPixbuf.Pixbuf to a premultiplied Cairo ImageSurface without PNG round-trip."""
    if pixbuf is None:
        return None
    try:
        w = int(pixbuf.get_width())
        h = int(pixbuf.get_height())
    except Exception:
        return None
    if w <= 0 or h <= 0:
        return None

    # Fast GTK 4.10+ C path: direct premultiplied BGRA/ARGB download into Cairo buffer
    if hasattr(Gdk, "Texture") and hasattr(Gdk.Texture, "new_for_pixbuf"):
        try:
            surf = texture_to_cairo_surface(Gdk.Texture.new_for_pixbuf(pixbuf))
            if surf is not None:
                return surf
        except Exception:
            pass

    # Fallback for older GTK4 runtimes without Gdk.TextureDownloader
    for keys, vals in ((["compression"], ["0"]), ([], [])):
        try:
            ok, data = pixbuf.save_to_bufferv("png", keys, vals)
            if ok and data:
                return cairo.ImageSurface.create_from_png(io.BytesIO(data))
        except Exception:
            continue
    return None
