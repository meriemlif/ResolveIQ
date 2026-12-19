"""Exécute la requête de chaque panneau Grafana et signale les erreurs. Lancer depuis la racine."""
import base64
import json
import urllib.error
import urllib.request
from pathlib import Path

ENV = dict(line.split("=", 1) for line in Path(".env").read_text(encoding="utf-8").splitlines()
           if "=" in line and not line.startswith("#"))
URL = f"http://127.0.0.1:{ENV['GRAFANA_PORT']}"
AUTH = base64.b64encode(f"admin:{ENV['GRAFANA_ADMIN_PASSWORD']}".encode()).decode()


def call(path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        URL + path, data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Basic {AUTH}", "Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(request, timeout=30))
    except urllib.error.HTTPError as error:
        return json.load(error)


def main() -> None:
    board = call("/api/dashboards/uid/supportai-monitoring")["dashboard"]
    errors = 0
    for panel in board["panels"]:
        answer = call("/api/ds/query", {"from": "now-3h", "to": "now", "queries": [
            {**panel["targets"][0], "intervalMs": 10000, "maxDataPoints": 500}]})
        result = answer.get("results", {}).get("A", {})
        error = result.get("error") or (None if result else answer)
        values = [f["data"]["values"] for f in result.get("frames", [])]
        rows = len(values[0][0]) if values and values[0] else 0
        errors += bool(error)
        print(f"{'ERREUR' if error else 'OK    '} {panel['title']} : {error or f'{rows} lignes'}"
              + (f", valeur {values[0][0][0]}" if panel["type"] == "stat" and rows else ""))
    if errors:
        raise SystemExit(f"{errors} panneau(x) en erreur")


if __name__ == "__main__":
    main()
