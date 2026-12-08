"""Render a release badge from the full hosted pytest-cov JSON report."""

import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET


def write_badge(report: Path, version: str, output: Path) -> None:
    rate = json.loads(report.read_text(encoding="utf-8"))["totals"]["percent_covered"]
    value = f"{rate:.1f}% ({version})"
    title = f"coverage: {value}"
    width = len(value) * 7 + 12
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                     width=str(68 + width), height="20", role="img",
                     attrib={"aria-label": title})
    ET.SubElement(svg, "title").text = title
    ET.SubElement(svg, "rect", width="68", height="20", fill="#555")
    ET.SubElement(svg, "rect", x="68", width=str(width), height="20",
                  fill="#4c1" if rate >= 90 else "#97ca00")
    group = ET.SubElement(svg, "g", fill="#fff", attrib={
        "font-family": "DejaVu Sans,Verdana,Geneva,sans-serif",
        "font-size": "11", "text-anchor": "middle",
    })
    ET.SubElement(group, "text", x="34", y="14").text = "coverage"
    ET.SubElement(group, "text", x=str(68 + width // 2), y="14").text = value
    ET.indent(svg)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(ET.tostring(svg, encoding="unicode") + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("version")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_badge(args.report, args.version, args.output)
