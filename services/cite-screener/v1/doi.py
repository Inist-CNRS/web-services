#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json
import sys
import citation_detect as cd

for line in sys.stdin:
    try:
        line0 = json.loads(line)
        result = cd.extract_citation_and_miscitation_from_doi(line0)
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
