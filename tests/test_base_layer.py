from ai_diffusion.base_layer import base_image


def test_base_image(tmp_path):
    for name in ("1r3.png", "1r3.ora", "1r3-hires-adetailer.png", "10r13.jpg", "flower2.png",
                 "15.1r3.png", "11r3.png", "nsfw1r1.png"):
        (tmp_path / name).touch()

    def p(name):
        return str(tmp_path / name)

    assert base_image(p("1r3.ora")) == p("1r3.png")  # the Content Manager's edit doc
    assert base_image(p("1r3-hires-adetailer.png")) == p("1r3.png")  # opened directly
    assert base_image(p("10r13-hires.png")) == p("10r13.jpg")
    assert base_image(p("1r3.png")) == p("1r3.png")  # the base itself: restores its saved pixels
    assert base_image(p("2r1.ora")) is None  # no base next to it
    assert base_image(p("flower2.png")) is None  # not NrM-named
    assert base_image(p("flower2-hires.png")) is None
    # the GENSO set's names: comic panels, a stray "png" in the stem, test prefixes
    assert base_image(p("15.1r3.ora")) == p("15.1r3.png")
    assert base_image(p("15.1r3-hires-adetailer.png")) == p("15.1r3.png")
    assert base_image(p("15.2r4.ora")) is None  # 15.1's base isn't 15.2's
    assert base_image(p("11r3png-hires-adetailer.png")) == p("11r3.png")
    assert base_image(p("nsfw1r1-hires.png")) == p("nsfw1r1.png")
    assert base_image("") is None  # an unsaved document


class _KritaNode:
    """Krita's real rules, which the mock doesn't keep: addChildNode(n, above) puts n right
    ABOVE `above` (None = the top), and a node that was ever in the tree can't be added again
    (Krita's "!m_d->parent || !parent" assert)."""

    def __init__(self, name):
        self._name, self.children, self.parent, self.was_added = name, [], None, False

    def name(self):
        return self._name

    def setName(self, name):
        self._name = name

    def childNodes(self):
        return list(self.children)

    def uniqueId(self):
        return id(self)

    def duplicate(self):
        return _KritaNode(self._name + " Copy")

    def addChildNode(self, node, above):
        assert not node.was_added, f"{node.name()} re-added"
        assert above is None or above in self.children
        node.parent, node.was_added = self, True
        self.children.insert(self.children.index(above) + 1 if above else len(self.children), node)

    def remove(self):
        self.parent.children.remove(self)
        self.parent = None


def test_put_at_bottom_never_re_adds():
    from ai_diffusion.base_layer import put_at_bottom

    root = _KritaNode("root")
    hires, face = _KritaNode("Hires"), _KritaNode("ADetailer (erase me where bad)")
    root.addChildNode(hires, None)
    root.addChildNode(face, hires)
    base = _KritaNode("Base (Lanczos upscale)")

    assert put_at_bottom(root, base, list(root.children), face) is face  # active stays
    assert [n.name() for n in root.children] == [base.name(), "Hires", face.name()]
    assert hires not in root.children  # replaced by its copy, never added back

    # the bottom layer was the active one: its copy is what stays active
    root2, only = _KritaNode("root"), _KritaNode("Hires")
    root2.addChildNode(only, None)
    kept = put_at_bottom(root2, _KritaNode("base"), list(root2.children), only)
    assert kept is root2.children[1] and kept.name() == "Hires"

    # a group at the bottom: it and the active layer inside it get new ids, reported before removal
    root3, group, child = _KritaNode("root"), _KritaNode("group"), _KritaNode("child")
    root3.addChildNode(group, None)
    group.addChildNode(child, None)

    def duplicate():
        copy = _KritaNode("group")
        copy.addChildNode(_KritaNode("child"), None)
        return copy

    group.duplicate = duplicate
    moved = {}

    def replaced(ids):
        assert group in root3.children
        moved.update(ids)

    kept = put_at_bottom(root3, _KritaNode("base"), [group], child, replaced)
    new_group = root3.children[1]
    assert kept is new_group.children[0]
    assert moved == {group.uniqueId(): new_group.uniqueId(), child.uniqueId(): kept.uniqueId()}
