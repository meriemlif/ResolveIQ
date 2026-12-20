"""API analytique de ResolveIQ : lecture seule, aucune décision n'est exécutée automatiquement."""
import logging
import os
from datetime import datetime, timezone
from enum import IntEnum
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path as Path_, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api import insight, queue, simulator, ticket
from api.overview import freshness, overview
from api.store import Unavailable, conf

log = logging.getLogger("resolveiq")
C = conf()
Category = Literal[tuple(C["categories"])]
Priority = Literal[tuple(C["priorities"])]
Level = Literal[queue.LEVELS]
Categories = Annotated[list[Category], Query()]
Priorities = Annotated[list[Priority], Query()]


class Days(IntEnum):
    semaine, mois, trimestre = 7, 30, 90


app = FastAPI(title=f"{C['product']['name']} — API analytique", docs_url="/api/docs",
              openapi_url="/api/openapi.json", redoc_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    # Fichiers compilés : leur nom change avec leur contenu. Le reste est toujours revalidé.
    response.headers["Cache-Control"] = ("public, max-age=31536000, immutable"
                                         if request.url.path.startswith("/assets/") else "no-cache")
    if not request.url.path.startswith("/api/docs"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
    return response


@app.exception_handler(Unavailable)
async def unavailable(_: Request, error: Unavailable):
    log.warning("donnees indisponibles : %s", error)
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/api/health")
def health():
    return {"etat": "ok", "donnees": freshness()["etat"]}


@app.get("/api/meta")
def meta():
    """Référentiel métier, fraîcheur et règles de priorisation en vigueur."""
    m, d = queue.model(), C["decision"]
    return {
        "produit": C["product"], "categories": C["categories"],
        "priorites": C["priorities"][::-1], "sla_heures": C["sla_hours"],
        "statuts_ouverts": C["statuses"][:2], "maintenant": datetime.now(timezone.utc),
        "fraicheur": freshness(),
        "regles": {"seuil_eleve": m["landmark"]["seuil_eleve"],
                   "seuil_surveillance": m["landmark"]["seuil_surveillance"],
                   "fenetre_immediate_heures": d["immediate_window_hours"],
                   "precision_cible": d["precision_target"], "rappel_cible": d["recall_target"]},
        "modele": {"nom": m["name"], "version": m["version"], "entraine_le": m["trained_at"]},
    }


@app.get("/api/overview")
def get_overview(days: Days = Days.mois, category: Categories = [], priority: Priorities = []):
    return overview(int(days), category, priority)


@app.get("/api/tickets")
def get_tickets(level: Level | None = None, category: Categories = [], priority: Priorities = [],
                q: Annotated[str, Query(max_length=20, pattern=r"^\d*$")] = "",
                within: Annotated[float | None, Query(gt=0, le=72)] = None,
                risk_min: Annotated[float | None, Query(ge=0, le=1)] = None,
                unassigned: bool = False, sort: Literal[queue.SORTS] = "urgence", desc: bool = False,
                page: Annotated[int, Query(ge=1)] = 1, size: Annotated[int, Query(ge=5, le=100)] = 25):
    """Tickets ouverts. Les effectifs par niveau tiennent compte des filtres, pas de l'onglet."""
    found = queue.select(queue.current(), category, priority, search=q, within=within,
                         risk_min=risk_min, unassigned=unassigned)
    levels = queue.counts(found)
    if level:
        found = [t for t in found if t["niveau"] == level]
    found = queue.order(found, sort, desc)
    return {"total": len(found), "niveaux": levels, "page": page, "taille": size,
            "tickets": [queue.public(t) for t in found[(page - 1) * size:page * size]]}


@app.get("/api/tickets/{ticket_id}")
def get_ticket(ticket_id: Annotated[int, Path_(ge=1, le=2**63 - 1)]):
    found = ticket.detail(ticket_id)
    if found is None:
        raise HTTPException(404, "Ce ticket n’est pas, ou n’est plus, dans la file des tickets ouverts.")
    return found


@app.get("/api/simulateur")
def simulate(jeu: Literal[simulator.SETS] = "réserve",
             seuil: Annotated[float | None, Query(ge=0, le=1)] = None,
             capacite: Annotated[int | None, Query(ge=1, le=500)] = None,
             cout_fn: Annotated[float | None, Query(ge=0, le=1000)] = None,
             cout_fp: Annotated[float | None, Query(ge=0, le=1000)] = None):
    """Étudie un seuil sans rien modifier : ni modèle, ni configuration, ni file d'intervention."""
    return simulator.simulate(jeu, seuil, capacite, cout_fn, cout_fp)


@app.get("/api/prevision")
def get_forecast():
    """Volumes attendus sur 7 jours, intervalle et erreurs mesurées."""
    return insight.forecast()


@app.get("/api/derive")
def get_drift():
    """Dérive des variables, des prédictions et des performances. Information seulement."""
    return insight.drift()


@app.get("/api/{path:path}", include_in_schema=False)
def unknown(path: str):
    raise HTTPException(404, "Ressource inconnue.")


# Application React compilée : une seule origine, donc pas de CORS à ouvrir.
DIST = Path(os.environ.get("FRONTEND_DIST", "/srv/dist"))
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str):
        target = (DIST / path).resolve()
        inside = target.is_relative_to(DIST.resolve()) and target.is_file()
        return FileResponse(target if inside else DIST / "index.html")
