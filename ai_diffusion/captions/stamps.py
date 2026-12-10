"""Caption Studio's stamps: png/webp images and .kra assets from DATA_DIR/assets, inserted
as layers in the CAPTIONS group. thoughts.kra (the thought bubbles) has its own button. A .kra
that is a tool (a layer + a filter mask) is rebuilt as that structure, under the CAPTIONS group
with the foreground set to black; any other .kra is inserted from its merged image, the copy
that carries the real transparency.
"""

import os
import re
import zipfile

from krita import Krita
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QMessageBox

from ..util import client_logger as log
from . import DATA_DIR
from . import text
from .text import activate_later, caption_group

ASSETS_DIR = os.path.join(DATA_DIR, "assets")

IMG_EXTS = (".png", ".webp")
# the thought-bubble overlay; shadow.kra is the old name for the same asset
THOUGHTS_NAMES = ("thoughts.kra", "shadow.kra")
# the iPhone camera frame (made by iphone_camera.py); its grid layer's bounds are the viewfinder
IPHONE_ASSET = os.path.join(ASSETS_DIR, "iPhone Camera.kra")
IPHONE_UI, IPHONE_GRID = "iPhone UI", "iPhone grid"
SNAPCHAT_ASSET = os.path.join(ASSETS_DIR, "Snapchat UI.kra")
# the clock, in iphone_camera.py's 768-wide base units: center x, baseline, size
IPHONE_TIME = dict(x=70, y=45, size=26, base_width=768)


def _insert_qimage(doc, img, name):
    """Insert a QImage as a centered paint layer inside the CAPTIONS group."""
    img = img.convertToFormat(QImage.Format_ARGB32)
    w, h = img.width(), img.height()
    layer = doc.createNode(name, "paintlayer")
    ptr = img.constBits()
    ptr.setsize(img.byteCount())
    x = (doc.width() - w) // 2
    y = (doc.height() - h) // 2
    layer.setPixelData(bytes(ptr), x, y, w, h)
    caption_group(doc).addChildNode(layer, None)
    activate_later(doc, layer)  # immediate setActiveNode races the canvas - see caption_studio
    doc.refreshProjection()
    return layer


def _kra_merged(path, quiet=False):
    """The flattened image inside a .kra - it keeps the alpha, unlike the layers."""
    try:
        with zipfile.ZipFile(path) as z:
            data = z.read("mergedimage.png")
    except Exception as e:
        if not quiet:
            QMessageBox.warning(None, "Stamps", f"Could not read {os.path.basename(path)}:\n{e}")
        return None
    img = QImage.fromData(data)
    if img.isNull():
        if not quiet:
            QMessageBox.warning(
                None, "Stamps", f"{os.path.basename(path)} has no usable merged image."
            )
        return None
    return img


def _kra_filter_template(path):
    """A .kra that is a *tool*, not a picture: an (often empty) paint layer whose
    real content is a filter mask.

    thoughts.kra is exactly this - a layer literally named "add black for shadow"
    carrying a Gradient Map mask, so you paint black and the mask turns it into a
    dithered shadow. Its mergedimage.png is 100% transparent, so inserting the
    merged image inserts *nothing*. The structure IS the asset.

    Returns (layer_name, filter_name, mask_name, {param: value}) or None.
    """
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            xml = z.read("maindoc.xml").decode("utf-8", "replace")
    except Exception:
        return None

    mask_tag = re.search(r'<mask\b[^>]*nodetype="filtermask"[^>]*/?>', xml)
    if not mask_tag:
        return None

    def attr(tag, name):
        m = re.search(rf'\b{name}="([^"]*)"', tag)
        return m.group(1) if m else None

    tag = mask_tag.group(0)
    filter_name = attr(tag, "filtername")
    if not filter_name:
        return None
    mask_name = attr(tag, "name") or "Filter Mask"
    cfg_file = attr(tag, "filename")

    layer_tag = re.search(r"<layer\b[^>]*>", xml)
    layer_name = attr(layer_tag.group(0), "name") if layer_tag else "layer"

    params = {}
    cfg_path = next(
        (n for n in names if cfg_file and n.endswith("/" + cfg_file + ".filterconfig")), None
    )
    if cfg_path:
        with zipfile.ZipFile(path) as z:
            cfg_xml = z.read(cfg_path).decode("utf-8", "replace")
        for m in re.finditer(
            r'<param\b[^>]*\bname="([^"]+)"[^>]*>\s*<!\[CDATA\[(.*?)\]\]>\s*</param>',
            cfg_xml,
            re.DOTALL,
        ):
            params[m.group(1)] = m.group(2)
    return layer_name, filter_name, mask_name, params


def _kra_single_layer_blend(path):
    """The blending mode of a one-layer .kra, so a stamp like flash.kra (soft light) keeps it.
    Only for one layer: a stack's merged image is already composited."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("maindoc.xml").decode("utf-8", "replace")
    except Exception:
        return None
    ops = re.findall(r'<layer\b[^>]*\bcompositeop="([^"]*)"', xml)
    return ops[0] if len(ops) == 1 and ops[0] != "normal" else None


def _thoughts_asset():
    for n in THOUGHTS_NAMES:
        p = os.path.join(ASSETS_DIR, n)
        if os.path.exists(p):
            return p
    return None


def insert_kra(doc, path):
    """Rebuild a .kra asset in the document.

    If it's a tool (a layer + a filter mask, like the shadow/gradient-map
    template) rebuild that structure so it arrives ready to paint into.
    Otherwise it's a picture, so insert its flattened image.
    """
    tpl = _kra_filter_template(path)
    if tpl is None:
        img = _kra_merged(path)
        if img is not None:
            layer = _insert_qimage(doc, img, "[cap] " + os.path.splitext(os.path.basename(path))[0])
            if op := _kra_single_layer_blend(path):  # e.g. flash.kra: a soft light layer
                layer.setBlendingMode(op)
        return

    layer_name, filter_name, mask_name, params = tpl
    flt = Krita.instance().filter(filter_name)
    if flt is None:
        QMessageBox.warning(
            None,
            "Stamps",
            f"Krita has no '{filter_name}' filter — cannot rebuild {os.path.basename(path)}.",
        )
        return
    cfg = flt.configuration()
    for k, v in params.items():
        try:
            cfg.setProperty(k, v)
        except Exception as e:  # a param this Krita build doesn't know: keep its default
            log.debug(f"Stamps: {filter_name} has no '{k}' ({e})")
    flt.setConfiguration(cfg)

    layer = doc.createNode(layer_name, "paintlayer")
    under_captions(doc, layer)

    # Fill the layer white FIRST. A gradient-map template maps luminance to
    # the gradient, and this one is "Foreground to Transparent": white -> fully
    # transparent, black -> shadow. So a white base is invisible until you
    # paint black on it - that's the whole tool. An empty (transparent) layer
    # gives the map nothing to act on, which is why this had to be filled by
    # hand. The source .kra stores that white as painted pixels, not as its
    # default pixel, so it can't just be copied off the layer header.
    w, h = doc.width(), doc.height()
    try:
        layer.setPixelData(b"\xff\xff\xff\xff" * (w * h), 0, 0, w, h)
    except Exception as e:
        QMessageBox.warning(
            None,
            "Stamps",
            f"Could not fill the white base:\n{e}\n\nFill the layer white by hand before painting.",
        )

    try:
        mask = doc.createFilterMask(mask_name, flt, layer)
        layer.addChildNode(mask, None)
    except Exception as e:
        QMessageBox.warning(None, "Stamps", f"Layer added, but the {filter_name} mask failed:\n{e}")
    activate_later(doc, layer)  # immediate setActiveNode races the canvas - see caption_studio
    foreground_black()  # the tool is "paint black": ready to paint straight away
    doc.refreshProjection()


def under_captions(doc, layer):
    """Add `layer` right under the CAPTIONS group: over the artwork, beneath every caption -
    a shadow painted on it never covers the text. addChildNode only places a layer above
    another, so it goes above whatever sits directly under the group."""
    group = caption_group(doc)
    root = doc.rootNode()
    nodes = root.childNodes()  # bottom first
    i = next(i for i, n in enumerate(nodes) if n.uniqueId() == group.uniqueId())
    if i > 0:
        root.addChildNode(layer, nodes[i - 1])
    else:  # nothing under the group to go between: the group's own bottom is the top here
        group.addChildNode(layer, None)


def foreground_black():
    """Set the color wheel's (foreground) color to black."""
    try:
        from krita import ManagedColor
        from PyQt5.QtGui import QColor

        view = Krita.instance().activeWindow().activeView()
        view.setForeGroundColor(ManagedColor.fromQColor(QColor(0, 0, 0), view.canvas()))
    except Exception as e:  # no window/view: nothing to set
        log.debug(f"Stamps: couldn't set the foreground to black ({e})")


def insert_stamp(doc, path):
    """Insert an asset: a .kra rebuilt (insert_kra), a png/webp as a centered layer."""
    if path.lower().endswith(".kra"):
        insert_kra(doc, path)
        return
    img = QImage(path)
    if img.isNull():
        QMessageBox.warning(None, "Stamps", f"Could not read {os.path.basename(path)}")
        return
    _insert_qimage(doc, img, "[cap] " + os.path.splitext(os.path.basename(path))[0])


def _layer_qimage(node, w, h):
    return QImage(bytes(node.pixelData(0, 0, w, h)), w, h, QImage.Format_ARGB32).copy()


def insert_iphone(doc, grid_visible):
    """Frame the document in the iPhone camera screen: grow the canvas to the frame, the
    image centered in the viewfinder, the UI and grid scaled to the image's width on top."""
    asset = Krita.instance().openDocument(IPHONE_ASSET)
    if asset is None:
        QMessageBox.warning(None, "iPhone", f"Could not open {IPHONE_ASSET}")
        return
    try:
        ui, grid = asset.nodeByName(IPHONE_UI), asset.nodeByName(IPHONE_GRID)
        if not (ui and grid):
            QMessageBox.warning(
                None, "iPhone", f"{IPHONE_ASSET} needs layers '{IPHONE_UI}' and '{IPHONE_GRID}'."
            )
            return
        aw, ah, vf = asset.width(), asset.height(), grid.bounds()
        ui_img, grid_img = _layer_qimage(ui, aw, ah), _layer_qimage(grid, aw, ah)
    finally:
        asset.close()

    k = doc.width() / vf.width()
    w, h = doc.width(), round(ah * k)
    # a non-3:4 image is centered vertically in the viewfinder
    offset = round(vf.y() * k) + (round(vf.height() * k) - doc.height()) // 2
    doc.resizeImage(0, -offset, w, h)
    doc.waitForDone()
    for img, name, visible in ((grid_img, IPHONE_GRID, grid_visible), (ui_img, IPHONE_UI, True)):
        img = img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        layer = _insert_qimage(doc, img, "[cap] " + name)
        layer.setVisible(visible)
    # the clock is a text layer: double-click it with the text tool to change the time
    t = IPHONE_TIME
    pt = w / t["base_width"] * 72 / doc.xRes()  # text shapes are in points, not pixels
    preset = {"font": "Segoe UI", "size": round(t["size"] * pt, 1), "bold": True, "weight": 600}
    xy = (round(t["x"] * pt, 1), round(t["y"] * pt, 1))
    text.add_text(doc, "9:41", preset, "#ffffff", xy=xy, name="[cap] iPhone time", style=False)
    doc.refreshProjection()


def set_iphone_grid(doc, visible):
    """Show / hide the iPhone grid layer the iPhone button added, if the document has one."""
    for node in caption_group(doc).childNodes():
        if node.name() == "[cap] " + IPHONE_GRID:
            node.setVisible(visible)
    doc.refreshProjection()


def insert_kra_layers(doc, path):
    """Copy a .kra's layers into the CAPTIONS group as real layers (text stays editable,
    layer styles kept), scaled to the document's width. Each layer keeps its place relative
    to the canvas (its center maps proportionally), so a top bar stays at the top."""
    asset = Krita.instance().openDocument(path)
    if asset is None:
        QMessageBox.warning(None, "Stamps", f"Could not open {path}")
        return
    added = []
    try:
        kx, ky = doc.width() / asset.width(), doc.height() / asset.height()
        k, pt = kx, 72 / doc.xRes()  # text shapes are in points

        def place(b):  # new top-left of a box scaled by k, its center mapped by kx, ky
            cx, cy = b.x() + b.width() / 2, b.y() + b.height() / 2
            return cx * kx - b.width() * k / 2, cy * ky - b.height() * k / 2, cx, cy

        for node in asset.rootNode().childNodes():  # bottom first, addChildNode stacks on top
            b = node.bounds()
            if b.isEmpty():
                continue
            if node.type() == "vectorlayer":
                x, y, cx, cy = place(b)
                layer = doc.createVectorLayer(node.name())
                layer.addShapesFromSvg(_scaled_svg(node.toSvg(), k, cx, cy, x + b.width() * k / 2,
                                                   y + b.height() * k / 2, pt))
            elif node.type() == "paintlayer":
                img = QImage(bytes(node.pixelData(b.x(), b.y(), b.width(), b.height())),
                             b.width(), b.height(), QImage.Format_ARGB32).copy()
                w, h = max(1, round(b.width() * k)), max(1, round(b.height() * k))
                img = img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
                img = img.convertToFormat(QImage.Format_ARGB32)
                ptr = img.constBits()
                ptr.setsize(img.byteCount())
                x, y, _cx, _cy = place(b)
                layer = doc.createNode(node.name(), "paintlayer")
                layer.setPixelData(bytes(ptr), round(x), round(y), w, h)
            else:
                continue
            caption_group(doc).addChildNode(layer, None)
            layer.setOpacity(node.opacity())
            layer.setBlendingMode(node.blendingMode())
            if asl := node.layerStyleToAsl():
                layer.setLayerStyleFromAsl(asl)
            added.append(layer)
    finally:
        asset.close()
    if added:
        activate_later(doc, added[-1])
    doc.refreshProjection()


def _scaled_svg(svg, k, cx, cy, ncx, ncy, pt):
    """toSvg()'s shapes with each transform remapped: scaled by k about (cx, cy), which moves
    to (ncx, ncy); pixels in, points (pt per px) out. The asset is 72 dpi: its points are px."""
    def remap(m):
        a, b, c, d, e, f = (float(v) for v in re.split(r"[ ,]+", m.group(1).strip()))
        e, f = (ncx + k * (e - cx)) * pt, (ncy + k * (f - cy)) * pt
        nums = [v * k * pt for v in (a, b, c, d)] + [e, f]
        return 'transform="matrix(' + " ".join(f"{v:g}" for v in nums) + ')"'
    body = re.search(r"<svg\b[^>]*>(.*)</svg>", svg, re.DOTALL).group(1)
    body = re.sub(r'transform="matrix\(([^)]*)\)"', remap, body)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:krita="http://krita.org/namespaces/svg/krita">'
            f"{body}</svg>")
