from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "http://localhost:7712"
SEARCH_TERM = "trans"


def _contains_case_insensitive(value: str, term: str) -> bool:
    return term.lower() in value.lower()


def _run() -> None:
    query = urllib.parse.urlencode({"search": SEARCH_TERM})
    url = f"{BASE_URL}/api/taxonomy/groups?{query}"

    try:
        with urllib.request.urlopen(url) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Failed to call taxonomy groups endpoint at {url}. Is the backend running?"
        ) from exc

    if not isinstance(data, list):
        raise AssertionError("Expected list response from taxonomy groups endpoint")

    matched_group_names = [
        str(row.get("group_name", ""))
        for row in data
        if isinstance(row, dict) and _contains_case_insensitive(str(row.get("group_name", "")), SEARCH_TERM)
    ]

    if not matched_group_names:
        raise AssertionError(
            f"Expected at least one taxonomy group containing '{SEARCH_TERM}' (case-insensitive)"
        )

    print("Matched taxonomy group_names:")
    for name in matched_group_names:
        print(f"- {name}")

    print("verify_taxonomy_group_search: PASS")


if __name__ == "__main__":
    try:
        _run()
    except Exception as exc:  # noqa: BLE001
        print(f"verify_taxonomy_group_search: FAIL ({exc})", file=sys.stderr)
        raise
