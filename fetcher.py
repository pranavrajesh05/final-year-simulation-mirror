import requests
from xml.etree import ElementTree as ET

url = (
    "https://ndem.nrsc.gov.in/geoserver_v3_50d/wms"
    "?service=WMS&request=GetCapabilities"
)

xml = requests.get(url, timeout=60).text
root = ET.fromstring(xml)

for node in root.iter():
    name = node.find("{http://www.opengis.net/wms}Name")
    title = node.find("{http://www.opengis.net/wms}Title")
    if name is not None and title is not None:
        text = f"{name.text} {title.text}".lower()
        if any(x in text for x in ["kerala", "2026", "flood", "inund"]):
            print(name.text, "=>", title.text)
