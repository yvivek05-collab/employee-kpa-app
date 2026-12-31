"""Plain-text representation of formatted project delay reasons."""
from html.parser import HTMLParser

PREFIX = "[formatted-reason]"


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "iframe", "object", "svg"):
            self.hidden += 1
        elif not self.hidden and tag in ("br", "p", "div", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "iframe", "object", "svg") and self.hidden:
            self.hidden -= 1
        elif not self.hidden and tag in ("p", "div", "li"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain_delay_reason(value):
    value = value or ""
    if not value.startswith(PREFIX):
        return value.strip()
    parser = _Text()
    parser.feed(value[len(PREFIX):])
    return "".join(parser.parts).replace("\xa0", " ").strip()
