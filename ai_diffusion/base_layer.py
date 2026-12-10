"""Base layer: the unedited NrM image, Lanczos-upscaled to the document's size, added under an
edit doc's Hires and ADetailer layers (batch-processing-neo's 1r3 -> 1r3-hires ->
1r3-hires-adetailer chain) - for the spots where the hires pass itself went wrong.

A button in Krita's own Layers docker, shown while the active document is named NrM...
(1r3.png itself, the Content Manager's 1r3.ora, or 1r3-hires-adetailer.png) and its plain
1r3.png sits next to it. The docker isn't this plugin's: the button is placed by Krita's
internal widget names (KisLayerBox, bnDelete; Krita 5.2). If an update renames them the
button just doesn't appear, and the log says so.
"""

from __future__ import annotations

import os
import re

from krita import Krita, Window  # type: ignore
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QAbstractButton, QDockWidget, QLayout, QToolButton

from .util import client_logger as log

LAYER_NAME = "Base (Lanczos upscale)"
# `<image>r<revision>` with any pipeline suffix: 1r3, 10r13, 1r3-hires-adetailer; comic panels
# 15.1r3; test prefixes nsfw1r1; and a stray tail after the revision (11r3png-hires -> 11r3)
_REVISION_RE = re.compile(r"^([a-z]*\d+(?:\.\d+)?r\d+)(?:\D.*)?$", re.IGNORECASE)
_EXTS = (".png", ".jpg", ".jpeg", ".webp")
# Each window's Window wrapper and button callbacks. Held here because nothing else on the
# Python side does: the garbage collector freed them while Krita still called them (crash
# in KisMainWindow::setActiveView on the first document opened).
_installed: list = []


def base_image(doc_path: str) -> str | None:
    """The plain NrM image next to `doc_path` (the document itself when it is that image, so
    its saved pixels can be put back under edits), or None: not NrM-named or no such file."""
    folder, name = os.path.split(doc_path or "")
    m = _REVISION_RE.match(os.path.splitext(name)[0])
    if not m:
        return None
    for ext in _EXTS:
        path = os.path.join(folder, m.group(1) + ext)
        if os.path.isfile(path):
            return path
    return None


def put_at_bottom(root, layer, nodes, active):
    """Add `layer` under every node in `nodes` (root's children, bottom first). Returns the
    layer to keep active: `active`, or the copy that replaced it.

    addChildNode only places a layer ABOVE another (None = the very top). Taking the bottom
    layer out and adding that same node back over the new one made Krita re-parent a layer it
    still thought had a parent (SAFE ASSERTs "!m_d->parent || !parent" and "aboveThis", 8 times
    2026-10-30..11-01). So nothing is ever re-added: the layer goes in above the bottom one, a
    fresh copy of the bottom one above that, and the original is removed."""
    if not nodes:
        root.addChildNode(layer, None)
        return active
    bottom = nodes[0]
    root.addChildNode(layer, bottom)
    copy = bottom.duplicate()
    copy.setName(bottom.name())
    root.addChildNode(copy, layer)
    bottom.remove()
    if active is not None and active.uniqueId() == bottom.uniqueId():
        return copy
    return active


def add_base_layer(doc) -> str:
    """Put the doc's base image, Lanczos-upscaled to its size, at the bottom of the stack, or
    into the one added before. The active layer stays active. Returns what to tell the user."""
    path = base_image(doc.fileName())
    if not path:
        return "No base image next to this document"
    w, h = doc.width(), doc.height()
    app = Krita.instance()
    # A scratch document, scaled as a whole canvas: a layer's scaleNode would go by its
    # content's bounds, which a cut-out with transparent edges would skew.
    batch = app.batchmode()
    app.setBatchmode(True)
    try:
        src = app.openDocument(path)
    finally:
        app.setBatchmode(batch)
    if src is None:
        return f"Could not open {os.path.basename(path)}"
    try:
        src.setBatchmode(True)
        src.setColorSpace(doc.colorModel(), doc.colorDepth(), doc.colorProfile())
        src.scaleImage(w, h, int(doc.xRes()), int(doc.yRes()), "Lanczos3")
        src.refreshProjection()
        src.waitForDone()
        pixels = src.pixelData(0, 0, w, h)
    finally:
        src.close()

    name = os.path.basename(path)
    if old := next((n for n in doc.topLevelNodes() if n.name() == LAYER_NAME), None):
        # Fresh pixels into the layer added before, where it is: deleting it and adding a new
        # one made Krita re-select a layer after the active one was put back
        old.setPixelData(pixels, 0, 0, w, h)
        doc.refreshProjection()
        return f"Replaced the base layer from {name}"

    layer = doc.createNode(LAYER_NAME, "paintlayer")
    layer.setPixelData(pixels, 0, 0, w, h)
    active = put_at_bottom(doc.rootNode(), layer, doc.topLevelNodes(), doc.activeNode())
    doc.waitForDone()
    doc.refreshProjection()
    if active is not None:
        # Krita activates the layers it just added on its own (queued, after this returns):
        # put the user's layer back once it's safe - same wait as a new caption layer
        from .captions.text import activate_later

        activate_later(doc, active)
    return f"Added the base layer from {name}"


def install(window: Window):
    """Add the button to `window`'s Layers docker, right after its delete button. Called from
    createActions, so the work waits a tick for the window to finish building - and Krita
    deletes this Window wrapper once createActions returns: only its main window lasts."""
    qwindow = window.qwindow()
    QTimer.singleShot(0, lambda: _install(qwindow))


def _install(qwindow):
    window = next((w for w in Krita.instance().windows() if w.qwindow() == qwindow), None)
    dock = qwindow.findChild(QDockWidget, "KisLayerBox") if window else None
    anchor = dock.findChild(QAbstractButton, "bnDelete") if dock else None
    row = None
    if anchor:
        row = next((lay for lay in dock.findChildren(QLayout) if lay.indexOf(anchor) >= 0), None)
    if row is None:
        log.warning(
            "Base layer: Krita's Layers docker (KisLayerBox / bnDelete) not found, so no button"
        )
        return

    icon = Krita.instance().icon("fileLayer")
    button = QToolButton(anchor.parentWidget())
    button.setObjectName("ai_diffusion_base_layer")
    button.setIcon(icon)
    button.setIconSize(anchor.iconSize())
    button.setAutoRaise(getattr(anchor, "autoRaise", lambda: True)())
    button.setVisible(False)
    row.insertWidget(row.indexOf(anchor) + 1, button)

    def document():
        view = window.activeView()
        return view.document() if view else None

    def refresh():
        doc = document()
        path = base_image(doc.fileName()) if doc else None
        button.setVisible(path is not None)
        if path:
            button.setToolTip(
                f"Add {os.path.basename(path)}, Lanczos-upscaled to this size, "
                "as the bottom layer (replaces one added before)"
            )

    def press():
        doc = document()
        if doc is None:
            return
        try:
            message = add_base_layer(doc)
        except Exception as e:
            log.exception("Base layer: adding it failed")
            message = f"Adding the base layer failed: {e}"
        if view := window.activeView():
            view.showFloatingMessage(message, icon, 4000, 1)

    button.clicked.connect(press)
    window.activeViewChanged.connect(refresh)
    _installed.append((window, refresh, press))
    refresh()
