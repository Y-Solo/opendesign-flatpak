#!/usr/bin/env python3
"""GNOME tray indicator (StatusNotifierItem / AppIndicator) for OpenCode and OpenDesign Flatpaks.

Usage: od-tray-indicator.py opencode|opendesign

Shows an icon in the GNOME top bar (AppIndicator extension) while the target
Flatpak is running. Left click or "Ouvrir" launches the app; "Arrêter" runs
`flatpak kill <app-id>`. The icon disappears when the app is stopped.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib

try:
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import GLibUnix

    signal_add = GLibUnix.signal_add
except Exception:  # pragma: no cover - older GLib
    signal_add = GLib.unix_signal_add

FLATPAK = "/usr/bin/flatpak"

APPS = {
    "opencode": {
        "app_id": "io.github.ysolo.OpenCode",
        "title": "OpenCode",
        "icon": "io.github.ysolo.OpenCode",
        "open_label": "Ouvrir OpenCode",
        "stop_label": "Arrêter OpenCode",
    },
    "opendesign": {
        "app_id": "app.nexu.OpenDesign",
        "title": "OpenDesign",
        "icon": "app.nexu.OpenDesign",
        "open_label": "Ouvrir OpenDesign",
        "stop_label": "Arrêter OpenDesign",
    },
}

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="SecondaryActivate">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="ContextMenu">
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
    </method>
    <method name="Scroll">
      <arg type="i" name="delta" direction="in"/>
      <arg type="s" name="orientation" direction="in"/>
    </method>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="i" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="OverlayIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="AttentionIconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionMovieName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewAttentionIcon"/>
    <signal name="NewOverlayIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus">
      <arg type="s" name="status"/>
    </signal>
    <signal name="NewMenu"/>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="ai" name="update" direction="out"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg type="a(isvu)" name="events" direction="in"/>
      <arg type="ai" name="idErrors" direction="out"/>
    </method>
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps" direction="out"/>
      <arg type="a(ia{sv})" name="removedProps" direction="out"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision" direction="out"/>
      <arg type="i" name="parent" direction="out"/>
    </signal>
  </interface>
</node>
"""

SNI_INFO = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
MENU_INFO = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]

ITEM_OPEN = 1
ITEM_SEP = 2
ITEM_QUIT = 3


class Indicator:
    def __init__(self, key: str):
        self.key = key
        self.cfg = APPS[key]
        self.app_id = self.cfg["app_id"]
        self.conn: Gio.DBusConnection | None = None
        self.bus_name: str | None = None
        self.seq = 0
        self.revision = 1
        self.sni_props = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", f"{key}-tray"),
            "Title": GLib.Variant("s", self.cfg["title"]),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("i", 0),
            "IconName": GLib.Variant("s", self.cfg["icon"]),
            "IconPixmap": GLib.Variant("a(iiay)", []),
            "OverlayIconName": GLib.Variant("s", ""),
            "OverlayIconPixmap": GLib.Variant("a(iiay)", []),
            "AttentionIconName": GLib.Variant("s", ""),
            "AttentionIconPixmap": GLib.Variant("a(iiay)", []),
            "AttentionMovieName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant(
                "(sa(iiay)ss)",
                (self.cfg["icon"], [], self.cfg["title"], "En cours d'exécution"),
            ),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/MenuBar"),
        }
        self.menu_props = {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", []),
        }

    # ---- app control -----------------------------------------------------
    def is_running(self) -> bool:
        try:
            out = subprocess.run(
                [FLATPAK, "ps", "--columns=application"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return self.app_id in out.stdout.split()
        except Exception:
            return False

    def open_app(self) -> None:
        subprocess.Popen(
            [FLATPAK, "run", "--user", self.app_id],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def stop_app(self) -> None:
        subprocess.Popen(
            [FLATPAK, "kill", self.app_id],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    # ---- menu ------------------------------------------------------------
    def _item_props(self, item_id: int) -> dict:
        if item_id == 0:
            return {
                "children-display": GLib.Variant("s", "submenu"),
                "visible": GLib.Variant("b", True),
            }
        if item_id == ITEM_OPEN:
            return {
                "label": GLib.Variant("s", self.cfg["open_label"]),
                "enabled": GLib.Variant("b", True),
                "visible": GLib.Variant("b", True),
                "type": GLib.Variant("s", "standard"),
            }
        if item_id == ITEM_SEP:
            return {
                "type": GLib.Variant("s", "separator"),
                "visible": GLib.Variant("b", True),
            }
        if item_id == ITEM_QUIT:
            return {
                "label": GLib.Variant("s", self.cfg["stop_label"]),
                "enabled": GLib.Variant("b", True),
                "visible": GLib.Variant("b", True),
                "type": GLib.Variant("s", "standard"),
            }
        return {}

    def _children(self, item_id: int) -> list[int]:
        return [ITEM_OPEN, ITEM_SEP, ITEM_QUIT] if item_id == 0 else []

    def _layout(self, item_id: int):
        children = [
            GLib.Variant("(ia{sv}av)", self._layout(child))
            for child in self._children(item_id)
        ]
        return (item_id, self._item_props(item_id), children)

    def _activate_item(self, item_id: int, event_id: str = "clicked") -> None:
        if item_id == ITEM_OPEN:
            self.open_app()
        elif item_id == ITEM_QUIT:
            self.stop_app()

    # ---- D-Bus handlers --------------------------------------------------
    def _sni_method(self, conn, sender, path, iface, method, params, invocation):
        if method in ("Activate", "SecondaryActivate"):
            self.open_app()
            invocation.return_value(None)
        elif method in ("ContextMenu", "Scroll"):
            invocation.return_value(None)
        else:
            invocation.return_value(None)

    def _sni_get_prop(self, conn, sender, path, iface, prop):
        return self.sni_props.get(prop)

    def _menu_method(self, conn, sender, path, iface, method, params, invocation):
        if method == "GetLayout":
            parent_id, _depth, _names = params.unpack()
            if parent_id == 0:
                layout = self._layout(0)
            else:
                layout = self._layout(parent_id)
            invocation.return_value(
                GLib.Variant("(u(ia{sv}av))", (self.revision, layout))
            )
        elif method == "GetGroupProperties":
            ids, _names = params.unpack()
            props = [(i, self._item_props(i)) for i in ids]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (props,)))
        elif method == "GetProperty":
            item_id, name = params.unpack()
            value = self._item_props(item_id).get(name)
            if value is None:
                value = GLib.Variant("s", "")
            invocation.return_value(GLib.Variant("(v)", (value,)))
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
        elif method == "Event":
            item_id, event_id, _data, _ts = params.unpack()
            self._activate_item(item_id, event_id)
            invocation.return_value(None)
        elif method == "EventGroup":
            (events,) = params.unpack()
            for event in events:
                try:
                    self._activate_item(int(event[0]), str(event[1]))
                except Exception:
                    pass
            invocation.return_value(GLib.Variant("(ai)", ([],)))
        else:
            invocation.return_value(None)

    def _menu_get_prop(self, conn, sender, path, iface, prop):
        return self.menu_props.get(prop)

    # ---- lifecycle -------------------------------------------------------
    def start_item(self) -> bool:
        if self.conn is not None:
            return True
        try:
            conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            conn.register_object(
                "/StatusNotifierItem", SNI_INFO, self._sni_method, self._sni_get_prop, None
            )
            conn.register_object(
                "/MenuBar", MENU_INFO, self._menu_method, self._menu_get_prop, None
            )
            self.seq += 1
            bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-{self.seq}"
            Gio.bus_own_name_on_connection(conn, bus_name, Gio.BusNameOwnerFlags.NONE, None, None)
            self.conn = conn
            self.bus_name = bus_name
            # Registering can fail if the AppIndicator extension is not ready yet;
            # the poll loop retries on the next tick.
            conn.call_sync(
                "org.kde.StatusNotifierWatcher",
                "/StatusNotifierWatcher",
                "org.kde.StatusNotifierWatcher",
                "RegisterStatusNotifierItem",
                GLib.Variant("(s)", (bus_name,)),
                None,
                Gio.DBusCallFlags.NONE,
                2000,
                None,
            )
            return True
        except Exception as exc:
            print(f"{self.key}: tray registration failed: {exc}", file=sys.stderr, flush=True)
            self.stop_item()
            return False

    def stop_item(self) -> None:
        conn, self.conn = self.conn, None
        self.bus_name = None
        if conn is not None:
            try:
                conn.close_sync(None)
            except Exception:
                pass

    def poll(self) -> bool:
        running = self.is_running()
        if running and self.conn is None:
            self.start_item()
        elif not running and self.conn is not None:
            self.stop_item()
        return True


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in APPS:
        print("usage: od-tray-indicator.py opencode|opendesign", file=sys.stderr)
        return 2
    indicator = Indicator(sys.argv[1])
    loop = GLib.MainLoop()

    def quit_handler(*_args):
        indicator.stop_item()
        loop.quit()
        return True

    signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, quit_handler)
    signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, quit_handler)

    indicator.poll()
    GLib.timeout_add_seconds(2, indicator.poll)
    loop.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
