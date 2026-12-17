#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import citation_detect as cd
import json
import sys

for line in sys.stdin:
    if not line:
        continue
    result = {"value": {}}
    try:
        line = json.loads(line)
        if isinstance(line, dict) and "filename" in line:
            result = {"id": line["filename"], "value": line["filename"]}
            result = cd.extract_citation_and_miscitation_from_pdf(result)
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"

    sys.stdout.write(json.dumps(result) + "\n")
