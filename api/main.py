"""API de ResolveIQ. Les données d'analyse sont en lecture seule et aucune décision n'est exécutée
automatiquement ; seuls les comptes de l'application sont modifiables."""
import logging
import os
from datetime import datetime, timezone
from enum import IntEnum
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Cookie, Depends, FastAPI, HTTPException, Path as Path_, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from pydantic import BaseModel, Field

from api import analysis, auth, insight, queue, simulator, technical, ticket
from api.auth import need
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


app = FastAPI(title=f"{C['product']['name']} — API analytique", docs_url=None,
              openapi_url=None, redoc_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    # Fichiers compilés : leur nom change avec leur contenu. Les réponses liées à une session ne sont
    # jamais conservées ; la page d'accueil est toujours revalidée.
    path = request.url.path
    response.headers["Cache-Control"] = ("public, max-age=31536000, immutable" if path.startswith("/assets/")
                                         else "no-store" if path.startswith("/api/") else "no-cache")
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
    return response


@app.exception_handler(Unavailable)
async def unavailable(_: Request, error: Unavailable):
    log.warning("donnees indisponibles : %s", error)
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/api/health")
def health():
    return {"etat": "ok", "donnees": freshness()["etat"]}


Role = Literal[tuple(auth.ROLES)]


class Credentials(BaseModel):
    identifiant: str = Field(min_length=1, max_length=60)
    mot_de_passe: str = Field(min_length=1, max_length=200)


class NewAccount(BaseModel):
    identifiant: str = Field(pattern=r"^[a-z][a-z0-9._-]{2,39}$")
    mot_de_passe: str = Field(min_length=12, max_length=200)
    role: Role


class AccountChange(BaseModel):
    role: Role | None = None
    actif: bool | None = None


class NewPassword(BaseModel):
    actuel: str = Field(min_length=1, max_length=200)
    nouveau: str = Field(min_length=12, max_length=200)


Session = Annotated[str | None, Cookie(alias=auth.COOKIE)]
Account = Annotated[dict, Depends(auth.current)]
WRITE = [Depends(auth.same_origin)]


@app.get("/api/session")
def get_session(token: Session = None):
    """Seule route de données ouverte sans connexion : nom du produit et compte connecté."""
    account = auth.session(token)
    return {"produit": C["product"], "compte": auth.public(account) if account else None}


@app.post("/api/session", dependencies=WRITE)
def open_session(body: Credentials, request: Request, response: Response):
    address = request.client.host if request.client else ""
    token, account = auth.login(body.identifiant, body.mot_de_passe, address)
    response.set_cookie(auth.COOKIE, token, max_age=auth.HOURS * 3600, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/api")
    return {"produit": C["product"], "compte": account}


@app.delete("/api/session", status_code=204, dependencies=WRITE)
def close_session(response: Response, token: Session = None):
    auth.logout(token)
    response.delete_cookie(auth.COOKIE, path="/api")


@app.post("/api/mot-de-passe", status_code=204, dependencies=WRITE)
def change_password(body: NewPassword, account: Account):
    auth.new_password(account, body.actuel, body.nouveau)


@app.get("/api/comptes", dependencies=[need("comptes")])
def get_accounts():
    return auth.accounts()


@app.post("/api/comptes", status_code=201, dependencies=[need("comptes"), *WRITE])
def create_account(body: NewAccount):
    auth.create(body.identifiant, body.mot_de_passe, body.role)
    return {"identifiant": body.identifiant}


@app.patch("/api/comptes/{name}", status_code=204, dependencies=[need("comptes"), *WRITE])
def change_account(name: Annotated[str, Path_(max_length=60)], body: AccountChange, account: Account):
    auth.change(name, account, body.role, body.actif)


@app.get("/api/meta", dependencies=[need("pilotage")])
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


@app.get("/api/overview", dependencies=[need("pilotage")])
def get_overview(days: Days = Days.mois, category: Categories = [], priority: Priorities = []):
    return overview(int(days), category, priority)


@app.get("/api/tickets", dependencies=[need("pilotage")])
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


@app.get("/api/tickets/{ticket_id}", dependencies=[need("pilotage")])
def get_ticket(ticket_id: Annotated[int, Path_(ge=1, le=2**63 - 1)]):
    found = ticket.detail(ticket_id)
    if found is None:
        raise HTTPException(404, "Ce ticket n’est pas, ou n’est plus, dans la file des tickets ouverts.")
    return found


@app.get("/api/simulateur", dependencies=[need("decision")])
def simulate(jeu: Literal[simulator.SETS] | None = None,
             seuil: Annotated[float | None, Query(ge=0, le=1)] = None,
             capacite: Annotated[int | None, Query(ge=1, le=500)] = None,
             cout_fn: Annotated[float | None, Query(ge=0, le=1000)] = None,
             cout_fp: Annotated[float | None, Query(ge=0, le=1000)] = None):
    """Étudie un seuil sans rien modifier : ni modèle, ni configuration, ni file d'intervention."""
    return simulator.simulate(jeu, seuil, capacite, cout_fn, cout_fp)


@app.get("/api/prevision", dependencies=[need("pilotage")])
def get_forecast():
    """Volumes attendus sur 7 jours, intervalle et erreurs mesurées."""
    return insight.forecast()


@app.get("/api/derive", dependencies=[need("modeles")])
def get_drift():
    """Dérive des variables, des prédictions et des performances. Information seulement."""
    return insight.drift()


Month = Annotated[str | None, Query(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")]


@app.get("/api/analyse", dependencies=[need("analyse")])
def get_analysis(month: Month = None, category: Category | None = None, priority: Priority | None = None):
    """Cube Spark SQL : une seule cellule par lecture, donc aucun double comptage."""
    return analysis.analyse(month, category, priority)


@app.get("/api/risques", dependencies=[need("decision")])
def get_risks():
    return analysis.risks()


@app.get("/api/equipes", dependencies=[need("equipes")])
def get_teams(fenetre: Literal["90 jours", "Historique"] = "90 jours"):
    return analysis.teams(fenetre)


@app.get("/api/satisfaction", dependencies=[need("satisfaction")])
def get_satisfaction(category: Category | None = None, months: Annotated[int, Query(ge=1, le=36)] = 12):
    return analysis.satisfaction(category, months)


@app.get("/api/modeles", dependencies=[need("modeles")])
def get_models(jeu: Literal[simulator.SETS] | None = None):
    return technical.models(jeu)


@app.get("/api/qualite", dependencies=[need("qualite")])
def get_quality():
    return technical.quality()


@app.get("/api/supervision", dependencies=[need("supervision")])
def get_supervision():
    return technical.supervision()


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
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
