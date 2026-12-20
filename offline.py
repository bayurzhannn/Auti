"""Package the reviewed child view as a single portable file with no network access."""
import base64
import json

from common import BASE_DIR

STATIC = BASE_DIR / "static"


def bundle(steps, prefs, voice):
    def read(name):
        return (STATIC / name).read_text(encoding="utf8")

    def resource(name):
        return base64.b64encode((STATIC / name).read_bytes()).decode()

    data = dict(steps=steps, voice=voice != "off",
                prefs={k: prefs[k] for k in ("calm", "next", "large", "reward", "volume", "speed") if k in prefs})
    # No reference photo, notes, local paths, generation prompts or service credentials.
    payload = json.dumps(data, ensure_ascii=True).replace("<", "\\u003c")
    component = read("view.js").replace("export default function", "function", 1)
    component = component.replace("app/static/win.svg", "data:image/svg+xml;base64," + resource("win.svg"))
    source = """<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'">
<title>NeuroStep · Занятие</title>
<style>html,body{margin:0;background:#f7f8f5}
@font-face{font-family:Nunito;font-weight:200 1000;src:url(data:font/ttf;base64,FONTDATA)}
STYLES</style>
<body><main lang="ru"></main>
<noscript>Откройте файл в браузере с включённым JavaScript.</noscript>
<script type="application/json" id="routine">PAYLOAD</script>
<script>COMPONENT
PLAYER
</script></body></html>"""
    source = (source.replace("FONTDATA", resource("Nunito.ttf")).replace("STYLES", ":root"+read("theme.css").split(":root",1)[1]+read("style.css").replace('url("/art/desk-960.webp")', "none"))
              .replace("COMPONENT", component).replace("PLAYER", read("offline.js"))
              .replace("PAYLOAD", payload))
    return (source + "\n<!-- Nunito\n" + read("OFL.txt").replace("--", "—") + "\n-->").encode("utf8")
