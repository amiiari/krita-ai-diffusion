from ai_diffusion.base_layer import base_image


def test_base_image(tmp_path):
    for name in ("1r3.png", "1r3.ora", "1r3-hires-adetailer.png", "10r13.jpg", "flower2.png"):
        (tmp_path / name).touch()

    def p(name):
        return str(tmp_path / name)

    assert base_image(p("1r3.ora")) == p("1r3.png")  # the Content Manager's edit doc
    assert base_image(p("1r3-hires-adetailer.png")) == p("1r3.png")  # opened directly
    assert base_image(p("10r13-hires.png")) == p("10r13.jpg")
    assert base_image(p("1r3.png")) is None  # the base itself
    assert base_image(p("2r1.ora")) is None  # no base next to it
    assert base_image(p("flower2.png")) is None  # not NrM-named
    assert base_image("") is None  # an unsaved document
