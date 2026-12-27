from matcha_anki_server.device_css import image_names, shown_width, sized_images, split_width, trim_css

CSS = """/* note type */
.card { font-size: 20px; }
.nightMode .card, .card.night_mode { color: white; }
.word, .unused { font-weight: bold; }
#gone { color: red; }
@font-face { font-family: X; src: url(x.ttf); }
@media (max-width: 600px) { .word { font-size: 18px; } .other { color: blue; } }
li:not(.skip) { margin: 0; }
"""


def test_trim_css_keeps_only_what_the_card_uses():
    out = trim_css(CSS, '<div class="word">犬</div><ul><li>a</li></ul>')
    assert out == (".card{font-size: 20px;}.word{font-weight: bold;}"
                   "@media (max-width: 600px){.word{font-size: 18px;}}li:not(.skip){margin: 0;}")


def test_sized_images_marks_pictures_drawn_narrower():
    sizes = {"big.png": (380, 200), "small.png": (40, 40)}
    html = '<img src="big.png" width="100"><img src="small.png" width="100"><img src="free.png">'
    out = sized_images(html, "", sizes.get)
    assert out == '<img src="big.png#w146" width="100"><img src="small.png" width="100"><img src="free.png">'
    assert split_width("big.png#w146") == ("big.png", 146)


def test_shown_width_follows_css_and_height():
    assert shown_width('<img src="a" style="height: 50px">', {}, (300, 150)) == 300 * int(50 * 1.46) // 150
    assert shown_width('<img src="a">', {"max-width": "120px"}, (380, 200)) == int(120 * 1.46)
    assert shown_width('<img src="a">', {"max-width": "100%"}, (380, 200)) is None


def test_trim_css_reads_unquoted_class_and_id():
    out = trim_css("ul.zebra li:not(.keep){text-decoration:line-through}#k{color:red}", "<ul class=zebra><li id=k>a</li></ul>")
    assert out == "ul.zebra li:not(.keep){text-decoration:line-through}#k{color:red}"


def test_picture_names_with_spaces_and_entities():
    html = """<img src="my photo 1.jpg"><img class=x src='l"été.png'><img src=plain.png><img src="Tom &amp; Jerry.gif"><img src="">"""
    assert image_names(html) == ["my photo 1.jpg", 'l"été.png', "plain.png", "Tom &amp; Jerry.gif"]
    out = sized_images('<img src="my photo 1.jpg" width="100">', "", {"my photo 1.jpg": (380, 200)}.get)
    assert out == '<img src="my photo 1.jpg#w146" width="100">'
