#!/usr/bin/env python3
"""Set the module manifest for one Odoo series (18, 19 or 20).

Odoo 20 replaced ir.model.access and ir.rule with ir.access, so its manifest lists
security/ir.access.csv instead of security/ir.model.access.csv + security/mig_security.xml.
Everything else is the same code. Run before committing a release branch:

    python3 scripts/set_series.py 20
"""
import os
import re
import sys

MANIFEST = os.path.join(os.path.dirname(__file__), "..", "busy_zoho_migration_kit", "__manifest__.py")
LEGACY = '        "security/mig_security.xml",\n        "security/ir.model.access.csv",\n'
MODERN = '        "security/ir.access.csv",\n'


def main(series):
    if series not in ("18", "19", "20"):
        sys.exit("usage: set_series.py 18|19|20")
    with open(MANIFEST, encoding="utf-8") as handle:
        text = handle.read()
    version = re.search(r'"version": "(?:\d+\.0\.)?(\d+\.\d+\.\d+)"', text).group(1)
    text = re.sub(r'"version": "[^"]+"', '"version": "%s.0.%s"' % (series, version), text)
    if series == "20":
        text = text.replace(LEGACY, MODERN)
    elif MODERN in text:
        text = text.replace(MODERN, LEGACY)
    with open(MANIFEST, "w", encoding="utf-8") as handle:
        handle.write(text)
    print("manifest set for Odoo %s.0 (version %s.0.%s)" % (series, series, version))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
