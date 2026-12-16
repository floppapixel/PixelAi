# -*- coding: utf-8 -*-
"""
PixelAi Android UI Preview Renderer (Python + Pillow).
Executes the REAL view-building methods of pixel_ai_pet.plugin against a layout-accurate
Android View hierarchy simulator (LinearLayout, FrameLayout, ScrollView, HorizontalScrollView,
TextView, EditText, ImageView, GradientDrawable, Telegram Vector Drawables, Bitmap Canvas),
renders 360x780dp (@2x = 720x1560px) screenshots, and prints a UI audit report.
"""
import io
import math
import os
import re
import sys
import tempfile
import types
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN_PATH = os.path.join(HERE, "pixel_ai_pet.plugin")
OUT_DIR = os.path.join(HERE, "ui_previews")

DENSITY = 2.0
SCREEN_W_DP = 360
SCREEN_H_DP = 780
SCREEN_W = int(SCREEN_W_DP * DENSITY)
SCREEN_H = int(SCREEN_H_DP * DENSITY)
STATUS_H = int(28 * DENSITY)
NAV_H = int(20 * DENSITY)

MATCH_PARENT = -1
WRAP_CONTENT = -2


# -------------------- Fonts --------------------

def _pick_font(paths, size_px):
    size_px = max(8, int(round(size_px)))
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size_px)
            except Exception:
                pass
    return ImageFont.load_default()


_FONT_CACHE = {}


def get_font(role="regular", size_px=30):
    size_px = max(8, int(round(size_px)))
    key = (role, size_px)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    wf = r"C:\Windows\Fonts"
    if role == "mono":
        paths = [os.path.join(wf, "consola.ttf"), os.path.join(wf, "arial.ttf")]
    elif role in ("medium", "bold"):
        paths = [
            os.path.join(wf, "seguisb.ttf"),
            os.path.join(wf, "segoeuib.ttf"),
            os.path.join(wf, "arialbd.ttf"),
        ]
    else:
        paths = [
            os.path.join(wf, "Roboto-Regular.ttf"),
            os.path.join(wf, "segoeui.ttf"),
            os.path.join(wf, "arial.ttf"),
        ]
    f = _pick_font(paths, size_px)
    _FONT_CACHE[key] = f
    return f


def argb_to_rgba(col):
    if col is None:
        return (0, 0, 0, 0)
    c = int(col) & 0xFFFFFFFF
    a = (c >> 24) & 0xFF
    r = (c >> 16) & 0xFF
    g = (c >> 8) & 0xFF
    b = c & 0xFF
    return (r, g, b, a)


# -------------------- Android UI Simulator --------------------

class MockTypeface:
    DEFAULT = "regular"
    DEFAULT_BOLD = "bold"
    MONOSPACE = "mono"


class MockGravity:
    LEFT = 3
    RIGHT = 5
    TOP = 48
    BOTTOM = 80
    CENTER_HORIZONTAL = 1
    CENTER_VERTICAL = 16
    CENTER = 17
    START = 3
    END = 5
    FILL_HORIZONTAL = 7


class MockTypedValue:
    COMPLEX_UNIT_DIP = 1
    COMPLEX_UNIT_SP = 2
    COMPLEX_UNIT_PX = 0


class MockTextUtils:
    class TruncateAt:
        END = "END"
        MIDDLE = "MIDDLE"
        START = "START"


class MockBitmap:
    class Config:
        ARGB_8888 = "ARGB_8888"

    def __init__(self, w, h):
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.img = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))

    @staticmethod
    def createBitmap(w, h, cfg=None):
        return MockBitmap(w, h)

    def getWidth(self):
        return self.w

    def getHeight(self):
        return self.h

    def setPixel(self, x, y, col):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.img.putpixel((int(x), int(y)), argb_to_rgba(col))

    def eraseColor(self, col):
        self.img.paste(argb_to_rgba(col), [0, 0, self.w, self.h])


class MockPaint:
    ANTI_ALIAS_FLAG = 1

    class Style:
        FILL = 0
        STROKE = 1

    class Cap:
        BUTT = 0
        ROUND = 1
        SQUARE = 2

    class Join:
        MITER = 0
        ROUND = 1
        BEVEL = 2

    def __init__(self, flags=0):
        self.color = 0xFFFFFFFF
        self.style = 0
        self.stroke_width = 1.0
        self.text_size = 24.0
        self.alpha = 255

    def setColor(self, c):
        self.color = int(c) & 0xFFFFFFFF

    def setStyle(self, s):
        self.style = s

    def setStrokeWidth(self, w):
        self.stroke_width = float(w)

    def setStrokeCap(self, c):
        pass

    def setStrokeJoin(self, j):
        pass

    def setAntiAlias(self, on):
        pass

    def setFilterBitmap(self, on):
        pass

    def setAlpha(self, a):
        self.alpha = int(a)


class MockCanvas:
    def __init__(self, bmp=None):
        self.bmp = bmp
        self.draw = ImageDraw.Draw(bmp.img, "RGBA") if bmp is not None else None

    def drawRect(self, l, t, r, b, paint):
        if self.draw is None:
            return
        rgba = argb_to_rgba(paint.color)
        if paint.style == MockPaint.Style.STROKE:
            self.draw.rectangle([float(l), float(t), float(r) - 1, float(b) - 1], outline=rgba, width=max(1, int(round(paint.stroke_width))))
        else:
            self.draw.rectangle([float(l), float(t), float(r) - 1, float(b) - 1], fill=rgba)

    def drawRoundRect(self, rf, rx, ry, paint):
        if self.draw is None:
            return
        rgba = argb_to_rgba(paint.color)
        box = [float(rf.left), float(rf.top), float(rf.right) - 1, float(rf.bottom) - 1]
        if paint.style == MockPaint.Style.STROKE:
            self.draw.rounded_rectangle(box, radius=max(1, int(rx)), outline=rgba, width=max(1, int(round(paint.stroke_width))))
        else:
            self.draw.rounded_rectangle(box, radius=max(1, int(rx)), fill=rgba)

    def drawCircle(self, cx, cy, rad, paint):
        if self.draw is None:
            return
        rgba = argb_to_rgba(paint.color)
        box = [float(cx - rad), float(cy - rad), float(cx + rad), float(cy + rad)]
        if paint.style == MockPaint.Style.STROKE:
            self.draw.ellipse(box, outline=rgba, width=max(1, int(round(paint.stroke_width))))
        else:
            self.draw.ellipse(box, fill=rgba)

    def drawLine(self, x0, y0, x1, y1, paint):
        if self.draw is None:
            return
        rgba = argb_to_rgba(paint.color)
        self.draw.line([(float(x0), float(y0)), (float(x1), float(y1))], fill=rgba, width=max(1, int(round(paint.stroke_width))))

    def drawColor(self, col, mode=None):
        if self.bmp is not None:
            self.bmp.eraseColor(col)


class MockGradientDrawable:
    RECTANGLE = 0
    OVAL = 1

    class Orientation:
        TOP_BOTTOM = "TB"
        LEFT_RIGHT = "LR"

    def __init__(self, ori=None, colors=None):
        self.shape = 0
        self.color = 0x00000000
        self.colors = list(colors) if colors else None
        self.ori = ori
        self.radius = 0.0
        self.radii = None  # 8 floats: tlx, tly, trx, try, brx, bry, blx, bly
        self.stroke_w = 0
        self.stroke_color = 0x00000000

    def setShape(self, s):
        self.shape = s

    def setColor(self, c):
        self.color = int(c) & 0xFFFFFFFF

    def setCornerRadius(self, r):
        self.radius = float(r)
        self.radii = None

    def setCornerRadii(self, arr):
        self.radii = [float(x) for x in arr]

    def setStroke(self, w, c):
        self.stroke_w = int(w)
        self.stroke_color = int(c) & 0xFFFFFFFF

    def setAlpha(self, a):
        pass


class MockTgDrawable:
    def __init__(self, name, tint=0xFFFFFFFF):
        self.name = str(name)
        self.tint = int(tint) & 0xFFFFFFFF

    def mutate(self):
        return MockTgDrawable(self.name, self.tint)

    def setColorFilter(self, cf):
        if hasattr(cf, "color"):
            self.tint = int(cf.color) & 0xFFFFFFFF

    def setTint(self, col):
        self.tint = int(col) & 0xFFFFFFFF

    def setAlpha(self, a):
        pass


class MockRippleDrawable:
    def __init__(self, bg_color=None, radius_px=0, circle=False):
        self.bg_color = bg_color
        self.radius_px = float(radius_px)
        self.circle = circle


class MockColorFilter:
    def __init__(self, color, mode=None):
        self.color = int(color) & 0xFFFFFFFF
        self.mode = mode


class LayoutParams:
    MATCH_PARENT = -1
    WRAP_CONTENT = -2

    def __init__(self, w=-2, h=-2, weight=0.0):
        self.width = int(w)
        self.height = int(h)
        self.weight = float(weight)
        self.gravity = -1
        self.leftMargin = 0
        self.topMargin = 0
        self.rightMargin = 0
        self.bottomMargin = 0

    def setMargins(self, l, t, r, b):
        self.leftMargin = int(l)
        self.topMargin = int(t)
        self.rightMargin = int(r)
        self.bottomMargin = int(b)


class MockAnimator:
    def __init__(self, view):
        self.view = view

    def alpha(self, v):
        self.view._alpha = float(v)
        return self

    def translationX(self, v):
        self.view._tx = float(v)
        return self

    def translationY(self, v):
        self.view._ty = float(v)
        return self

    def scaleX(self, v):
        return self

    def scaleY(self, v):
        return self

    def setDuration(self, ms):
        return self

    def setInterpolator(self, i):
        return self

    def withEndAction(self, fn):
        return self

    def setListener(self, l):
        return self

    def cancel(self):
        return self

    def start(self):
        return self


class MockView:
    VISIBLE = 0
    INVISIBLE = 4
    GONE = 8
    FOCUS_DOWN = 130
    OnTouchListener = object
    OnClickListener = object
    OnLongClickListener = object
    OnKeyListener = object
    OnScrollChangeListener = object
    OnAttachStateChangeListener = object
    OnLayoutChangeListener = object

    def __init__(self, ctx=None):
        self.ctx = ctx
        self.lp = LayoutParams()
        self.pad = [0, 0, 0, 0]
        self.min_w = 0
        self.min_h = 0
        self.bg = None
        self.bg_color = None
        self.visibility = 0
        self._alpha = 1.0
        self._tx = 0.0
        self._ty = 0.0
        self._elevation = 0.0
        self.parent = None
        self.clickable = False
        self.tag = None
        self.clip_outline = False
        # Computed layout rect (screen px)
        self.rect = [0, 0, 0, 0]
        self.measured = [0, 0]

    def setLayoutParams(self, lp):
        self.lp = lp

    def getLayoutParams(self):
        return self.lp

    def setPadding(self, l, t, r, b):
        self.pad = [int(l), int(t), int(r), int(b)]

    def setMinimumHeight(self, h):
        self.min_h = int(h)

    def setMinimumWidth(self, w):
        self.min_w = int(w)

    def setBackground(self, bg):
        self.bg = bg
        self.bg_color = None

    def setBackgroundDrawable(self, bg):
        self.setBackground(bg)

    def setBackgroundColor(self, c):
        self.bg_color = int(c) & 0xFFFFFFFF
        self.bg = None

    def setVisibility(self, v):
        self.visibility = int(v)

    def getVisibility(self):
        return self.visibility

    def setAlpha(self, a):
        self._alpha = float(a)

    def setTranslationX(self, x):
        self._tx = float(x)

    def setTranslationY(self, y):
        self._ty = float(y)

    def getTranslationX(self):
        return self._tx

    def getTranslationY(self):
        return self._ty

    def setScaleX(self, s):
        pass

    def setScaleY(self, s):
        pass

    def setElevation(self, e):
        self._elevation = float(e)

    def setClipToOutline(self, c):
        self.clip_outline = bool(c)

    def setClickable(self, c):
        self.clickable = bool(c)

    def setFocusable(self, f):
        pass

    def setFocusableInTouchMode(self, f):
        pass

    def setOnClickListener(self, l):
        pass

    def setOnLongClickListener(self, l):
        pass

    def setOnTouchListener(self, l):
        pass

    def setOnKeyListener(self, l):
        pass

    def addOnLayoutChangeListener(self, l):
        pass

    def removeOnLayoutChangeListener(self, l):
        pass

    def setTag(self, t):
        self.tag = t

    def getTag(self):
        return self.tag

    def getParent(self):
        return self.parent

    def bringToFront(self):
        pass

    def requestLayout(self):
        pass

    def invalidate(self):
        pass

    def requestFocus(self):
        pass

    def post(self, fn):
        pass

    def animate(self):
        return MockAnimator(self)

    def getContext(self):
        return self.ctx

    def getWidth(self):
        return max(0, self.rect[2] - self.rect[0])

    def getHeight(self):
        return max(0, self.rect[3] - self.rect[1])


class MockViewGroup(MockView):
    LayoutParams = LayoutParams

    def __init__(self, ctx=None):
        super().__init__(ctx)
        self.children = []

    def addView(self, child, lp=None):
        if child is None:
            return
        if lp is not None and not isinstance(lp, int):
            child.lp = lp
        elif child.lp is None:
            child.lp = LayoutParams()
        child.parent = self
        self.children.append(child)

    def removeView(self, child):
        if child in self.children:
            self.children.remove(child)
            child.parent = None

    def removeAllViews(self):
        for c in self.children:
            c.parent = None
        self.children.clear()

    def getChildCount(self):
        return len(self.children)

    def getChildAt(self, i):
        return self.children[i]

    def setClipToPadding(self, c):
        pass

    def setClipChildren(self, c):
        pass


class MockLinearLayout(MockViewGroup):
    HORIZONTAL = 0
    VERTICAL = 1
    LayoutParams = LayoutParams

    def __init__(self, ctx=None):
        super().__init__(ctx)
        self.orientation = 0
        self.gravity = MockGravity.LEFT | MockGravity.TOP

    def setOrientation(self, o):
        self.orientation = int(o)

    def setGravity(self, g):
        self.gravity = int(g)


class MockFrameLayout(MockViewGroup):
    LayoutParams = LayoutParams


class MockScrollView(MockFrameLayout):
    def setFillViewport(self, f):
        pass

    def setVerticalScrollBarEnabled(self, e):
        pass

    def fullScroll(self, d):
        pass

    def post(self, fn):
        pass


class MockHorizontalScrollView(MockFrameLayout):
    def setHorizontalScrollBarEnabled(self, e):
        pass

    def setFillViewport(self, f):
        pass


class MockTextView(MockView):
    OnEditorActionListener = object
    def __init__(self, ctx=None):
        super().__init__(ctx)
        self.text = ""
        self.hint = ""
        self.text_size_dp = 14.0
        self.text_color = 0xFFFFFFFF
        self.hint_color = 0xFF8E96A0
        self.typeface = "regular"
        self.gravity = MockGravity.LEFT | MockGravity.TOP
        self.max_lines = 999
        self.min_lines = 0
        self.single_line = False
        self.line_mult = 1.25
        self.max_width = None
        self.include_font_pad = True

    def setText(self, t):
        self.text = "" if t is None else str(t)

    def getText(self):
        return self.text

    def setHint(self, h):
        self.hint = "" if h is None else str(h)

    def setTextSize(self, *args):
        if len(args) == 2:
            unit, sz = args
            self.text_size_dp = float(sz) if unit != MockTypedValue.COMPLEX_UNIT_PX else float(sz) / DENSITY
        elif len(args) == 1:
            self.text_size_dp = float(args[0])

    def setTextColor(self, c):
        self.text_color = int(c) & 0xFFFFFFFF

    def setHintTextColor(self, c):
        self.hint_color = int(c) & 0xFFFFFFFF

    def setTypeface(self, tf, style=None):
        if tf in ("regular", "medium", "bold", "mono"):
            self.typeface = tf
        elif style == 1:
            self.typeface = "bold"

    def setGravity(self, g):
        self.gravity = int(g)

    def setMaxLines(self, m):
        self.max_lines = int(m)

    def setMinLines(self, m):
        self.min_lines = int(m)

    def setSingleLine(self, s=True):
        self.single_line = bool(s)
        if s:
            self.max_lines = 1

    def setEllipsize(self, e):
        pass

    def setLineSpacing(self, add, mult):
        self.line_mult = max(1.0, float(mult))

    def setLetterSpacing(self, ls):
        pass

    def setIncludeFontPadding(self, p):
        self.include_font_pad = bool(p)

    def setFontFeatureSettings(self, f):
        pass

    def setMaxWidth(self, w):
        self.max_width = int(w)

    def setTextIsSelectable(self, s):
        pass

    def setInputType(self, t):
        pass

    def setImeOptions(self, o):
        pass

    def setOnEditorActionListener(self, l):
        pass

    def addTextChangedListener(self, l):
        pass

    def setSelection(self, pos):
        pass

    def setHorizontallyScrolling(self, h):
        pass


class MockEditText(MockTextView):
    pass


class MockImageView(MockView):
    class ScaleType:
        CENTER_INSIDE = "CENTER_INSIDE"
        CENTER_CROP = "CENTER_CROP"
        FIT_CENTER = "FIT_CENTER"
        FIT_XY = "FIT_XY"

    def __init__(self, ctx=None):
        super().__init__(ctx)
        self.bitmap = None
        self.drawable = None
        self.scale_type = "CENTER_INSIDE"

    def setScaleType(self, st):
        self.scale_type = st

    def setImageBitmap(self, bmp):
        self.bitmap = bmp
        self.drawable = None

    def setImageDrawable(self, dr):
        self.drawable = dr
        self.bitmap = None

    def setColorFilter(self, cf):
        if isinstance(self.drawable, MockTgDrawable) and hasattr(cf, "color"):
            self.drawable.tint = int(cf.color) & 0xFFFFFFFF


# -------------------- Measure & Layout Engine --------------------

_TMP_IMG = Image.new("RGBA", (4, 4))
_TMP_DRAW = ImageDraw.Draw(_TMP_IMG)


def _text_width(text, font):
    if not text:
        return 0
    try:
        box = _TMP_DRAW.textbbox((0, 0), text, font=font)
        return max(0, box[2] - box[0])
    except Exception:
        return int(len(text) * 10)


def _wrap_text(text, font, max_w, max_lines=999):
    if not text:
        return [""]
    max_w = max(24, int(max_w))
    out = []
    for para in text.split("\n"):
        if not para:
            out.append("")
            continue
        words = para.split(" ")
        cur = ""
        for w in words:
            cand = (cur + " " + w) if cur else w
            if _text_width(cand, font) <= max_w:
                cur = cand
            else:
                if cur:
                    out.append(cur)
                # Break very long word
                if _text_width(w, font) > max_w:
                    chunk = ""
                    for ch in w:
                        if _text_width(chunk + ch, font) > max_w and chunk:
                            out.append(chunk)
                            chunk = ch
                        else:
                            chunk += ch
                    cur = chunk
                else:
                    cur = w
        if cur or not words:
            out.append(cur)
    if len(out) > max_lines:
        out = out[:max_lines]
        if out and len(out[-1]) > 2:
            out[-1] = out[-1][:-1] + "…"
    return out or [""]


def measure_view(v, avail_w, avail_h):
    if v.visibility == MockView.GONE:
        v.measured = [0, 0]
        return 0, 0
    lp = v.lp or LayoutParams()
    avail_w = max(0, int(avail_w))
    avail_h = max(0, int(avail_h))

    if lp.width > 0:
        w = lp.width
    elif lp.width == MATCH_PARENT:
        w = avail_w
    else:
        w = None

    if lp.height > 0:
        h = lp.height
    elif lp.height == MATCH_PARENT:
        h = avail_h
    else:
        h = None

    pl, pt, pr, pb = v.pad

    if isinstance(v, MockTextView):
        txt = v.text if v.text else v.hint
        font_px = max(10, int(round(v.text_size_dp * DENSITY)))
        font = get_font(v.typeface, font_px)
        max_tw = (w if w is not None else avail_w) - pl - pr
        if v.max_width is not None:
            max_tw = min(max_tw, v.max_width - pl - pr)
        max_tw = max(20, max_tw)
        lines = _wrap_text(txt, font, max_tw, 1 if v.single_line else v.max_lines)
        if v.min_lines > len(lines):
            lines_count = v.min_lines
        else:
            lines_count = max(1, len(lines))
        line_h = int(round(font_px * max(1.12, v.line_mult)))
        if w is None:
            mw = max((_text_width(ln, font) for ln in lines), default=0) + pl + pr + int(4 * DENSITY)
            if v.max_width is not None:
                mw = min(mw, v.max_width)
            w = min(avail_w, max(v.min_w, mw))
        if h is None:
            mh = lines_count * line_h + pt + pb + (int(4 * DENSITY) if v.include_font_pad else int(2 * DENSITY))
            h = max(v.min_h, mh)
        v.measured = [int(w), int(h)]
        return v.measured

    if isinstance(v, MockImageView):
        if w is None:
            w = max(v.min_w, (v.bitmap.w if v.bitmap else int(24 * DENSITY)) + pl + pr)
        if h is None:
            h = max(v.min_h, (v.bitmap.h if v.bitmap else int(24 * DENSITY)) + pt + pb)
        v.measured = [int(w), int(h)]
        return v.measured

    if isinstance(v, MockScrollView):
        inner_w = (w if w is not None else avail_w) - pl - pr
        ch_h = 0
        ch_w = 0
        for c in v.children:
            if c.visibility == MockView.GONE:
                continue
            cw, ch = measure_view(c, max(0, inner_w - c.lp.leftMargin - c.lp.rightMargin), 10000)
            ch_w = max(ch_w, cw + c.lp.leftMargin + c.lp.rightMargin)
            ch_h = max(ch_h, ch + c.lp.topMargin + c.lp.bottomMargin)
        if w is None:
            w = min(avail_w, max(v.min_w, ch_w + pl + pr))
        if h is None:
            h = min(avail_h, max(v.min_h, ch_h + pt + pb))
        v.measured = [int(w), int(h)]
        return v.measured

    if isinstance(v, MockHorizontalScrollView):
        inner_h = (h if h is not None else avail_h) - pt - pb
        ch_h = 0
        ch_w = 0
        for c in v.children:
            if c.visibility == MockView.GONE:
                continue
            cw, ch = measure_view(c, 10000, max(0, inner_h - c.lp.topMargin - c.lp.bottomMargin))
            ch_w = max(ch_w, cw + c.lp.leftMargin + c.lp.rightMargin)
            ch_h = max(ch_h, ch + c.lp.topMargin + c.lp.bottomMargin)
        if w is None:
            w = min(avail_w, max(v.min_w, ch_w + pl + pr))
        if h is None:
            h = min(avail_h, max(v.min_h, ch_h + pt + pb))
        v.measured = [int(w), int(h)]
        return v.measured

    if isinstance(v, MockLinearLayout):
        inner_w = (w if w is not None else avail_w) - pl - pr
        inner_h = (h if h is not None else avail_h) - pt - pb
        vis = [c for c in v.children if c.visibility != MockView.GONE]
        if v.orientation == MockLinearLayout.VERTICAL:
            total_w = 0
            fixed_h = 0
            total_weight = sum(max(0.0, c.lp.weight) for c in vis)
            for c in vis:
                if c.lp.weight > 0:
                    fixed_h += c.lp.topMargin + c.lp.bottomMargin
                    continue
                cw, ch = measure_view(c, max(0, inner_w - c.lp.leftMargin - c.lp.rightMargin),
                                      max(0, inner_h - fixed_h - c.lp.topMargin - c.lp.bottomMargin))
                total_w = max(total_w, cw + c.lp.leftMargin + c.lp.rightMargin)
                fixed_h += ch + c.lp.topMargin + c.lp.bottomMargin
            rem_h = max(0, inner_h - fixed_h)
            if total_weight > 0:
                for c in vis:
                    if c.lp.weight > 0:
                        share = int(rem_h * (c.lp.weight / total_weight))
                        cw, ch = measure_view(c, max(0, inner_w - c.lp.leftMargin - c.lp.rightMargin), share)
                        c.measured[1] = share if (c.lp.height == 0 or h is not None) else ch
                        total_w = max(total_w, cw + c.lp.leftMargin + c.lp.rightMargin)
                        fixed_h += c.measured[1]
            if w is None:
                w = min(avail_w, max(v.min_w, total_w + pl + pr))
            if h is None:
                h = max(v.min_h, fixed_h + pt + pb)
        else:
            total_h = 0
            fixed_w = 0
            total_weight = sum(max(0.0, c.lp.weight) for c in vis)
            for c in vis:
                if c.lp.weight > 0:
                    fixed_w += c.lp.leftMargin + c.lp.rightMargin
                    continue
                cw, ch = measure_view(c, max(0, inner_w - fixed_w - c.lp.leftMargin - c.lp.rightMargin),
                                      max(0, inner_h - c.lp.topMargin - c.lp.bottomMargin))
                fixed_w += cw + c.lp.leftMargin + c.lp.rightMargin
                total_h = max(total_h, ch + c.lp.topMargin + c.lp.bottomMargin)
            rem_w = max(0, inner_w - fixed_w)
            if total_weight > 0:
                for c in vis:
                    if c.lp.weight > 0:
                        share = int(rem_w * (c.lp.weight / total_weight))
                        cw, ch = measure_view(c, share, max(0, inner_h - c.lp.topMargin - c.lp.bottomMargin))
                        c.measured[0] = share
                        total_h = max(total_h, ch + c.lp.topMargin + c.lp.bottomMargin)
                        fixed_w += share
            if w is None:
                w = min(avail_w, max(v.min_w, fixed_w + pl + pr))
            if h is None:
                h = max(v.min_h, total_h + pt + pb)
        v.measured = [int(w), int(h)]
        return v.measured

    if isinstance(v, MockFrameLayout):
        inner_w = (w if w is not None else avail_w) - pl - pr
        inner_h = (h if h is not None else avail_h) - pt - pb
        max_w = 0
        max_h = 0
        for c in v.children:
            if c.visibility == MockView.GONE:
                continue
            cw, ch = measure_view(c, max(0, inner_w - c.lp.leftMargin - c.lp.rightMargin),
                                  max(0, inner_h - c.lp.topMargin - c.lp.bottomMargin))
            max_w = max(max_w, cw + c.lp.leftMargin + c.lp.rightMargin)
            max_h = max(max_h, ch + c.lp.topMargin + c.lp.bottomMargin)
        if w is None:
            w = min(avail_w, max(v.min_w, max_w + pl + pr))
        if h is None:
            h = max(v.min_h, max_h + pt + pb)
        v.measured = [int(w), int(h)]
        return v.measured

    # Generic View (divider, handle bar, etc.)
    if w is None:
        w = max(v.min_w, pl + pr)
    if h is None:
        h = max(v.min_h, pt + pb)
    v.measured = [int(w), int(h)]
    return v.measured


def layout_view(v, x, y, w, h):
    v.rect = [int(x + v._tx), int(y + v._ty), int(x + v._tx + w), int(y + v._ty + h)]
    if v.visibility == MockView.GONE or not isinstance(v, MockViewGroup):
        return
    pl, pt, pr, pb = v.pad
    ix, iy = v.rect[0] + pl, v.rect[1] + pt
    iw, ih = max(0, w - pl - pr), max(0, h - pt - pb)

    if isinstance(v, MockLinearLayout):
        vis = [c for c in v.children if c.visibility != MockView.GONE]
        if v.orientation == MockLinearLayout.VERTICAL:
            cur_y = iy
            for c in vis:
                cw, ch = c.measured
                if c.lp.width == MATCH_PARENT:
                    cw = max(0, iw - c.lp.leftMargin - c.lp.rightMargin)
                grav = c.lp.gravity if c.lp.gravity != -1 else v.gravity
                if (grav & 7) == MockGravity.RIGHT:
                    cx = ix + iw - c.lp.rightMargin - cw
                elif (grav & 7) == MockGravity.CENTER_HORIZONTAL:
                    cx = ix + (iw - cw) // 2
                else:
                    cx = ix + c.lp.leftMargin
                cy = cur_y + c.lp.topMargin
                layout_view(c, cx, cy, cw, ch)
                cur_y = cy + ch + c.lp.bottomMargin
        else:
            cur_x = ix
            for c in vis:
                cw, ch = c.measured
                if c.lp.height == MATCH_PARENT:
                    ch = max(0, ih - c.lp.topMargin - c.lp.bottomMargin)
                grav = c.lp.gravity if c.lp.gravity != -1 else v.gravity
                if (grav & 112) == MockGravity.BOTTOM:
                    cy = iy + ih - c.lp.bottomMargin - ch
                elif (grav & 112) == MockGravity.CENTER_VERTICAL:
                    cy = iy + (ih - ch) // 2
                else:
                    cy = iy + c.lp.topMargin
                cx = cur_x + c.lp.leftMargin
                layout_view(c, cx, cy, cw, ch)
                cur_x = cx + cw + c.lp.rightMargin
        return

    if isinstance(v, (MockFrameLayout, MockScrollView, MockHorizontalScrollView)):
        for c in v.children:
            if c.visibility == MockView.GONE:
                continue
            cw, ch = c.measured
            if c.lp.width == MATCH_PARENT:
                cw = max(0, iw - c.lp.leftMargin - c.lp.rightMargin)
            if c.lp.height == MATCH_PARENT:
                ch = max(0, ih - c.lp.topMargin - c.lp.bottomMargin)
            grav = c.lp.gravity if c.lp.gravity != -1 else (MockGravity.LEFT | MockGravity.TOP)
            hg = grav & 7
            vg = grav & 112
            if hg == MockGravity.RIGHT:
                cx = ix + iw - c.lp.rightMargin - cw
            elif hg == MockGravity.CENTER_HORIZONTAL:
                cx = ix + (iw - cw) // 2
            else:
                cx = ix + c.lp.leftMargin
            if vg == MockGravity.BOTTOM:
                cy = iy + ih - c.lp.bottomMargin - ch
            elif vg == MockGravity.CENTER_VERTICAL:
                cy = iy + (ih - ch) // 2
            else:
                cy = iy + c.lp.topMargin
            layout_view(c, cx, cy, cw, ch)


# -------------------- Pillow Vector Icon & View Renderer --------------------

def _draw_tg_icon(draw, name, box, rgba):
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    s = min(x1 - x0, y1 - y0) * 0.42
    w = max(2, int(round(s * 0.22)))
    n = str(name or "").lower()

    if "back" in n or "arrow_back" in n:
        draw.line([(x1 - s * 0.2, cy), (x0 + s * 0.35, cy)], fill=rgba, width=w)
        draw.line([(x0 + s * 0.95, cy - s * 0.65), (x0 + s * 0.3, cy), (x0 + s * 0.95, cy + s * 0.65)], fill=rgba, width=w, joint="curve")
    elif "close" in n:
        r = s * 0.68
        draw.line([(cx - r, cy - r), (cx + r, cy + r)], fill=rgba, width=w)
        draw.line([(cx + r, cy - r), (cx - r, cy + r)], fill=rgba, width=w)
    elif "other" in n or "more" in n:
        r = max(2, s * 0.17)
        for dy in (-s * 0.62, 0, s * 0.62):
            draw.ellipse([cx - r, cy + dy - r, cx + r, cy + dy + r], fill=rgba)
    elif "arrowright" in n:
        draw.line([(cx - s * 0.25, cy - s * 0.55), (cx + s * 0.35, cy), (cx - s * 0.25, cy + s * 0.55)], fill=rgba, width=w, joint="curve")
    elif "send" in n or "play" in n:
        pts = [(cx - s * 0.65, cy - s * 0.68), (cx + s * 0.85, cy), (cx - s * 0.65, cy + s * 0.68), (cx - s * 0.35, cy)]
        draw.polygon(pts, fill=rgba)
    elif "attach" in n:
        draw.arc([cx - s * 0.45, cy - s * 0.85, cx + s * 0.45, cy + s * 0.85], 210, 30, fill=rgba, width=w)
        draw.line([(cx - s * 0.45, cy - s * 0.2), (cx - s * 0.45, cy + s * 0.55)], fill=rgba, width=w)
        draw.line([(cx + s * 0.45, cy - s * 0.5), (cx + s * 0.45, cy + s * 0.35)], fill=rgba, width=w)
        draw.arc([cx - s * 0.25, cy - s * 0.3, cx + s * 0.45, cy + s * 0.7], 0, 180, fill=rgba, width=w)
    elif "search" in n:
        r = s * 0.52
        draw.ellipse([cx - s * 0.72, cy - s * 0.72, cx - s * 0.72 + 2 * r, cy - s * 0.72 + 2 * r], outline=rgba, width=w)
        draw.line([(cx + s * 0.18, cy + s * 0.18), (cx + s * 0.78, cy + s * 0.78)], fill=rgba, width=w)
    elif "edit" in n:
        draw.line([(cx - s * 0.6, cy + s * 0.6), (cx + s * 0.5, cy - s * 0.5)], fill=rgba, width=w + 1)
        draw.polygon([(cx - s * 0.75, cy + s * 0.75), (cx - s * 0.3, cy + s * 0.65), (cx - s * 0.65, cy + s * 0.3)], fill=rgba)
    elif "plus" in n or "add" in n:
        r = s * 0.7
        draw.line([(cx - r, cy), (cx + r, cy)], fill=rgba, width=w)
        draw.line([(cx, cy - r), (cx, cy + r)], fill=rgba, width=w)
    elif "retry" in n or "reset" in n or "recent" in n or "history" in n:
        r = s * 0.7
        draw.arc([cx - r, cy - r, cx + r, cy + r], 35, 325, fill=rgba, width=w)
        draw.polygon([(cx + r * 0.55, cy - r * 0.9), (cx + r * 1.05, cy - r * 0.25), (cx + r * 0.25, cy - r * 0.25)], fill=rgba)
    elif "secret" in n or "permission" in n:
        pts = [(cx, cy - s * 0.8), (cx + s * 0.65, cy - s * 0.45), (cx + s * 0.55, cy + s * 0.3), (cx, cy + s * 0.82), (cx - s * 0.55, cy + s * 0.3), (cx - s * 0.65, cy - s * 0.45)]
        draw.polygon(pts, outline=rgba, width=w)
    elif "settings" in n:
        # Crisp 8-tooth gear icon (exteraGram Solar style)
        r_in = s * 0.30
        r_mid = s * 0.54
        r_out = s * 0.78
        for deg in range(0, 360, 45):
            rad = math.radians(deg)
            x_a = cx + math.cos(rad) * r_mid
            y_a = cy + math.sin(rad) * r_mid
            x_b = cx + math.cos(rad) * r_out
            y_b = cy + math.sin(rad) * r_out
            draw.line([(x_a, y_a), (x_b, y_b)], fill=rgba, width=max(3, w + 1))
        draw.ellipse([cx - r_mid, cy - r_mid, cx + r_mid, cy + r_mid], outline=rgba, width=max(3, w + 1))
        draw.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=(0, 0, 0, 0))
    elif "bot" in n:
        r = s * 0.72
        draw.rounded_rectangle([cx - r, cy - r * 0.75, cx + r, cy + r * 0.75], radius=max(2, int(s * 0.28)), outline=rgba, width=w)
        er = max(2, int(s * 0.14))
        draw.ellipse([cx - r * 0.42 - er, cy - er, cx - r * 0.42 + er, cy + er], fill=rgba)
        draw.ellipse([cx + r * 0.42 - er, cy - er, cx + r * 0.42 + er, cy + er], fill=rgba)
    elif "folder" in n:
        draw.rounded_rectangle([cx - s * 0.78, cy - s * 0.5, cx + s * 0.78, cy + s * 0.68], radius=3, outline=rgba, width=w)
        draw.line([(cx - s * 0.75, cy - s * 0.5), (cx - s * 0.15, cy - s * 0.72), (cx + s * 0.2, cy - s * 0.5)], fill=rgba, width=w)
    elif "language" in n or "link" in n:
        r = s * 0.72
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=rgba, width=w)
        draw.ellipse([cx - r * 0.45, cy - r, cx + r * 0.45, cy + r], outline=rgba, width=max(1, w - 1))
        draw.line([(cx - r, cy), (cx + r, cy)], fill=rgba, width=max(1, w - 1))
    elif "delete" in n or "clear" in n:
        draw.rectangle([cx - s * 0.5, cy - s * 0.45, cx + s * 0.5, cy + s * 0.72], outline=rgba, width=w)
        draw.line([(cx - s * 0.7, cy - s * 0.5), (cx + s * 0.7, cy - s * 0.5)], fill=rgba, width=w)
    elif "select" in n or "done" in n:
        draw.line([(cx - s * 0.62, cy + s * 0.05), (cx - s * 0.15, cy + s * 0.55), (cx + s * 0.68, cy - s * 0.52)], fill=rgba, width=w, joint="curve")
    elif "block" in n or "mute" in n:
        r = s * 0.7
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=rgba, width=w)
        draw.line([(cx - r * 0.7, cy - r * 0.7), (cx + r * 0.7, cy + r * 0.7)], fill=rgba, width=w)
    elif "notification" in n:
        draw.arc([cx - s * 0.55, cy - s * 0.75, cx + s * 0.55, cy + s * 0.35], 180, 360, fill=rgba, width=w)
        draw.line([(cx - s * 0.65, cy + s * 0.4), (cx + s * 0.65, cy + s * 0.4)], fill=rgba, width=w)
        draw.ellipse([cx - s * 0.15, cy + s * 0.45, cx + s * 0.15, cy + s * 0.75], fill=rgba)
    elif "chats" in n or "discussion" in n or "message" in n:
        # Filled Telegram speech bubble (exteraGram Solar style)
        r = s * 0.72
        draw.rounded_rectangle([cx - r, cy - r * 0.72, cx + r, cy + r * 0.56], radius=max(4, int(s * 0.44)), fill=rgba)
        draw.polygon([(cx - r * 0.48, cy + r * 0.42), (cx - r * 0.78, cy + r * 0.88), (cx - r * 0.08, cy + r * 0.52)], fill=rgba)
    elif "theme" in n or "draw" in n or "colors" in n or "palette" in n:
        # Paintbrush icon (Внешний вид — кисточка!)
        bw = s * 0.62
        # Bristles block (top)
        draw.rounded_rectangle([cx - bw, cy - s * 0.78, cx + bw, cy - s * 0.05], radius=max(2, int(s * 0.18)), fill=rgba)
        # Ferrule band + handle (bottom)
        draw.rounded_rectangle([cx - s * 0.18, cy - s * 0.08, cx + s * 0.18, cy + s * 0.80], radius=max(2, int(s * 0.16)), fill=rgba)
    elif "channel" in n:
        # Filled megaphone with 3 sound waves (Дайджест каналов)
        draw.polygon([(cx - s * 0.72, cy - s * 0.24), (cx + s * 0.26, cy - s * 0.66), (cx + s * 0.26, cy + s * 0.56), (cx - s * 0.72, cy + s * 0.18)], fill=rgba)
        draw.line([(cx - s * 0.46, cy + s * 0.16), (cx - s * 0.36, cy + s * 0.72)], fill=rgba, width=max(3, w + 1))
        # 3 crisp sound waves on right
        for dy in (-0.34, 0.0, 0.34):
            draw.line([(cx + s * 0.48, cy + dy * s * 0.7), (cx + s * 0.80, cy + dy * s)], fill=rgba, width=max(2, w))
    elif "copy" in n:
        draw.rounded_rectangle([cx - s * 0.25, cy - s * 0.68, cx + s * 0.65, cy + s * 0.35], radius=3, outline=rgba, width=w)
        draw.line([(cx - s * 0.58, cy - s * 0.32), (cx - s * 0.58, cy + s * 0.68), (cx + s * 0.30, cy + s * 0.68)], fill=rgba, width=w)
    elif "view_file" in n or "file" in n:
        draw.rounded_rectangle([cx - s * 0.58, cy - s * 0.72, cx + s * 0.58, cy + s * 0.72], radius=3, outline=rgba, width=w)
        for dy in (-0.22, 0.08, 0.38):
            draw.line([(cx - s * 0.30, cy + dy * s), (cx + s * 0.30, cy + dy * s)], fill=rgba, width=max(1, w - 1))
    elif "pip" in n or "customize" in n or "openin" in n:
        r = s * 0.72
        draw.rounded_rectangle([cx - r, cy - r * 0.72, cx + r, cy + r * 0.72], radius=3, outline=rgba, width=w)
        draw.rectangle([cx + r * 0.05, cy + r * 0.02, cx + r * 0.72, cy + r * 0.48], fill=rgba)
    else:
        # Clean Telegram rounded square / circle icon glyph
        r = s * 0.68
        draw.rounded_rectangle([cx - r, cy - r, cx + r, cy + r], radius=max(3, int(s * 0.3)), outline=rgba, width=w)
        ir = max(2, int(s * 0.18))
        draw.ellipse([cx - ir, cy - ir, cx + ir, cy + ir], fill=rgba)


def _draw_rounded_rect_per_corner(base_img, rect, fill_rgba, radii, stroke_w=0, stroke_rgba=None):
    x0, y0, x1, y1 = [int(round(c)) for c in rect]
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return
    if fill_rgba[3] == 0 and (stroke_w <= 0 or not stroke_rgba or stroke_rgba[3] == 0):
        return
    # Fast uniform corner path
    if radii is None or len(set(int(r) for r in radii)) == 1:
        rad = int(radii[0]) if radii else 0
        rad = min(rad, w // 2, h // 2)
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov, "RGBA")
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=rad,
                            fill=fill_rgba if fill_rgba[3] > 0 else None,
                            outline=stroke_rgba if (stroke_w > 0 and stroke_rgba and stroke_rgba[3] > 0) else None,
                            width=max(1, int(stroke_w)) if stroke_w > 0 else 0)
        base_img.alpha_composite(ov, (x0, y0))
        return
    # Per-corner radii [tl, tr, br, bl]
    tl, tr, br, bl = [min(int(r), w // 2, h // 2) for r in radii]
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.rectangle([0, max(tl, tr), w, h - max(bl, br)], fill=255)
    md.rectangle([max(tl, bl), 0, w - max(tr, br), h], fill=255)
    if tl > 0:
        md.pieslice([0, 0, tl * 2, tl * 2], 180, 270, fill=255)
    else:
        md.rectangle([0, 0, w // 2, h // 2], fill=255)
    if tr > 0:
        md.pieslice([w - tr * 2, 0, w, tr * 2], 270, 360, fill=255)
    else:
        md.rectangle([w // 2, 0, w, h // 2], fill=255)
    if br > 0:
        md.pieslice([w - br * 2, h - br * 2, w, h], 0, 90, fill=255)
    else:
        md.rectangle([w // 2, h // 2, w, h], fill=255)
    if bl > 0:
        md.pieslice([0, h - bl * 2, bl * 2, h], 90, 180, fill=255)
    else:
        md.rectangle([0, h // 2, w // 2, h], fill=255)
    layer = Image.new("RGBA", (w, h), fill_rgba)
    layer.putalpha(mask.point(lambda p: int(p * fill_rgba[3] / 255)))
    base_img.alpha_composite(layer, (x0, y0))


def render_view(img, v, clip_rect, stats):
    if v.visibility != MockView.VISIBLE or v._alpha <= 0.01:
        return
    x0, y0, x1, y1 = v.rect
    if x1 <= x0 or y1 <= y0:
        return
    # Check overflow outside screen
    if x1 > SCREEN_W + 4 and not isinstance(v.parent, MockHorizontalScrollView):
        stats["overflows"].append((type(v).__name__, getattr(v, "text", "")[:24], x1))

    # Intersect clip
    cx0, cy0, cx1, cy1 = max(x0, clip_rect[0]), max(y0, clip_rect[1]), min(x1, clip_rect[2]), min(y1, clip_rect[3])
    if cx1 <= cx0 or cy1 <= cy0:
        return

    # Background
    if v.bg_color is not None:
        rgba = argb_to_rgba(v.bg_color)
        if rgba[3] > 0:
            _draw_rounded_rect_per_corner(img, [cx0, cy0, cx1, cy1], rgba, None)
    elif isinstance(v.bg, MockRippleDrawable):
        if v.bg.bg_color is not None:
            rgba = argb_to_rgba(v.bg.bg_color)
            if rgba[3] > 0:
                if v.bg.circle:
                    ov = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
                    ImageDraw.Draw(ov, "RGBA").ellipse([0, 0, x1 - x0 - 1, y1 - y0 - 1], fill=rgba)
                    img.alpha_composite(ov, (x0, y0))
                else:
                    _draw_rounded_rect_per_corner(img, [x0, y0, x1, y1], rgba, [v.bg.radius_px] * 4)
    elif isinstance(v.bg, MockGradientDrawable):
        gd = v.bg
        rgba = argb_to_rgba(gd.colors[0] if gd.colors else gd.color)
        srgba = argb_to_rgba(gd.stroke_color) if gd.stroke_w > 0 else None
        if gd.shape == MockGradientDrawable.OVAL:
            ov = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            ImageDraw.Draw(ov, "RGBA").ellipse(
                [0, 0, x1 - x0 - 1, y1 - y0 - 1],
                fill=rgba if rgba[3] > 0 else None,
                outline=srgba if (srgba and srgba[3] > 0) else None,
                width=max(1, gd.stroke_w) if gd.stroke_w > 0 else 0,
            )
            img.alpha_composite(ov, (x0, y0))
        else:
            if gd.radii and len(gd.radii) >= 8:
                radii = [gd.radii[0], gd.radii[2], gd.radii[4], gd.radii[6]]
            elif gd.radius > 0:
                radii = [gd.radius] * 4
            else:
                radii = None
            _draw_rounded_rect_per_corner(img, [cx0, cy0, cx1, cy1], rgba, radii, gd.stroke_w, srgba)

    pl, pt, pr, pb = v.pad
    ix0, iy0, ix1, iy1 = x0 + pl, y0 + pt, x1 - pr, y1 - pb

    # ImageView
    if isinstance(v, MockImageView):
        iw, ih = max(1, ix1 - ix0), max(1, iy1 - iy0)
        if v.drawable is not None and isinstance(v.drawable, MockTgDrawable):
            stats["tg_icons"] += 1
            ov = Image.new("RGBA", (SCREEN_W, SCREEN_H), (0, 0, 0, 0))
            d = ImageDraw.Draw(ov, "RGBA")
            _draw_tg_icon(d, v.drawable.name, (ix0, iy0, ix1, iy1), argb_to_rgba(v.drawable.tint))
            img.alpha_composite(ov)
        elif v.bitmap is not None:
            resized = v.bitmap.img.resize((iw, ih), Image.NEAREST)
            img.alpha_composite(resized, (max(0, ix0), max(0, iy0)))

    # TextView / EditText
    elif isinstance(v, MockTextView):
        txt = v.text if v.text else v.hint
        col = v.text_color if v.text else v.hint_color
        if txt:
            # Track raw emojis in UI chrome
            if any(ord(ch) > 0x2600 for ch in txt):
                stats["emoji_texts"].append(txt[:28])
            font_px = max(10, int(round(v.text_size_dp * DENSITY)))
            font = get_font(v.typeface, font_px)
            lines = _wrap_text(txt, font, max(20, ix1 - ix0), 1 if v.single_line else v.max_lines)
            line_h = int(round(font_px * max(1.12, v.line_mult)))
            total_h = len(lines) * line_h
            vg = v.gravity & 112
            hg = v.gravity & 7
            if vg == MockGravity.CENTER_VERTICAL:
                ty = iy0 + max(0, (iy1 - iy0 - total_h) // 2)
            elif vg == MockGravity.BOTTOM:
                ty = iy1 - total_h
            else:
                ty = iy0
            # Render onto clipped overlay
            ov = Image.new("RGBA", (max(1, cx1 - cx0), max(1, cy1 - cy0)), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov, "RGBA")
            rgba = argb_to_rgba(col)
            for idx, ln in enumerate(lines):
                lw = _text_width(ln, font)
                if hg == MockGravity.CENTER_HORIZONTAL:
                    tx = ix0 + max(0, (ix1 - ix0 - lw) // 2)
                elif hg == MockGravity.RIGHT:
                    tx = ix1 - lw
                else:
                    tx = ix0
                od.text((tx - cx0, ty + idx * line_h - cy0), ln, font=font, fill=rgba)
            img.alpha_composite(ov, (cx0, cy0))

    # Children
    if isinstance(v, MockViewGroup):
        child_clip = (max(cx0, x0), max(cy0, y0), min(cx1, x1), min(cy1, y1))
        for c in v.children:
            render_view(img, c, child_clip, stats)


def draw_phone_backdrop(dark=True):
    """Realistic exteraGram dark chat background + status bar + bottom gesture bar."""
    bg = (0, 0, 0, 255) if dark else (238, 242, 248, 255)
    img = Image.new("RGBA", (SCREEN_W, SCREEN_H), bg)
    d = ImageDraw.Draw(img, "RGBA")
    # Simulated underlying Telegram chat items so floating windows/scrims look realistic
    f_hdr = get_font("medium", int(16 * DENSITY))
    f_sub = get_font("regular", int(13 * DENSITY))
    d.text((int(18 * DENSITY), int(7 * DENSITY)), "10:42", font=f_sub, fill=(235, 235, 240, 220))
    d.text((SCREEN_W - int(68 * DENSITY), int(7 * DENSITY)), "5G 84%", font=f_sub, fill=(235, 235, 240, 220))
    # Subtle fake underlying chat bubbles
    d.rounded_rectangle([int(16 * DENSITY), int(96 * DENSITY), int(250 * DENSITY), int(152 * DENSITY)],
                        radius=int(16 * DENSITY), fill=(26, 26, 30, 255))
    d.text((int(28 * DENSITY), int(112 * DENSITY)), "Оффтоп • 490 663 сообщения", font=f_sub, fill=(140, 145, 155, 255))
    d.rounded_rectangle([int(110 * DENSITY), int(170 * DENSITY), int(344 * DENSITY), int(224 * DENSITY)],
                        radius=int(16 * DENSITY), fill=(36, 76, 122, 255))
    d.text((int(126 * DENSITY), int(186 * DENSITY)), "Проверяем новый UI PixelAi", font=f_hdr, fill=(240, 245, 255, 255))
    return img


def draw_nav_pill(img):
    d = ImageDraw.Draw(img, "RGBA")
    pw, ph = int(112 * DENSITY), int(4 * DENSITY)
    px = (SCREEN_W - pw) // 2
    py = SCREEN_H - int(10 * DENSITY)
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=ph // 2, fill=(255, 255, 255, 160))


# -------------------- Plugin Harness --------------------

def install_render_stubs():
    def mod(name, **attrs):
        m = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[name] = m
        return m

    class _Dummy:
        def __init__(self, *a, **kw):
            pass
        def __getattr__(self, n):
            return lambda *a, **kw: _Dummy()

    class _ThemeMeta(type):
        def __getattr__(cls, name):
            if name.startswith("key_"):
                return name[4:]
            raise AttributeError(name)

    class _Theme(metaclass=_ThemeMeta):
        @staticmethod
        def isCurrentThemeDark():
            return True

        @staticmethod
        def getColor(key):
            # Real Telegram OLED dark theme tokens (from user's screenshots!)
            table = {
                "windowBackgroundWhite": 0xFF161618,
                "windowBackgroundGray": 0xFF000000,
                "windowBackgroundWhiteBlackText": 0xFFFFFFFF,
                "windowBackgroundWhiteGrayText": 0xFF8E8E93,
                "windowBackgroundWhiteGrayText2": 0xFF8E8E93,
                "windowBackgroundWhiteValueText": 0xFF4EA4F6,
                "windowBackgroundWhiteBlueText4": 0xFF4EA4F6,
                "windowBackgroundWhiteBlueHeader": 0xFF4EA4F6,
                "dialogBackground": 0xFF141416,
                "dialogBackgroundGray": 0xFF1E1E22,
                "dialogTextBlack": 0xFFFFFFFF,
                "dialogTextGray3": 0xFF8E8E93,
                "actionBarDefault": 0xFF121214,
                "actionBarDefaultTitle": 0xFFFFFFFF,
                "actionBarDefaultSubtitle": 0xFF8E8E93,
                "actionBarDefaultIcon": 0xFFFFFFFF,
                "chat_messagePanelBackground": 0xFF141416,
                "chat_messagePanelText": 0xFFFFFFFF,
                "chat_messagePanelHint": 0xFF8E8E93,
                "chat_messagePanelIcons": 0xFF9EA4AC,
                "chat_inBubble": 0xFF1D1D20,
                "chat_outBubble": 0xFF2B5278,
                "chat_messageTextIn": 0xFFFFFFFF,
                "chat_messageTextOut": 0xFFFFFFFF,
                "chat_inTimeText": 0xFF8E8E93,
                "chat_outTimeText": 0xFFA7C7E7,
                "chat_serviceBackground": 0xAA1C1C20,
                "divider": 0xFF26262A,
                "sheet_scrollUp": 0x44FFFFFF,
                "featuredStickers_addButton": 0xFF3390EC,
                "chats_actionBackground": 0xFF3390EC,
            }
            return table.get(str(key), 0)

        @staticmethod
        def createSelectorDrawable(color, maskType=1):
            return MockRippleDrawable(bg_color=0x00000000, circle=(maskType == 1))

        @staticmethod
        def createSimpleSelectorRoundRectDrawable(rad, bg_col, pressed_col):
            return MockRippleDrawable(bg_color=bg_col, radius_px=rad, circle=False)

    class _AndroidUtilities:
        density = DENSITY

        @staticmethod
        def dp(x):
            return int(round(float(x) * DENSITY))

        @staticmethod
        def bold():
            return "bold"

        @staticmethod
        def getTypeface(path):
            if "medium" in str(path).lower():
                return "medium"
            return "regular"

    class _Resources:
        def getIdentifier(self, name, kind, pkg):
            return 1001 if name else 0

        def getDrawable(self, rid):
            return MockTgDrawable(self._last_name if hasattr(self, "_last_name") else "icon")

    class _SmartResources:
        def __init__(self):
            self._id_to_name = {}
            self._next = 100

        def getIdentifier(self, name, kind, pkg):
            if not name:
                return 0
            self._next += 1
            self._id_to_name[self._next] = str(name)
            return self._next

        def getDrawable(self, rid):
            return MockTgDrawable(self._id_to_name.get(int(rid), "icon"))

    class _MockR:
        def __new__(cls, fn=None):
            return fn

    class _CubicBezierInterpolator:
        EASE_OUT_QUINT = _Dummy()
        EASE_OUT = _Dummy()
        EASE_IN = _Dummy()
        EASE_BOTH = _Dummy()
        DEFAULT = _Dummy()

        def __init__(self, *a):
            pass

    def _jclass(name):
        if "PorterDuffColorFilter" in name:
            return MockColorFilter
        if "PorterDuff$Mode" in name:
            return types.SimpleNamespace(SRC_IN="SRC_IN")
        if "CubicBezierInterpolator" in name:
            return _CubicBezierInterpolator
        if "ContextCompat" in name:
            return types.SimpleNamespace(getDrawable=lambda ctx, rid: ctx.getResources().getDrawable(rid))
        if "RectF" in name:
            return lambda l, t, r, b: types.SimpleNamespace(left=l, top=t, right=r, bottom=b)
        if "R$drawable" in name:
            return types.SimpleNamespace()  # falls through to _SmartResources.getIdentifier so name is preserved
        return _Dummy

    mod("java", dynamic_proxy=lambda *a: object, jarray=lambda t: (lambda v: v), jclass=_jclass, jint=int)
    mod("java.io", File=str)
    mod("android.content", ClipData=_Dummy, Context=types.SimpleNamespace(SENSOR_SERVICE="s", INPUT_METHOD_SERVICE="ime", CLIPBOARD_SERVICE="cb"), Intent=_Dummy)
    mod("android.graphics", Bitmap=MockBitmap, Canvas=MockCanvas, Paint=MockPaint, Rect=_Dummy, Typeface=MockTypeface)
    mod("android.graphics.drawable", GradientDrawable=MockGradientDrawable)
    mod("android.hardware", Sensor=_Dummy, SensorEventListener=object, SensorManager=_Dummy)
    mod("android.net", Uri=_Dummy)
    mod("android.os", Build=types.SimpleNamespace(VERSION=types.SimpleNamespace(SDK_INT=35), MANUFACTURER="nubia", MODEL="RedMagic"), Environment=_Dummy, Handler=_Dummy, Looper=_Dummy)
    mod("android.text", TextUtils=MockTextUtils)
    mod("android.util", TypedValue=MockTypedValue)
    mod("android.view", Gravity=MockGravity, KeyEvent=_Dummy, MotionEvent=_Dummy, Surface=_Dummy, SurfaceView=MockView, TextureView=MockView, View=MockView, ViewGroup=MockViewGroup)
    mod("android.view.animation", AccelerateInterpolator=_Dummy, DecelerateInterpolator=_Dummy, OvershootInterpolator=_Dummy)
    mod("android.webkit", WebView=MockView)
    mod("android.widget", EditText=MockEditText, FrameLayout=MockFrameLayout, HorizontalScrollView=MockHorizontalScrollView,
        ImageView=MockImageView, LinearLayout=MockLinearLayout, ScrollView=MockScrollView, TextView=MockTextView, Toast=_Dummy)
    mod("androidx.recyclerview.widget", RecyclerView=MockViewGroup)
    mod("org.telegram.messenger", AndroidUtilities=_AndroidUtilities, MediaController=_Dummy, MessagesController=_Dummy,
        NotificationCenter=types.SimpleNamespace(NotificationCenterDelegate=object), UserConfig=_Dummy, UserObject=_Dummy)
    mod("org.telegram.ui", ChatActivity=_Dummy, LaunchActivity=_Dummy)
    mod("org.telegram.ui.ActionBar", Theme=_Theme)
    mod("org.telegram.ui.Components", CubicBezierInterpolator=_CubicBezierInterpolator)
    mod("android_utils", R=_MockR, log=lambda *a, **k: None, run_on_ui_thread=lambda fn: fn())
    mod("base_plugin", AppEvent=types.SimpleNamespace(START="START", PAUSE="PAUSE", RESUME="RESUME"),
        BasePlugin=object, HookResult=_Dummy, MenuItemData=_Dummy, MenuItemType=_Dummy)
    mod("client_utils", get_last_fragment=lambda: None, NotificationCenterDelegate=object)
    mod("ui.settings", Divider=_Dummy, Header=_Dummy, Input=_Dummy, Selector=_Dummy, Switch=_Dummy, Text=_Dummy)

    return _SmartResources


class MockActivity:
    def __init__(self, res):
        self._res = res
        self._decor = MockFrameLayout(self)

    def getResources(self):
        return self._res

    def getPackageName(self):
        return "com.exteragram.messenger"

    def getWindow(self):
        return types.SimpleNamespace(getDecorView=lambda: self._decor)

    def getSystemService(self, s):
        return None


def render_tree_to_png(root_view, out_path, title_tag=""):
    img = draw_phone_backdrop(dark=True)
    measure_view(root_view, SCREEN_W, SCREEN_H)
    layout_view(root_view, 0, 0, SCREEN_W, SCREEN_H)
    stats = {"tg_icons": 0, "emoji_texts": [], "overflows": []}
    render_view(img, root_view, (0, 0, SCREEN_W, SCREEN_H), stats)
    draw_nav_pill(img)
    img.save(out_path)
    return img, stats


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    SmartRes = install_render_stubs()
    src = open(PLUGIN_PATH, "r", encoding="utf-8").read()
    ns = {"__file__": PLUGIN_PATH, "__name__": "pixel_ai_preview"}
    exec(compile(src, PLUGIN_PATH, "exec"), ns)

    with tempfile.TemporaryDirectory() as tmp:
        p = ns["PixelAiPlugin"]()
        p._cfg = {}
        p._storage = {}
        p.get_setting = lambda k, d=None: p._storage.get(k, p._cfg.get(k, d))
        p.set_setting = lambda k, v: (p._storage.__setitem__(k, v), p._cfg.__setitem__(k, v))
        p._data_dir = lambda: tmp
        p._code_dir = lambda: tmp
        p._notify = lambda *a, **k: None
        p._on_ui = lambda fn: fn()
        p._sync_back_callback = lambda: None
        p._bring_pet_to_front = lambda: None
        p._hide_keyboard = lambda: None
        p._hop = lambda *a: None
        p._set_expr = lambda *a: None
        p._spawn_particle = lambda *a: None
        p._say_custom = lambda *a, **k: None
        p._dp = lambda v: float(v) * DENSITY
        p._x = 120.0
        p._y = 560.0
        p._w = 96
        p._h = 96
        p._decor = MockFrameLayout()
        p._incognito_hidden = False
        p._coins = []
        p._panel = None
        p._input = None
        p._chat_panel = None
        p._models_panel = None
        p._local_hub = None
        p._editor = None
        p._pic_card = None
        p._chat_log = [
            {"role": "sys", "text": "Сегодня", "t": 1700000000},
            {"role": "user", "text": "Найди лучший сорт манго и покажи пример кода на Python", "t": 1700000010},
            {"role": "bot", "text": "По опросам дегустаторов на первом месте **Альфонсо (Alphonso)** — кремовая мякоть без волокон.\n```python\nmangos = ['Alphonso', 'Kesar', 'Ataulfo']\nprint(mangos[0])\n```\nСохранить заметку в файл?", "t": 1700000060, "tools": ["web_search(лучший сорт манго)", "fetch_url(wikipedia.org)"]},
            {"role": "user", "text": "Да, круто, спасибо!", "t": 1700000120},
        ]
        p._chats = [{"id": 1, "title": "Чат 1", "t": 1700000000, "log": p._chat_log}]
        p._chat_next = 2
        p._cfg.update({
            "ui_theme": 0,
            "ui_accent": 0,
            "pet_mascot": 2,  # Gemini or Codex
            "pet_name": "PixelAi",
            "ai_provider": 1,
            "ai_model": 0,
            "chip_perm": True,
            "chip_think": True,
            "chip_web": True,
            "chip_files": True,
            "chip_chat": True,
            "chip_style": False,
        })

        act = MockActivity(SmartRes())
        p._current_activity = lambda: act
        p._safe_insets = lambda a: (STATUS_H, NAV_H, SCREEN_W, SCREEN_H)
        p._add_to_window = lambda a, v: act._decor.addView(v, LayoutParams(MATCH_PARENT, MATCH_PARENT))
        p._remove_view = lambda v: act._decor.removeView(v) if v else None

        screens = []

        def capture(name, label, builder):
            act._decor.removeAllViews()
            p._decor.removeAllViews()
            try:
                builder()
                root = act._decor.children[-1] if act._decor.children else (
                    p._decor.children[-1] if p._decor.children else None)
                if root is None:
                    print(f"[WARN] {name}: no view attached!")
                    return
                out_p = os.path.join(OUT_DIR, f"{name}.png")
                im, st = render_tree_to_png(root, out_p, label)
                screens.append((label, im))
                print(f"[OK] {name}.png | tg_icons={st['tg_icons']} | emojis={len(st['emoji_texts'])} {st['emoji_texts'][:4]} | overflows={len(st['overflows'])}")
            except Exception as e:
                import traceback
                print(f"[FAIL] {name}: {e}")
                traceback.print_exc()

        capture("01_chat_full", "Full Chat", lambda: (p._build_chat_rich(act, True), p._chat_title(), p._chat_render()))
        capture("02_chat_floating", "Floating Chat", lambda: (p._build_chat_rich(act, False), p._chat_title(), p._chat_render()))
        capture("03_menu_sheet", "Menu Sheet", lambda: p._build_list_panel(
            "Меню питомца",
            [
                ("💬 Открыть чат\nИстория и AI-инструменты", lambda: None),
                ("🤖 Модель и провайдер\nOpenRouter • DeepSeek V3", lambda: None),
                ("🛡 Разрешения агента\nФайлы, поиск и лимиты", lambda: None),
                ("🎨 Внешний вид\nТема Telegram, маскот и шапки", lambda: None),
                ("📰 Дайджест каналов\nСводка по 5 каналам", lambda: None),
                ("⚙ Настройки плагина\nВсе параметры", lambda: None),
            ],
            "Режим: Авто • Лимит: 12 400 / 200 000 ток.",
        ))
        capture("04_input_dialog", "Input Sheet", lambda: p._build_input(
            "Новый API-ключ",
            [
                {"key": "k1", "hint": "API-ключ провайдера", "placeholder": "sk-or-v1-…", "value": ""},
                {"key": "k2", "hint": "Имя питомца", "placeholder": "PixelAi", "value": "PixelAi"},
            ],
            lambda: None,
        ))
        capture("05_models_catalog", "Models Catalog", lambda: p._build_models_browser())
        capture("06_local_hub", "Local Models", lambda: p._build_local_hub())

        # Pic card
        sample_bmp = MockBitmap(224, 168)
        d_bmp = ImageDraw.Draw(sample_bmp.img, "RGBA")
        d_bmp.rectangle([0, 0, 224, 168], fill=(35, 65, 110, 255))
        d_bmp.ellipse([60, 30, 164, 134], fill=(245, 190, 75, 255))
        capture("07_pic_card", "Pic Card", lambda: p._show_pet_pic_card(sample_bmp, "Котик на закате", "cat"))
        capture("08_pixel_studio", "Pixel Studio", lambda: p._build_sprite_editor("default", "Обычный (idle)", mode="sprite"))

        def _cap_hero_bottom():
            saved_log = list(p._chat_log)
            p._chat_log = []
            p._chats = [{"id": 1, "title": "Чат 1", "t": 1700000000, "log": p._chat_log}]
            p._cfg["ui_chips_pos"] = 1
            p._cfg["ai_api_key"] = "sk-test-demo-key"
            p._storage["ai_api_key"] = "sk-test-demo-key"
            p._build_chat_rich(act, True)
            p._chat_title()
            p._chat_render()
            p._cfg["ui_chips_pos"] = 0
            p._chat_log = saved_log
        capture("09_hero_empty_chat", "Hero + Bottom Chips", _cap_hero_bottom)
        capture("10_skills_manager", "AI Skills", lambda: p._show_skills_manager())
        def _cap_photo_picker():
            p._scan_recent_images = lambda limit=30, album="recent": [
                (1700000000 - i * 60, f"/fake/IMG_{i}.jpg", f"IMG_2026_{i}.jpg", "Недавние") for i in range(9)
            ]
            p._build_photo_picker("recent")
        capture("11_photo_picker", "Photo Picker", _cap_photo_picker)
        def _cap_plan_steps():
            saved_log = list(p._chat_log)
            p._chat_log = [
                {"role": "user", "text": "Сделай систему уведомлений для моего проекта", "t": 1700000000},
                {
                    "role": "bot",
                    "text": "Готово! Я составил пошаговый план (`notifications/plan.md`) и список шагов выполнения.",
                    "t": 1700000055,
                    "elapsed": 7,
                    "tools": ["web_search(notifications)", "todo(4)"],
                    "plan_title": "План реализации",
                    "plan_proceed": True,
                    "plan": [
                        {"step": "Изучить требования к системе уведомлений", "status": "done"},
                        {"step": "Создать интерфейсы каналов доставки", "status": "in_progress"},
                        {"step": "Настроить очередь повторных попыток", "status": "pending"},
                        {"step": "Провести тестирование и проверку API", "status": "pending"},
                    ],
                },
            ]
            p._chats = [{"id": 1, "title": "Чат 1", "t": 1700000060, "log": p._chat_log}]
            p._cfg["ai_task_profile"] = 1
            p._build_chat_rich(act, True)
            p._chat_title()
            p._chat_render()
            p._chat_log = saved_log
        capture("12_chat_plan_steps", "Antigravity Plan & Steps", _cap_plan_steps)
        capture("13_settings_search", "Settings Search", lambda: p._build_settings_search(""))

        # Build combined contact sheet (4x2)
        if screens:
            tw, th = 360, 780
            cols = 4
            rows = math.ceil(len(screens) / cols)
            pad = 24
            hdr_h = 36
            sheet = Image.new("RGBA", (cols * (tw + pad) + pad, rows * (th + hdr_h + pad) + pad), (18, 18, 22, 255))
            sd = ImageDraw.Draw(sheet, "RGBA")
            hf = get_font("medium", 20)
            for i, (lbl, im) in enumerate(screens):
                r, c = divmod(i, cols)
                ox = pad + c * (tw + pad)
                oy = pad + r * (th + hdr_h + pad)
                sd.text((ox + 4, oy + 6), lbl, font=hf, fill=(230, 235, 245, 255))
                thumb = im.resize((tw, th), Image.LANCZOS)
                sheet.alpha_composite(thumb, (ox, oy + hdr_h))
                sd.rounded_rectangle([ox - 1, oy + hdr_h - 1, ox + tw, oy + hdr_h + th], radius=16, outline=(60, 65, 75, 255), width=2)
            sheet_path = os.path.join(OUT_DIR, "all_screens.png")
            sheet.save(sheet_path)
            print(f"\n[SAVED] Contact sheet: {sheet_path}")


if __name__ == "__main__":
    main()
