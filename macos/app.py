#!/usr/bin/env python3
"""App macOS : icône dans la barre des menus + fenêtre de configuration native."""
import objc
from AppKit import (NSApplication, NSApp, NSStatusBar, NSVariableStatusItemLength, NSMenu, NSMenuItem,
                    NSWindow, NSBackingStoreBuffered, NSMakeRect, NSImage, NSAlert, NSOpenPanel, NSTextField,
                    NSWindowStyleMaskTitled, NSWindowStyleMaskClosable, NSWindowStyleMaskResizable,
                    NSWindowStyleMaskMiniaturizable, NSApplicationActivationPolicyAccessory,
                    NSApplicationActivationPolicyRegular, NSAlertFirstButtonReturn)
from Foundation import NSObject, NSURL, NSURLRequest, NSTimer, NSRunLoop, NSRunLoopCommonModes
from AppKit import NSWorkspace, NSControlStateValueOn, NSControlStateValueOff
import threading
from WebKit import WKWebView, WKWebViewConfiguration

import json, os, sys
# En développement, le code commun est dans ../common (dans l'app compilée, il est déjà inclus).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import streamdock
import autostart
from AppKit import NSPasteboardURLReadingFileURLsOnlyKey

# La fenêtre s'ouvre au lancement : le serveur local est démarré à ce moment-là.
URL = streamdock.start(serve=False)
IDLE_CHOICES = [0, 1, 2, 5, 10, 15, 30, 60]


class DropWebView(WKWebView):
    """WebView qui accepte les apps / fichiers glissés depuis le Finder ou le Dock."""

    def performDragOperation_(self, sender):
        urls = sender.draggingPasteboard().readObjectsForClasses_options_(
            [NSURL], {NSPasteboardURLReadingFileURLsOnlyKey: True})
        if urls and len(urls):
            p = self.convertPoint_fromView_(sender.draggingLocation(), None)
            y = p.y if self.isFlipped() else self.bounds().size.height - p.y
            paths = [str(u.path()) for u in urls]
            self.evaluateJavaScript_completionHandler_(
                f"window.dropFiles({p.x}, {y}, {json.dumps(paths)})", None)
            return True
        return objc.super(DropWebView, self).performDragOperation_(sender)


class Delegate(NSObject):
    window = None
    web = None

    def applicationDidFinishLaunching_(self, _):
        bar = NSStatusBar.systemStatusBar()
        self.item = bar.statusItemWithLength_(NSVariableStatusItemLength)
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_("square.grid.3x3.fill", "Stream Dock")
        if img:
            img.setTemplate_(True); self.item.button().setImage_(img)
        else:
            self.item.button().setTitle_("SD")
        menu = NSMenu.alloc().init()
        # En premier : éteindre / rallumer l'écran (ex. pendant un film)
        self.dark = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Éteindre l'écran du Stream Dock", "toggleDark:", "")
        menu.addItem_(self.dark)
        menu.addItem_(NSMenuItem.separatorItem())
        self.status = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("…", None, "")
        self.status.setEnabled_(False)
        menu.addItem_(self.status)
        self.axwarn = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "⚠︎ Autoriser Stream Dock dans Accessibilité…", "openAccessibility:", "")
        self.axwarn.setToolTip_("Nécessaire pour les raccourcis clavier, la saisie de texte "
                                "et les touches multimédia hors Spotify / Musique")
        menu.addItem_(self.axwarn)
        menu.addItem_(NSMenuItem.separatorItem())
        self.webstatus = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("…", None, "")
        self.webstatus.setEnabled_(False)
        menu.addItem_(self.webstatus)
        menu.addItem_(NSMenuItem.separatorItem())
        idle = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Mise en veille si inactif", None, "")
        sub = NSMenu.alloc().init(); sub.setAutoenablesItems_(False)
        self.idle_items = []
        for m in IDLE_CHOICES:
            it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                "Jamais" if m == 0 else f"Après {m} min", "setIdle:", "")
            it.setTag_(m); sub.addItem_(it); self.idle_items.append(it)
        idle.setSubmenu_(sub); menu.addItem_(idle)
        menu.addItem_(NSMenuItem.separatorItem())
        menu.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Configurer…", "openWindow:", ","))
        self.webtoggle = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Accès depuis le navigateur", "toggleWeb:", "")
        menu.addItem_(self.webtoggle)
        self.webopen = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Ouvrir dans le navigateur", "openBrowser:", "")
        menu.addItem_(self.webopen)
        self.portitem = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Port…", "changePort:", "")
        menu.addItem_(self.portitem)
        menu.addItem_(NSMenuItem.separatorItem())
        self.lantoggle = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Accès depuis le réseau local", "toggleLan:", "")
        menu.addItem_(self.lantoggle)
        self.lanaddr = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("…", "copyLanUrl:", "")
        menu.addItem_(self.lanaddr)
        self.lancode = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("…", "copyLanCode:", "")
        menu.addItem_(self.lancode)
        self.lannew = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Nouveau code d'accès", "newLanCode:", "")
        menu.addItem_(self.lannew)
        menu.setAutoenablesItems_(False)
        menu.addItem_(NSMenuItem.separatorItem())
        self.autoitem = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Lancer au démarrage", "toggleAutostart:", "")
        self.autoitem.setEnabled_(autostart.available())
        menu.addItem_(self.autoitem)
        menu.addItem_(NSMenuItem.separatorItem())
        menu.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Quitter Stream Dock", "terminate:", "q"))
        self.item.setMenu_(menu)
        t = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(1.0, self, "tick:", None, True)
        NSRunLoop.currentRunLoop().addTimer_forMode_(t, NSRunLoopCommonModes)  # aussi menu ouvert
        autostart.refresh()
        # Mac qui s'éteint / redémarre / se met en veille : écran du Stream Dock noir (sinon il reste allumé la nuit)
        nc = NSWorkspace.sharedWorkspace().notificationCenter()
        for name, sel in (("NSWorkspaceWillPowerOffNotification", "systemWillSleep:"),
                          ("NSWorkspaceWillSleepNotification", "systemWillSleep:"),
                          ("NSWorkspaceDidWakeNotification", "systemDidWake:")):
            nc.addObserver_selector_name_object_(self, sel, name, None)
        if "--background" not in sys.argv: self.openWindow_(None)   # lancé à l'ouverture de session : pas de fenêtre

    def tick_(self, _):
        ok = streamdock.dock.connected
        self.status.setTitle_("● Appareil USB branché" if ok else "○ Appareil USB non détecté")
        self.axwarn.setHidden_(streamdock.accessibility_ok())
        d = streamdock.dock
        self.dark.setTitle_("Rallumer l'écran du Stream Dock" if d.dark else "Éteindre l'écran du Stream Dock")
        sym = "sun.max.fill" if d.dark else "moon.fill"
        if getattr(self, "_dark_sym", None) != sym:
            self._dark_sym = sym
            self.dark.setImage_(NSImage.imageWithSystemSymbolName_accessibilityDescription_(sym, None))
            # Icône de la barre des menus : une lune quand l'écran du Stream Dock est éteint
            bar = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
                "moon.fill" if d.dark else "square.grid.3x3.fill", "Stream Dock")
            if bar: bar.setTemplate_(True); self.item.button().setImage_(bar)
        cur = streamdock.cfg.get("idle_minutes", 5)
        for it in self.idle_items:
            it.setState_(NSControlStateValueOn if it.tag() == cur else NSControlStateValueOff)
        on = streamdock.web_enabled()
        self.webtoggle.setState_(NSControlStateValueOn if on else NSControlStateValueOff)
        self.webopen.setEnabled_(on)
        self.portitem.setTitle_(f"Changer le port ({streamdock.PORT})…")
        self.autoitem.setState_(NSControlStateValueOn if autostart.enabled() else NSControlStateValueOff)
        lan = streamdock.lan_enabled()
        self.lantoggle.setState_(NSControlStateValueOn if lan else NSControlStateValueOff)
        for it in (self.lanaddr, self.lancode, self.lannew): it.setHidden_(not lan)
        if lan:
            u = streamdock.lan_url()
            self.lanaddr.setTitle_(f"Copier l'adresse : {u}" if u else "Adresse réseau introuvable (Wi-Fi / câble ?)")
            self.lanaddr.setEnabled_(bool(u))
            self.lancode.setTitle_(f"Copier le code d'accès : {streamdock.lan_code()}")
        if not streamdock.server_running():
            self.webstatus.setTitle_("Interface web coupée (port fermé)")
        elif streamdock.lan_enabled():
            self.webstatus.setTitle_(f"Interface web : ce Mac et le réseau local (port {streamdock.PORT})")
        elif on:
            self.webstatus.setTitle_(f"Interface web : 127.0.0.1:{streamdock.PORT}")
        else:
            self.webstatus.setTitle_("Interface web : fenêtre de l'app uniquement")

    def openAccessibility_(self, _):
        # Ajoute l'app à la liste (demande système) puis ouvre le bon panneau des Réglages.
        try:
            import ctypes
            from Foundation import NSDictionary
            ax = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
            ax.AXIsProcessTrustedWithOptions.argtypes = [ctypes.c_void_p]
            opts = NSDictionary.dictionaryWithObject_forKey_(True, "AXTrustedCheckOptionPrompt")
            ax.AXIsProcessTrustedWithOptions(objc.pyobjc_id(opts))
        except Exception as e:
            print("accessibilité :", e, flush=True)
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"))

    def toggleDark_(self, _):
        d = streamdock.dock
        d.set_dark(not d.dark)   # éteint, ou rallume (même après une mise en veille auto)
        self.tick_(None)

    def setIdle_(self, item):
        with streamdock.lock:
            streamdock.cfg["idle_minutes"] = int(item.tag()); streamdock.save_config()
        self.tick_(None)

    def toggleWeb_(self, _):
        on = not streamdock.web_enabled()
        streamdock.set_web_enabled(on)
        if on: streamdock.start_server()
        elif not (self.window and self.window.isVisible()) and not streamdock.lan_enabled():
            threading.Thread(target=streamdock.stop_server, daemon=True).start()
        self.tick_(None)

    def systemWillSleep_(self, _): streamdock.dock.power_off()
    def systemDidWake_(self, _): streamdock.dock.power_on()
    def applicationWillTerminate_(self, _): streamdock.dock.power_off()

    def toggleAutostart_(self, _):
        err = autostart.set_enabled(not autostart.enabled())
        if err:
            a = NSAlert.alloc().init(); a.setMessageText_(err); a.runModal()
        self.tick_(None)

    def toggleLan_(self, _):
        on = not streamdock.lan_enabled()
        if on:
            NSApp.activateIgnoringOtherApps_(True)
            a = NSAlert.alloc().init()
            a.setMessageText_("Autoriser l'accès depuis le réseau local ?")
            a.setInformativeText_("Les appareils de ton réseau pourront ouvrir la configuration du Stream Dock "
                                  "après avoir saisi le code d'accès affiché dans ce menu. Une touche pouvant lancer "
                                  "une commande sur ce Mac, ne donne ce code qu'à des personnes de confiance.\n\n"
                                  "macOS peut demander d'autoriser les connexions entrantes : accepte.")
            a.addButtonWithTitle_("Autoriser"); a.addButtonWithTitle_("Annuler")
            if a.runModal() != NSAlertFirstButtonReturn: return
        err = streamdock.set_lan_enabled(on)
        if err: self._alert(err)
        if not on and not streamdock.web_enabled() and not (self.window and self.window.isVisible()):
            threading.Thread(target=streamdock.stop_server, daemon=True).start()
        self.tick_(None)

    @objc.python_method
    def _copy(self, text):
        from AppKit import NSPasteboard, NSPasteboardTypeString
        pb = NSPasteboard.generalPasteboard(); pb.clearContents(); pb.setString_forType_(text, NSPasteboardTypeString)

    def copyLanUrl_(self, _):
        u = streamdock.lan_url()
        if u: self._copy(u)

    def copyLanCode_(self, _): self._copy(streamdock.lan_code())

    def newLanCode_(self, _):
        NSApp.activateIgnoringOtherApps_(True)
        a = NSAlert.alloc().init()
        a.setMessageText_("Créer un nouveau code d'accès ?")
        a.setInformativeText_("Les appareils déjà connectés depuis le réseau devront saisir le nouveau code.")
        a.addButtonWithTitle_("Nouveau code"); a.addButtonWithTitle_("Annuler")
        if a.runModal() == NSAlertFirstButtonReturn:
            streamdock.new_lan_code(); self.tick_(None)

    def changePort_(self, _):
        NSApp.activateIgnoringOtherApps_(True)
        while True:
            a = NSAlert.alloc().init()
            a.setMessageText_("Port de l'interface web")
            a.setInformativeText_(f"Adresse : http://127.0.0.1:<port>/ — entre 1024 et 65535 "
                                  f"(par défaut {streamdock.DEFAULT_PORT}).")
            a.addButtonWithTitle_("Changer"); a.addButtonWithTitle_("Annuler")
            f = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 120, 24)); f.setStringValue_(str(streamdock.PORT))
            a.setAccessoryView_(f); a.window().setInitialFirstResponder_(f)
            if a.runModal() != NSAlertFirstButtonReturn: return
            err = streamdock.set_port(f.stringValue().strip())
            if not err: break
            self._alert(err)
        if self.web is not None:   # la fenêtre de l'app suit le nouveau port
            self.web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(streamdock.APP_URL)))
        self.tick_(None)

    def openBrowser_(self, _):
        if streamdock.start_server():
            NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(streamdock.BASE_URL))

    @objc.python_method
    def _alert(self, text):
        a = NSAlert.alloc().init(); a.setMessageText_(text); a.runModal()

    def openWindow_(self, _):
        if not streamdock.start_server():
            self._alert(f"Le port {streamdock.PORT} est déjà utilisé par un autre programme.")
        if self.window is None:
            style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable |
                     NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable)
            w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(0, 0, 1000, 560), style, NSBackingStoreBuffered, False)
            w.setTitle_("Stream Dock"); w.setReleasedWhenClosed_(False); w.center()
            w.setFrameAutosaveName_("StreamDockMain"); w.setDelegate_(self)
            web = DropWebView.alloc().initWithFrame_configuration_(w.contentView().bounds(),
                                                                 WKWebViewConfiguration.alloc().init())
            web.setAutoresizingMask_(18)  # largeur + hauteur
            web.setUIDelegate_(self)
            web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(streamdock.APP_URL)))
            w.contentView().addSubview_(web)
            self.window, self.web = w, web
        # Icône dans le Dock tant que la fenêtre est ouverte
        NSApp.setActivationPolicy_(NSApplicationActivationPolicyRegular)
        self.window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)

    def windowWillClose_(self, _):
        # On reste actif en arrière-plan (barre des menus) pour que les touches marchent.
        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
        if not streamdock.web_enabled() and not streamdock.lan_enabled():  # accès navigateur coupé : on ferme le port
            threading.Thread(target=streamdock.stop_server, daemon=True).start()

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _, visible):
        self.openWindow_(None); return True

    # --- dialogues JavaScript (confirm / prompt / alert) et choix de fichier dans la WebView
    def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(self, wv, msg, frame, done):
        a = NSAlert.alloc().init(); a.setMessageText_(msg); a.runModal(); done()

    def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(self, wv, msg, frame, done):
        a = NSAlert.alloc().init(); a.setMessageText_(msg)
        a.addButtonWithTitle_("OK"); a.addButtonWithTitle_("Annuler")
        done(a.runModal() == NSAlertFirstButtonReturn)

    def webView_runJavaScriptTextInputPanelWithPrompt_defaultText_initiatedByFrame_completionHandler_(
            self, wv, msg, default, frame, done):
        a = NSAlert.alloc().init(); a.setMessageText_(msg)
        a.addButtonWithTitle_("OK"); a.addButtonWithTitle_("Annuler")
        f = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 240, 24)); f.setStringValue_(default or "")
        a.setAccessoryView_(f); a.window().setInitialFirstResponder_(f)
        done(f.stringValue() if a.runModal() == NSAlertFirstButtonReturn else None)

    def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self, wv, params, frame, done):
        p = NSOpenPanel.openPanel()
        p.setCanChooseFiles_(True); p.setCanChooseDirectories_(False)
        p.setAllowsMultipleSelection_(False)
        done(p.URLs() if p.runModal() == 1 else None)


def main():
    app = NSApplication.sharedApplication()
    d = Delegate.alloc().init()
    app.setDelegate_(d)
    # Menu d'application minimal (Cmd+Q, Cmd+W, copier/coller dans les champs)
    main_menu = NSMenu.alloc().init()
    for title, items in [("Stream Dock", [("Quitter Stream Dock", "terminate:", "q")]),
                         ("Édition", [("Annuler", "undo:", "z"), ("Couper", "cut:", "x"), ("Copier", "copy:", "c"),
                                      ("Coller", "paste:", "v"), ("Tout sélectionner", "selectAll:", "a")]),
                         ("Fenêtre", [("Fermer", "performClose:", "w"), ("Réduire", "performMiniaturize:", "m")])]:
        top = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
        sub = NSMenu.alloc().initWithTitle_(title)
        for t, a, k in items:
            sub.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(t, a, k))
        top.setSubmenu_(sub); main_menu.addItem_(top)
    app.setMainMenu_(main_menu)
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    app.run()


if __name__ == "__main__":
    main()
