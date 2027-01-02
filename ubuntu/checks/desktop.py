#!/usr/bin/python3 -I
"""Read GNOME's view of this desktop, without opening apps, keyrings or files."""
import argparse
import json
import os
from pathlib import Path
import pwd
import sys

APPS = {
    "codex": ("chatgpt.desktop", "codex-desktop", "chatgpt"),
    "cc-switch": ("cc-switch.desktop", "cc-switch", "cc-switch"),
    "ikuuu": ("org.ikuuu.vpn.desktop", "ikuuu-vpn", "org.ikuuu.vpn"),
}


def visibility(entry, record, installed, has_icon, pinned):
    """Look up the winning entry, including user overrides. Never read its arguments."""
    desktop, command, icon = record
    expected = "/usr/local/bin/" + command
    if entry is None:
        return {"visible": False, "pinned": False, "icon": False}
    return {"visible": bool(entry.should_show() and entry.get_id() == desktop and
                            entry.get_executable() == expected and installed(expected)),
            "pinned": desktop in pinned,
            "icon": bool(entry.get_string("Icon") == icon and has_icon(icon))}


def display_state(physical, logical):
    if len(physical) != 1 or len(logical) != 1:
        return {"single": False, "internal_panel": False}
    spec, modes, attrs = physical[0]
    group = logical[0]
    current = [m for m in modes if m[-1].get("is-current", False)]
    if len(current) != 1 or len(group[5]) != 1 or group[5][0][0] != spec[0]:
        return {"single": False, "internal_panel": False}
    _, w, h, hz, *_ = current[0]
    scale = float(group[2])
    rotation = int(group[3])
    if scale <= 0 or rotation not in range(8):
        return {"single": False, "internal_panel": False}
    a, b = (h, w) if rotation % 2 else (w, h)
    return {"single": True, "physical": [int(w), int(h)], "hz": round(float(hz), 2),
            "scale": scale, "transform": rotation, "logical": [round(a/scale), round(b/scale)],
            "internal_panel": bool(spec[0] == "DSI-1" and attrs.get("is-builtin") and
                                   (w, h) == (1080, 2400) and rotation < 4)}


def inspect(names):
    import dbus
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, Gio, Gtk
    if not Gtk.init_check([])[0]:
        raise RuntimeError("GTK unavailable")
    display = Gdk.Display.get_default()
    bus = dbus.SessionBus()
    owner = bus.get_name_owner("org.gnome.Mutter.DisplayConfig")
    state = dbus.Interface(bus.get_object(owner, "/org/gnome/Mutter/DisplayConfig", introspect=False),
                           "org.gnome.Mutter.DisplayConfig").GetCurrentState(timeout=8)
    keyboard = Gio.Settings.new("org.gnome.desktop.input-sources").get_value("sources").unpack()
    fav = Gio.Settings.new("org.gnome.shell").get_strv("favorite-apps")
    icons = Gtk.IconTheme.get_default()
    available = {name: visibility(Gio.DesktopAppInfo.new(APPS[name][0]), APPS[name],
                                  lambda cmd: os.access(cmd, os.X_OK), icons.has_icon, fav) for name in names}
    return {"wayland": bool(display and display.get_name().startswith("wayland-")),
            "shell": bool(bus.name_has_owner("org.gnome.Shell")),
            "portal": bool(bus.name_has_owner("org.freedesktop.portal.Desktop")),
            "display": display_state(state[1], state[2]),
            "on_screen_keyboard": Gio.Settings.new("org.gnome.desktop.a11y.applications")
                                          .get_boolean("screen-keyboard-enabled"),
            "pinyin": ("ibus", "libpinyin") in keyboard and os.access("/usr/libexec/ibus-engine-libpinyin", os.X_OK),
            "english": ("xkb", "us") in keyboard,
            "unique_inputs": len(set(keyboard)) == len(keyboard),
            "proxy_writable": Gio.Settings.new("org.gnome.system.proxy").is_writable("mode"),
            "apps": available}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apps", action="store_true", help="Also check Codex and CC Switch in the app menu")
    parser.add_argument("--ikuuu", action="store_true", help="Check the optional launcher without running it")
    parser.add_argument("--panel", action="store_true", help="Require the K30's single internal DSI display")
    a = parser.parse_args()
    if (os.geteuid() != 1000 or pwd.getpwuid(1000).pw_name != "picasso" or
            not Path("/etc/picasso-ubuntu").is_file() or os.environ.get("XDG_SESSION_TYPE") != "wayland"):
        sys.exit("Run as picasso in the Ubuntu Wayland session")
    apps = (["codex", "cc-switch"] if a.apps else []) + (["ikuuu"] if a.ikuuu else [])
    try:
        report = inspect(apps)
    except Exception as error:
        sys.exit("GNOME, GTK or the session bus is not ready (%s)." % type(error).__name__)
    print(json.dumps(report, sort_keys=True))
    if (not all(report[k] for k in ("wayland", "shell", "portal", "on_screen_keyboard", "pinyin", "english",
                                    "unique_inputs", "proxy_writable")) or
            not report["display"]["single"] or a.panel and not report["display"]["internal_panel"] or
            not all(v["visible"] and v["icon"] for v in report["apps"].values())):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
