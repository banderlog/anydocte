#!/usr/bin/env bash
# Run after docker load. No package downloads, host mounts or port publishing.
set -euo pipefail
cd "$(dirname "$0")"
version=$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')
for variant in slim full; do
  image="anydocte:$version-$variant"
  id=$(docker run -d --pull=never --network none --read-only --user 10001:10001 \
    --tmpfs /tmp:rw,nosuid,nodev,mode=1777,size=256m -e PORT=5006 -e PDF_DPI=300 "$image")
  trap 'docker rm -f "$id" >/dev/null' EXIT
  fixture=$(PYTHONPATH=tests python3 -c 'from sample_pdf import make_text_pdf; import base64; print(base64.b64encode(make_text_pdf("The quick brown fox jumps over the lazy dog. " * 3)).decode())')
  docker exec -i "$id" python - "$variant" "$version" "$fixture" <<'PY'
import base64, io, json, subprocess, sys, time
from importlib.util import find_spec
from pathlib import Path
from urllib.request import Request, urlopen
from PIL import Image, ImageDraw, ImageFont

variant, version, fixture = sys.argv[1:]
assert find_spec('pip') is None
languages = set(subprocess.check_output(['tesseract', '--list-langs'], text=True).splitlines()[1:])
assert {'eng', 'ukr', 'rus'} <= languages
assert len(languages) == 3 if variant == 'slim' else len(languages) > 3
if variant == "slim":
    shipped = {p.stem.split("-")[-1] for p in Path("/nix/store").rglob("*.traineddata")}
    assert shipped == languages, shipped - languages
base = 'http://127.0.0.1:5006'
for i in range(50):
    try:
        with urlopen(base + '/health', timeout=3) as response:
            assert json.load(response)['pdf_dpi'] == 300
        break
    except OSError:
        time.sleep(0.1)
else:
    raise TimeoutError('Service failed to start')

def extract(data, route='/v1/extract', method='POST'):
    request = Request(base + route, data=data, method=method)
    with urlopen(request, timeout=60) as response:
        return json.load(response)

native = extract(base64.b64decode(fixture))
assert native['method'] == 'native_pdf' and not native['ocr'] and 'quick brown fox' in native['text']
assert 'bolt' in extract(b'name,qty\nbolt,4\nnut,7\n')['text']
assert extract(b'{"example":1}')['method'] == 'native_text'
image = Image.new('RGB', (1250, 250), 'white')
ImageDraw.Draw(image).text((60,60), 'ORCHARD SURVEY', fill='black', font=ImageFont.load_default(size=84))
for kind in ['PNG', 'PDF']:
    buf = io.BytesIO()
    image.save(buf, format=kind, resolution=300)
    if kind == 'PNG':
        result = extract(buf.getvalue())
        assert result['provider_version'] == version and result['ocr'] and 'ORCHARD' in result['text']
    else:
        doc, = extract(buf.getvalue(), '/v1/process', 'PUT')
        assert doc['metadata']['method'] == 'pdf_ocr' and 'ORCHARD' in doc['page_content']
print(f'{variant}: {version}, {len(languages)} languages, offline JSON, CSV, PNG, native and scanned PDF passed')
PY
  docker rm -f "$id" >/dev/null
  trap - EXIT
done
