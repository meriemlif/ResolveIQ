"""Règles de qualité à l'entrée de Silver : une seule définition pour deux usages.

- Great Expectations mesure et documente chaque règle sur le lot entrant ;
- la condition SQL équivalente isole les lignes fautives vers la quarantaine.
Un test vérifie que les deux comptent exactement les mêmes lignes.
"""
from dataclasses import dataclass, field

from spark.common import conf

ACTIONS = ["créé", "priorité modifiée", "statut modifié", "pris en charge",
           "réponse envoyée (résolu)", "rouvert par le client", "fermé"]


@dataclass(frozen=True)
class Rule:
    name: str
    expectation: str          # classe Great Expectations
    column: str | None
    valid_sql: str | None     # None : contrôle du lot entier, sans rejet de ligne
    kwargs: dict = field(default_factory=dict)
    blocking: bool = True     # True : la ligne fautive part en quarantaine


def _values(items: list[str]) -> str:
    return ", ".join("'" + item.replace("'", "''") + "'" for item in items)


def _present(column: str) -> Rule:
    return Rule(f"{column}_present", "ExpectColumnValuesToNotBeNull", column,
                f"{column} IS NOT NULL")


def _allowed(column: str, items: list[str], blocking: bool = True) -> Rule:
    return Rule(f"{column}_autorise", "ExpectColumnValuesToBeInSet", column,
                f"{column} IS NULL OR {column} IN ({_values(items)})",
                {"value_set": items}, blocking)


def rules(table: str) -> list[Rule]:
    c = conf()
    if table == "tickets":
        return [
            _present("id"), _present("created_at"), _present("category"), _present("priority"),
            _present("updated_at"),
            _allowed("category", c["categories"]), _allowed("priority", c["priorities"]),
            _allowed("status", c["statuses"]), _allowed("channel", c["channels"], blocking=False),
            Rule("delai_non_negatif", "ExpectColumnValuesToBeBetween", "resolution_hours",
                 "resolution_hours IS NULL OR resolution_hours >= 0", {"min_value": 0}),
            Rule("id_unique", "ExpectColumnValuesToBeUnique", "id", None, blocking=False),
            Rule("canal_renseigne", "ExpectColumnValuesToNotBeNull", "channel", None,
                 {"mostly": 0.90}, False),
        ]
    if table == "ticket_events":
        return [_present("id"), _present("ticket_id"), _present("created_at"),
                _allowed("action", ACTIONS),
                Rule("id_unique", "ExpectColumnValuesToBeUnique", "id", None, blocking=False)]
    if table == "feedbacks":
        return [_present("id"), _present("ticket_id"), _present("created_at"), _present("rating"),
                Rule("note_entre_1_et_5", "ExpectColumnValuesToBeBetween", "rating",
                     "rating IS NULL OR rating BETWEEN 1 AND 5",
                     {"min_value": 1, "max_value": 5}),
                Rule("id_unique", "ExpectColumnValuesToBeUnique", "id", None, blocking=False)]
    raise ValueError(table)
