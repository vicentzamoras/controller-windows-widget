from dataclasses import replace

from sc2tray import i18n, icons, tray
from sc2tray.state import ControllerState

LIVE = ControllerState(battery_pct=78, connected=True, provisional=False, connection="receiver",
                       receiver=True, signal_dbm=-52, eta_min=190, last_seen="14:32")


def test_tooltip_live():
    assert tray.tooltip(LIVE) == ("Steam Controller 2: 78 %\nCon batería · Puck\n"
                                  "Señal excelente (−52 dBm)\nQuedan ~3 h 10 min")


def test_tooltip_states():
    charging = replace(LIVE, charging=True, docked=True, signal_dbm=None, eta_min=80)
    assert tray.tooltip(charging).splitlines()[1:] == ["Cargando · Puck · en el dock", "Lleno en ~1 h 20 min"]
    off = replace(LIVE, connected=False, provisional=True, connection="", signal_dbm=None, eta_min=None)
    assert tray.tooltip(off).splitlines() == ["Steam Controller 2: sin conexión",
                                              "Mando apagado o fuera de alcance", "Último nivel: 78 % (14:32)"]
    assert tray.status(replace(off, receiver=False)) == "Receptor no conectado"
    assert tray.status(replace(off, docked=True)) == "Apagado en el dock · cargando"
    assert tray.status(replace(LIVE, connection="usb", charging=True, charged=True)) == "Cargado · USB-C"
    assert len(tray.tooltip(LIVE)) <= tray.TOOLTIP_MAX


def test_tooltip_english():
    i18n.use("en")
    assert tray.tooltip(LIVE) == ("Steam Controller 2: 78%\nOn battery · Puck\n"
                                  "Excellent signal (−52 dBm)\n~3 h 10 min left")
    off = replace(LIVE, connected=False, provisional=True, connection="", signal_dbm=None, eta_min=None)
    assert tray.tooltip(off).splitlines() == ["Steam Controller 2: disconnected",
                                              "Controller off or out of range", "Last level: 78% (14:32)"]


def test_icon_kind():
    assert icons.kind_of(LIVE, 15) == icons.NORMAL
    assert icons.kind_of(replace(LIVE, battery_pct=15), 15) == icons.LOW
    assert icons.kind_of(replace(LIVE, charging=True), 15) == icons.CHARGING
    assert icons.kind_of(replace(LIVE, charging=True, charged=True), 15) == icons.FULL
    assert icons.kind_of(replace(LIVE, connected=False, docked=True), 15) == icons.DOCK
    assert icons.kind_of(replace(LIVE, connected=False), 15) == icons.OFF
    assert icons.render(icons.CHARGING, 46, False, 20).size == (20, 20)


def test_native_glyphs():
    assert icons.glyphs(icons.TASKBAR, icons.NORMAL, 78) == (0xF8D0, 0xF8D8)
    assert icons.glyphs(icons.TASKBAR, icons.LOW, 3) == (0xF8D0, 0xF8D1)          # never quite empty
    assert icons.glyphs(icons.TASKBAR, icons.CHARGING, 20) == (0xF8DB, 0xF8D2)
    assert icons.glyphs(icons.TASKBAR, icons.CHARGING, 100) == (0xF8DB, 0xF8E3)
    assert icons.glyphs(icons.TASKBAR, icons.FULL, 100) == (0xF8E4, 0xF8EC)
    assert icons.glyphs(icons.FLUENT, icons.NORMAL, 100) == (0xEBA0, 0xEBAA)
    assert icons.glyphs(icons.FLUENT, icons.CHARGING, 46) == (0xEBAB, 0xEBB0)
    for style in (icons.TASKBAR, icons.FLUENT):
        assert icons.glyphs(style, icons.NORMAL, -1)[1] is None                   # level unknown
        assert icons.glyphs(style, icons.OFF, 78)[1] is icons.glyphs(style, icons.DOCK, 78)[1] is None


def test_native_icon_falls_back_to_the_drawn_one(monkeypatch):
    drawn = icons.render(icons.NORMAL, 78, False, 16)
    for font in ("missing.ttf", icons.WINDOWS / "Fonts/arial.ttf"):               # no font, or no battery in it
        monkeypatch.setitem(icons.FONTS, icons.TASKBAR, font)
        icons._native_font.cache_clear()
        assert icons.render(icons.NORMAL, 78, False, 16, icons.TASKBAR) == drawn
        assert icons.TASKBAR not in icons.available()
        app = make_app()
        app.cfg["icon_style"] = icons.TASKBAR
        assert app.icon_style() == icons.DRAWN
    icons._native_font.cache_clear()


def test_icons_are_centred():
    for style in icons.available():
        for size in (16, 20, 24, 28, 32, 40):
            alpha = icons.render(icons.NORMAL, 78, False, size, style).getchannel("A")
            x0, y0, x1, y1 = alpha.point(lambda a: 255 if a > 60 else 0).getbbox()
            assert abs(x0 - (size - x1)) <= 1 and abs(y0 - (size - y1)) <= 1, (style, size)


class FakeIcon:
    def __init__(self):
        self.sent = []

    def notify(self, message, title):
        self.sent.append(title)


def make_app():
    app = object.__new__(tray.App)
    app.cfg = {"notify_low": True, "low_threshold": 15, "notify_full": True, "notify_disconnect": False,
               "language": "system"}
    app.icon = FakeIcon()
    app._low_notified = False
    return app


def test_low_battery_notifies_once_until_recharged():
    app = make_app()
    for pct in (16, 15, 14, 13):
        app._notify(replace(LIVE, battery_pct=pct + 1), replace(LIVE, battery_pct=pct))
    assert app.icon.sent == ["Batería baja: 15 %"]
    app._notify(LIVE, replace(LIVE, battery_pct=13, charging=True))      # put on charge: re-arms
    app._notify(LIVE, replace(LIVE, battery_pct=12))
    assert app.icon.sent == ["Batería baja: 15 %", "Batería baja: 12 %"]


def test_full_and_disconnect():
    app = make_app()
    app._notify(replace(LIVE, charging=True), replace(LIVE, charging=True, charged=True))
    assert app.icon.sent == ["Carga completa"]
    app._notify(LIVE, replace(LIVE, connected=False))
    assert app.icon.sent == ["Carga completa"]                           # off by default
    app.cfg["notify_disconnect"] = True
    app._notify(LIVE, replace(LIVE, connected=False))
    assert app.icon.sent[-1] == "Mando desconectado"


def test_menu_labels_follow_the_language():
    app = make_app()
    assert app.melodies()[0] == ("ticktock", "Tic-tac")
    assert app.languages() == [("system", "Según el sistema"), ("es", "Español"), ("en", "English")]
    i18n.use("en")
    assert app.melodies()[0] == ("ticktock", "Tick-tock")
    assert dict(app.toggles())["notify_low"] == "Notify on low battery (15%)"
    app._notify(replace(LIVE, battery_pct=16), replace(LIVE, battery_pct=14))
    assert app.icon.sent == ["Low battery: 14%"]
