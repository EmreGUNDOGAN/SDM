"""Motion rules shared with Stenwick Alerts (alerts_ui/motion.py, TASARIM_REHBERI §4).

- Click: a thin ring grows 6 px around the pressed button and fades (~180 ms).
- Page switch: the new page slides in 12 px from the right while fading in (~160 ms).
- Cards: rise 12 px + fade in (~240 ms), staggered 60 ms.
Everything is skipped when Windows "Show animations" is off. QVariantAnimation (vsync), never
QTimer steps; top-level windows are never moved per frame.
"""
from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QApplication, QGraphicsOpacityEffect, QWidget

from ui import theme

RING_MS = 180
PAGE_MS = 160
CARD_MS = 240
CARD_STAGGER = 60
GROW = 6


def animate(owner, start, end, ms, on_value, on_done=None, easing=QEasingCurve.Type.OutCubic):
    """One-shot animation owned by `owner`; jumps to the end when animations are off."""
    if not theme.animations_enabled():
        on_value(end)
        if on_done:
            on_done()
        return None
    anim = QVariantAnimation(owner, startValue=start, endValue=end, duration=ms)
    anim.setEasingCurve(easing)
    anim.valueChanged.connect(on_value)
    if on_done:
        anim.finished.connect(on_done)
    anim.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim


def retarget(owner, key, start, end, ms, on_value, easing=QEasingCurve.Type.OutCubic):
    """Like animate(), but a running animation under the same `key` on `owner` is stopped first, so a hover or
    state change interrupted halfway turns back from where it is."""
    runs = owner.__dict__.setdefault('_motion_runs', {})
    old = runs.pop(key, None)
    if old is not None:
        try:
            old.stop()
        except RuntimeError:  # already finished and deleted
            pass
    anim = animate(owner, start, end, ms, on_value, easing=easing)
    if anim:
        runs[key] = anim


def loop(owner, ms, on_value):
    """Endless 0→1 phase (chevron flow). Caller stops it when hidden or paused."""
    anim = QVariantAnimation(owner, startValue=0.0, endValue=1.0, duration=ms)
    anim.setLoopCount(-1)
    anim.valueChanged.connect(on_value)
    return anim


class ClickRing(QWidget):
    """Short-lived overlay drawn above a button; never takes input."""

    def __init__(self, button: QAbstractButton, color: str):
        top = button.window()
        super().__init__(top)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._color = QColor(color)
        self._t = 0.0
        tl = button.mapTo(top, QPoint(0, 0))
        self._inner = QRectF(GROW, GROW, button.width(), button.height())
        self.setGeometry(tl.x() - GROW, tl.y() - GROW, button.width() + 2 * GROW, button.height() + 2 * GROW)
        self._radius = min(17.0, button.height() / 2)
        self.show()
        self.raise_()
        animate(self, 0.0, 1.0, RING_MS, self._step, self.close)

    def _step(self, v):
        self._t = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QColor(self._color)
        c.setAlphaF(0.55 * (1 - self._t))
        p.setPen(QPen(c, 2))
        g = GROW * self._t
        p.drawRoundedRect(self._inner.adjusted(-g, -g, g, g), self._radius + g, self._radius + g)


class ClickFeedback(QObject):
    def eventFilter(self, obj, e):
        if (e.type() == QEvent.Type.MouseButtonPress and isinstance(obj, QAbstractButton)
                and obj.isEnabled() and obj.isVisible() and obj.window() is not obj
                and theme.animations_enabled()):
            ClickRing(obj, theme.C['coral'] if obj.property('danger') else theme.C['acc'])
        return False


_installed = None


def install():
    global _installed
    if _installed is None and QApplication.instance():
        _installed = ClickFeedback(QApplication.instance())
        QApplication.instance().installEventFilter(_installed)


_running = {}  # widget id -> (animation, final position): a new fade interrupts the old one cleanly


def _fade_rise(w: QWidget, dx: int, dy: int, ms: int):
    if not theme.animations_enabled() or not w.isVisible():
        return
    old = _running.pop(id(w), None)
    if old:
        old[0].stop()          # stop first: its effect is deleted by setGraphicsEffect below
        w.move(old[1])
    effect = QGraphicsOpacityEffect(w)
    w.setGraphicsEffect(effect)
    end = w.pos()

    def step(v):
        effect.setOpacity(v)
        w.move(end.x() + round(dx * (1 - v)), end.y() + round(dy * (1 - v)))

    def done():
        _running.pop(id(w), None)
        w.move(end)
        w.setGraphicsEffect(None)
    anim = animate(w, 0.0, 1.0, ms, step, done)
    if anim:
        _running[id(w)] = (anim, end)


def slide_in(w: QWidget):
    _fade_rise(w, 12, 0, PAGE_MS)


def rise_in(cards: list):
    for i, card in enumerate(cards):
        QTimer.singleShot(i * CARD_STAGGER, card, lambda c=card: _fade_rise(c, 0, 12, CARD_MS))
