"""Déclare (ou met à jour) le connecteur Debezium PostgreSQL et attend qu'il tourne. Rejouable."""
import json
import os
import time
import urllib.error
import urllib.request

URL = os.environ.get("CONNECT_URL", "http://connect:8083")
NAME = "supportai-postgres"
CONFIG = {
    "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
    "tasks.max": "1",
    "plugin.name": "pgoutput",
    "database.hostname": "postgres",
    "database.port": "5432",
    "database.user": "cdc_reader",
    "database.password": "${env:CDC_PASSWORD}",
    "database.dbname": "support_ops",
    "topic.prefix": "supportai",
    "schema.include.list": "support",
    "table.include.list": "support.tickets,support.ticket_events,support.feedbacks",
    "publication.name": "supportai_cdc",
    "publication.autocreate.mode": "disabled",
    "slot.name": "supportai_bigdata",
    "snapshot.mode": "initial",
    "tombstones.on.delete": "false",
    "key.converter": "org.apache.kafka.connect.json.JsonConverter",
    "key.converter.schemas.enable": "false",
    "value.converter": "org.apache.kafka.connect.json.JsonConverter",
    "value.converter.schemas.enable": "false",
    "topic.creation.default.replication.factor": "1",
    "topic.creation.default.partitions": "3",
}


def call(path: str, body: dict | None = None):
    request = urllib.request.Request(
        URL + path, method="PUT" if body else "GET",
        data=json.dumps(body).encode() if body else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def status() -> dict:
    return call(f"/connectors/{NAME}/status")


def healthy(state: dict) -> bool:
    return (state["connector"]["state"] == "RUNNING" and bool(state["tasks"])
            and all(task["state"] == "RUNNING" for task in state["tasks"]))


def main() -> None:
    call(f"/connectors/{NAME}/config", CONFIG)
    deadline = time.monotonic() + 90
    state = None
    while time.monotonic() < deadline:
        try:
            state = status()
            if healthy(state):
                print(f"Connecteur {NAME} : RUNNING")
                return
        except urllib.error.HTTPError:
            pass  # état pas encore publié
        time.sleep(1)
    raise SystemExit(f"Connecteur non opérationnel : {json.dumps(state)[:800]}")


if __name__ == "__main__":
    main()
