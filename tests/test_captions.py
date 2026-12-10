import time
from types import SimpleNamespace

from PyQt5.QtCore import QCoreApplication

from ai_diffusion.captions import text


def _spin(ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.005)


class _Doc:
    def __init__(self, node, busy=0):
        self.node, self.busy, self.selected = node, busy, None

    def tryBarrierLock(self):
        if self.busy:
            self.busy -= 1
            return False
        return True

    def unlock(self):
        pass

    def nodeByUniqueID(self, uid):
        return self.node if self.node is not None and uid == self.node.uniqueId() else None

    def setActiveNode(self, node):
        self.selected = node


def test_new_caption_is_selected_only_once_krita_is_done(monkeypatch):
    """Selecting a caption layer before Krita has finished adding it left Krita in the state
    that crashed it on the next Move (2026-09-23, 2026-11-02): wait for the real conditions."""
    front = []
    krita = SimpleNamespace(instance=lambda: SimpleNamespace(activeDocument=lambda: front[0]))
    monkeypatch.setattr(text, "Krita", krita)
    node = SimpleNamespace(uniqueId=lambda: "cap")

    busy = _Doc(node, busy=3)  # still working for a while: selected once it's idle
    front[:] = [busy]
    text.activate_later(busy, node)
    _spin(100)
    assert busy.selected is None
    _spin(600)
    assert busy.selected is node

    behind = _Doc(node)  # you switched documents meanwhile: leave it alone
    front[:] = [_Doc(node)]
    text.activate_later(behind, node)
    _spin(200)
    assert behind.selected is None

    undone = _Doc(None)  # the caption was undone meanwhile
    front[:] = [undone]
    text.activate_later(undone, node)
    _spin(200)
    assert undone.selected is None

    stuck = _Doc(node, busy=10**6)  # never idle: give up rather than force it
    front[:] = [stuck]
    text.activate_later(stuck, node, tries=2)
    _spin(500)
    assert stuck.selected is None


def test_thoughts_go_under_the_captions():
    """The shadow tool (thoughts.kra) sits over the artwork but under every caption, so what
    you paint on it never covers the text."""
    from ai_diffusion.captions import stamps

    from .test_base_layer import _KritaNode

    doc = SimpleNamespace(createGroupLayer=_KritaNode)
    names = lambda node: [n.name() for n in node.children]

    root = _KritaNode("root")  # a caption doc: the image, then CAPTIONS with a caption in it
    root.addChildNode(_KritaNode("Image"), None)
    group = _KritaNode(text.CAPTION_GROUP)
    root.addChildNode(group, root.children[0])
    group.addChildNode(_KritaNode("[cap] hi"), None)
    doc.rootNode = lambda: root
    stamps.under_captions(doc, _KritaNode("add black for shadow"))
    assert names(root) == ["Image", "add black for shadow", text.CAPTION_GROUP]
    assert names(group) == ["[cap] hi"]

    root = _KritaNode("root")  # no CAPTIONS group yet: it's made, the shadow goes under it
    root.addChildNode(_KritaNode("Image"), None)
    doc.rootNode = lambda: root
    stamps.under_captions(doc, _KritaNode("add black for shadow"))
    assert names(root) == ["Image", "add black for shadow", text.CAPTION_GROUP]


def test_thoughts_set_the_foreground_black(monkeypatch):
    import krita

    from ai_diffusion.captions import stamps

    picked = []
    view = SimpleNamespace(canvas=lambda: None, setForeGroundColor=picked.append)
    window = SimpleNamespace(activeView=lambda: view)
    monkeypatch.setattr(stamps, "Krita", SimpleNamespace(
        instance=lambda: SimpleNamespace(activeWindow=lambda: window)))
    monkeypatch.setattr(krita, "ManagedColor", SimpleNamespace(
        fromQColor=lambda qcolor, canvas: qcolor.name()), raising=False)
    stamps.foreground_black()
    assert picked == ["#000000"]
