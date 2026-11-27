"""Inline the trailer's local scripts into one self-contained HTML file."""

import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parent
DEST = SRC.parent / "sentinel-trailer.html"


def inline(match: re.Match) -> str:
    body = (SRC / match.group(1)).read_text().replace("</script", "<\\/script")
    return f"<script>/* {match.group(1)} */\n{body}\n</script>"


html = (SRC / "trailer.html").read_text()
out = re.sub(r"<!--INLINE:([\w.-]+)-->.*?<!--/INLINE-->", inline, html, flags=re.S)
DEST.write_text(out)
print(DEST, len(out))
