"""SupportAI Analytics — dashboard métier. Toutes les valeurs viennent des tables Gold publiées."""
import os

import pandas as pd
import plotly.graph_objects as go
import psycopg2
import streamlit as st

NIGHT, INDIGO, GREEN, RED, GREY, LINE = "#101828", "#5148e8", "#039855", "#d92d20", "#98a2b3", "#e4e7ec"
PRIORITIES = ["Basse", "Normale", "Élevée"]
PRIORITY_COLORS = {"Basse": "#aba5ff", "Normale": "#635bff", "Élevée": "#352f9c"}  # rampe ordonnée

st.set_page_config(page_title="SupportAI Analytics", page_icon="📊", layout="wide")
st.markdown(f"""<style>
[data-testid="stSidebar"] {{background:{NIGHT}}}
[data-testid="stSidebar"] * {{color:#f2f4f7}}
[data-testid="stMetric"] {{background:#fff;border:1px solid {LINE};border-radius:12px;padding:14px 16px}}
[data-testid="stMetricValue"] {{color:{NIGHT};font-size:1.7rem}}
.stApp {{background:#f8fafc}} h1,h2,h3 {{color:{NIGHT}}}
</style>""", unsafe_allow_html=True)


@st.cache_data(ttl=10, show_spinner=False)
def read(sql: str, params: tuple = ()) -> pd.DataFrame:
    cnx = psycopg2.connect(host=os.environ.get("PGHOST", "postgres"), dbname="analytics",
                           user="analytics", password=os.environ["ANALYTICS_PASSWORD"])
    try:
        with cnx.cursor() as cur:
            cur.execute(sql, params)
            return pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
    finally:
        cnx.close()


def serving(name: str) -> pd.DataFrame | None:
    try:
        return read(f"SELECT * FROM serving.{name}")
    except psycopg2.errors.UndefinedTable:
        return None


def need(name: str, hint: str) -> pd.DataFrame:
    frame = serving(name)
    if frame is None or frame.empty:
        st.info(f"Aucune donnée pour le moment. {hint}")
        st.stop()
    return frame


def integer(value) -> str:
    return "—" if pd.isna(value) else f"{int(value):,}".replace(",", " ")


def number(value, unit: str = "", digits: int = 1) -> str:
    return "—" if pd.isna(value) else f"{value:.{digits}f}".replace(".", ",") + unit


def percent(value) -> str:
    return "—" if pd.isna(value) else number(float(value) * 100, " %")


def show(fig: go.Figure, title: str, table: pd.DataFrame, height: int = 330, pct: str = "") -> None:
    """Style commun + tableau des valeurs, pour que rien ne repose sur la seule couleur."""
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=NIGHT)), height=height, separators=", ",
        margin=dict(l=8, r=16, t=48, b=8), paper_bgcolor="#fff", plot_bgcolor="#fff", bargap=.35,
        font=dict(family="Inter, Segoe UI, sans-serif", color="#475467", size=12),
        hoverlabel=dict(bgcolor="#fff", font_color=NIGHT),
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=1, xanchor="right"))
    fig.update_xaxes(gridcolor=LINE, zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=LINE, zeroline=False, automargin=True)
    if pct:
        fig.update_layout(**{f"{pct}axis_tickformat": ".0%"})
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
    with st.expander("Voir les valeurs"):
        st.dataframe(table, use_container_width=True, hide_index=True)


def ranked(frame: pd.DataFrame, label: str, value: str, title: str, pct=False, color=INDIGO) -> None:
    data = frame.sort_values(value)
    text = [percent(v) if pct else integer(v) for v in data[value]]
    fig = go.Figure(go.Bar(x=data[value].astype(float), y=data[label], orientation="h", text=text,
                           marker=dict(color=color, cornerradius=4), textposition="outside",
                           cliponaxis=False, hovertemplate="%{y} : %{text}<extra></extra>"))
    fig.update_xaxes(range=[0, float(data[value].max() or 1) * 1.18])
    show(fig, title, data[[label, value]], pct="x" if pct else "")


def rates(frame: pd.DataFrame, by) -> pd.DataFrame:
    """Agrège des lignes journalières : on somme numérateurs et dénominateurs, jamais des taux."""
    out = frame.groupby(by, as_index=False)[
        ["tickets", "tickets_resolus", "tickets_evalues_sla", "depassements_sla"]].sum()
    out["taux_depassement"] = out["depassements_sla"] / out["tickets_evalues_sla"].where(
        out["tickets_evalues_sla"] > 0)
    out["taux_respect"] = 1 - out["taux_depassement"]
    return out


def daily_filtered() -> pd.DataFrame:
    daily = need("kpi_daily", "Lancer le pipeline Gold.")
    daily["date"] = pd.to_datetime(daily["date"])
    a, b, c = st.columns([2, 2, 2])
    low, high = daily["date"].min().date(), daily["date"].max().date()
    period = a.date_input("Période", (low, high), min_value=low, max_value=high, format="DD/MM/YYYY")
    cats = b.multiselect("Catégories", sorted(daily["category"].unique()), placeholder="Toutes")
    prios = c.multiselect("Priorités initiales", PRIORITIES, placeholder="Toutes")
    if len(period) == 2:
        daily = daily[daily["date"].between(pd.Timestamp(period[0]), pd.Timestamp(period[1]))]
    if cats:
        daily = daily[daily["category"].isin(cats)]
    if prios:
        daily = daily[daily["priority"].isin(prios)]
    if daily.empty:
        st.warning("Aucun ticket pour ces filtres.")
        st.stop()
    return daily


def line(frame: pd.DataFrame, y: str, color: str, title: str, pct=False) -> None:
    fig = go.Figure(go.Scatter(
        x=frame["date"], y=frame[y].astype(float), mode="lines", line=dict(color=color, width=2),
        hovertemplate="%{y" + (":.1%" if pct else ":,.0f") + "}<extra></extra>"))
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(tickformat="%m/%Y", hoverformat="%d/%m/%Y")
    fig.update_yaxes(rangemode="tozero")
    show(fig, title, frame[["date", y]], pct="y" if pct else "")


def overview() -> None:
    k = need("kpi_global", "Lancer le pipeline Gold.").iloc[0]
    row = st.columns(4)
    row[0].metric("Tickets", integer(k.tickets))
    row[1].metric("Backlog (ouverts)", integer(k.tickets_ouverts))
    row[2].metric("Taux de résolution", percent(k.tickets_resolus / k.tickets))
    row[3].metric("Respect du SLA", percent(k.taux_respect_sla),
                  help="1 − dépassements / tickets dont le verdict SLA est connu")
    row = st.columns(4)
    row[0].metric("Dépassements SLA", integer(k.depassements_sla))
    row[1].metric("Résolution médiane", number(k.duree_mediane_h, " h"))
    row[2].metric("Satisfaction", number(k.satisfaction_moyenne, " / 5", 2))
    row[3].metric("Réouverture", percent(k.taux_reouverture))
    daily = need("kpi_daily", "")
    daily["date"] = pd.to_datetime(daily["date"])
    weekly = daily.assign(date=daily["date"].dt.to_period("W-SUN").dt.start_time)
    # Première et dernière semaines exclues : elles sont incomplètes.
    by_week = rates(weekly[(weekly["date"] > weekly["date"].min())
                           & (weekly["date"] < weekly["date"].max())], "date")
    left, right = st.columns(2)
    with left:
        line(by_week, "tickets", INDIGO, "Tickets créés par semaine")
    with right:
        line(by_week, "taux_respect", GREEN, "Taux de respect du SLA par semaine", pct=True)
    st.subheader("Réconciliation batch et temps réel")
    st.caption("Un ticket reçu par les deux chemins est compté une seule fois dans Gold.")
    st.dataframe(need("reconciliation", "").sort_values("ingestion_path"), hide_index=True,
                 use_container_width=True, column_config={
        "ingestion_path": "Chemin d'ingestion", "tickets": "Tickets",
        "derniere_version_flux": "Dernière version venue du flux",
        "derniere_mise_a_jour": st.column_config.DatetimeColumn("Dernier changement (UTC)", format="DD/MM/YYYY HH:mm:ss"),
        "calcule_le": st.column_config.DatetimeColumn("Calculé le (UTC)", format="DD/MM/YYYY HH:mm:ss")})
    st.caption(f"Indicateurs calculés le {pd.Timestamp(k.calcule_le):%d/%m/%Y à %H:%M:%S} (UTC). "
               "Données synthétiques.")


def tickets() -> None:
    daily = daily_filtered()
    left, right = st.columns(2)
    with left:
        ranked(rates(daily, "category"), "category", "tickets", "Tickets par catégorie")
    with right:
        ranked(rates(daily, "category"), "category", "taux_depassement",
               "Taux de dépassement SLA par catégorie", pct=True, color=RED)
    monthly = daily.assign(mois=daily["date"].dt.strftime("%Y-%m"))
    split = monthly.groupby(["mois", "priority"], as_index=False)["tickets"].sum()
    fig = go.Figure()
    for name in PRIORITIES:
        part = split[split["priority"] == name]
        fig.add_bar(x=part["mois"], y=part["tickets"], name=name,
                    marker=dict(color=PRIORITY_COLORS[name], line=dict(color="#fff", width=1)),
                    hovertemplate=name + " — %{x} : %{y:,.0f}<extra></extra>")
    fig.update_layout(barmode="stack")
    fig.update_xaxes(type="category")
    show(fig, "Tickets par mois et priorité initiale",
         split.pivot(index="mois", columns="priority", values="tickets").reset_index())
    st.subheader("Performance par conseiller")
    agents = need("kpi_agent", "").sort_values("tickets", ascending=False)
    view = agents[["libelle", "tickets", "taux_respect_sla", "duree_mediane_h",
                   "satisfaction_moyenne", "taux_reouverture"]].astype(
        {c: float for c in ("taux_respect_sla", "duree_mediane_h", "satisfaction_moyenne", "taux_reouverture")})
    view[["taux_respect_sla", "taux_reouverture"]] *= 100
    st.caption("Toute la période ; les filtres ci-dessus ne s'appliquent pas à ce tableau.")
    st.dataframe(view, use_container_width=True, hide_index=True, column_config={
        "libelle": "Conseiller", "tickets": "Tickets",
        "taux_respect_sla": st.column_config.NumberColumn("Respect SLA", format="%.1f %%"),
        "duree_mediane_h": st.column_config.NumberColumn("Médiane (h)", format="%.1f"),
        "satisfaction_moyenne": st.column_config.NumberColumn("Satisfaction", format="%.2f"),
        "taux_reouverture": st.column_config.NumberColumn("Réouverture", format="%.1f %%")})


def risk() -> None:
    data = need("tickets_a_risque", "Entraîner le modèle puis lancer les prédictions.")
    pending = data[~data["deja_depasse"].fillna(False).astype(bool)]
    threshold = float(data["threshold"].iloc[0])
    row = st.columns(4)
    row[0].metric("Tickets ouverts évalués", integer(len(data)))
    row[1].metric("À risque, encore rattrapables", integer(pending["at_risk"].sum()))
    row[2].metric("Déjà hors délai", integer(len(data) - len(pending)))
    row[3].metric("Seuil d'alerte", percent(threshold), help="Choisi sur la validation (F1 maximal)")
    left, right = st.columns(2)
    with left:
        bins = pd.cut(data["risk_score"], [i / 10 for i in range(11)], include_lowest=True,
                      labels=[f"{i*10}–{i*10+10} %" for i in range(10)])
        counts = bins.value_counts(sort=False).rename_axis("score").reset_index(name="tickets")
        fig = go.Figure(go.Bar(x=counts["score"].astype(str), y=counts["tickets"],
                               marker=dict(color=INDIGO, cornerradius=4),
                               hovertemplate="%{x} : %{y} tickets<extra></extra>"))
        show(fig, "Répartition des scores de risque", counts)
    with right:
        ranked(data.groupby("category", as_index=False)["risk_score"].mean(), "category",
               "risk_score", "Risque moyen des tickets ouverts par catégorie", pct=True)
    st.subheader("Tickets à traiter en priorité")
    only = st.toggle("Seulement les tickets encore dans les délais", value=True)
    view = (pending if only else data).sort_values("risk_score", ascending=False).head(200).copy()
    view["risk_score"] = view["risk_score"].astype(float) * 100
    view["heures_restantes"] = view["heures_restantes"].astype(float)
    st.dataframe(
        view[["ticket_id", "category", "priority", "status", "risk_score", "at_risk",
              "heures_restantes", "created_at", "ingestion_path"]],
        use_container_width=True, hide_index=True, column_config={
            "ticket_id": st.column_config.NumberColumn("Ticket", format="%d"),
            "category": "Catégorie", "priority": "Priorité", "status": "Statut",
            "risk_score": st.column_config.ProgressColumn("Risque", format="%.0f %%", min_value=0, max_value=100),
            "at_risk": "Alerte",
            "heures_restantes": st.column_config.NumberColumn("Heures restantes", format="%.1f"),
            "created_at": st.column_config.DatetimeColumn("Créé le (UTC)", format="DD/MM/YYYY HH:mm"),
            "ingestion_path": "Chemin"})


def model() -> None:
    metrics = need("ml_metrics", "Lancer python -m ml.train.")
    best = metrics[metrics["retenu"]].iloc[0]
    st.success(f"Modèle retenu : **{best.modele}**, choisi sur la validation. Les mesures "
               "ci-dessous portent sur le jeu de test, la période la plus récente.")
    row = st.columns(6)
    for col, (name, key) in zip(row, [("Accuracy", "accuracy"), ("Précision", "precision"),
                                      ("Rappel", "recall"), ("F1", "f1"), ("ROC-AUC", "roc_auc"),
                                      ("PR-AUC", "pr_auc")]):
        col.metric(name, number(best[key], digits=3))
    st.subheader("Comparaison avec les références")
    st.dataframe(metrics[["modele", "seuil", "accuracy", "precision", "recall", "f1", "roc_auc",
                          "pr_auc", "retenu"]].round(4), use_container_width=True, hide_index=True,
                 column_config={"modele": "Modèle", "seuil": "Seuil", "accuracy": "Accuracy",
                                "precision": "Précision", "recall": "Rappel", "f1": "F1",
                                "roc_auc": "ROC-AUC", "pr_auc": "PR-AUC", "retenu": "Retenu"})
    left, right = st.columns(2)
    with left:
        matrices = need("ml_confusion", "")
        name = st.selectbox("Modèle", matrices["modele"], index=int(
            matrices.reset_index(drop=True).index[matrices["modele"] == best.modele][0]))
        m = matrices[matrices["modele"] == name].iloc[0]
        z = [[m.vrais_negatifs, m.faux_positifs], [m.faux_negatifs, m.vrais_positifs]]
        fig = go.Figure(go.Heatmap(
            z=z, x=["Prédit : respecté", "Prédit : dépassé"], y=["Réel : respecté", "Réel : dépassé"],
            text=[[integer(v) for v in line_] for line_ in z], texttemplate="%{text}",
            colorscale=[[0, "#f2f1ff"], [1, "#5148e8"]], showscale=False, xgap=2, ygap=2,
            hovertemplate="%{y}, %{x} : %{text}<extra></extra>"))
        fig.update_yaxes(autorange="reversed")
        show(fig, "Matrice de confusion (test)", pd.DataFrame([m]))
    with right:
        weights = need("ml_importance", "").head(12)
        weights["poids_abs"] = weights["poids"].abs()
        data = weights.sort_values("poids_abs")
        fig = go.Figure(go.Bar(x=data["poids"], y=data["variable"], orientation="h",
                               marker=dict(color=INDIGO, cornerradius=4),
                               hovertemplate="%{y} : %{x:.3f}<extra></extra>"))
        show(fig, "Variables les plus influentes", weights[["variable", "poids"]], height=400)
    st.caption("Jeux de données (découpage temporel)")
    sets = need("ml_datasets", "")
    sets["taux_depassement"] = sets["taux_depassement"].astype(float) * 100
    sets["jeu"] = sets["jeu"].map({"train": "1. Entraînement", "validation": "2. Validation",
                                   "test": "3. Test"})
    st.dataframe(sets.sort_values("jeu"), use_container_width=True, hide_index=True, column_config={
        "jeu": "Jeu", "lignes": "Tickets",
        "taux_depassement": st.column_config.NumberColumn("Dépassements", format="%.1f %%")})


def quality() -> None:
    last = read("""SELECT DISTINCT ON (source, table_name, expectation) source, table_name, expectation,
                   column_name, success, evaluated, unexpected, unexpected_percent, run_at
                   FROM monitoring.quality_results ORDER BY source, table_name, expectation, run_at DESC""")
    if last.empty:
        st.info("Aucun contrôle exécuté pour le moment.")
        return
    counts = serving("data_quality")
    if counts is not None and not counts.empty:
        c = counts.iloc[0]
        row = st.columns(4)
        row[0].metric("Lignes Bronze reçues", integer(c.lignes_bronze))
        row[1].metric("Lignes valides dans Silver", integer(c.lignes_silver))
        row[2].metric("Lignes en quarantaine", integer(c.lignes_quarantaine))
        row[3].metric("Doublons et versions remplacées", integer(c.lignes_dedoublonnees))
    reasons = serving("quarantine_reasons")
    if reasons is not None and not reasons.empty:
        ranked(reasons, "motif", "lignes", "Motifs de mise en quarantaine", color=RED)
    st.subheader("Derniers résultats Great Expectations")
    source = st.radio("Chemin", sorted(last["source"].unique()), horizontal=True)
    view = last[last["source"] == source].drop(columns="source")
    view["success"] = view["success"].map({True: "✅ conforme", False: "⚠️ écarts"})
    st.dataframe(view, use_container_width=True, hide_index=True, column_config={
        "table_name": "Table", "expectation": "Règle", "column_name": "Colonne", "success": "Résultat",
        "evaluated": "Lignes", "unexpected": "Écarts",
        "unexpected_percent": st.column_config.NumberColumn("Écarts (%)", format="%.3f"),
        "run_at": st.column_config.DatetimeColumn("Exécuté le (UTC)", format="DD/MM/YYYY HH:mm:ss")})


PAGES = {"Vue d'ensemble": overview, "Analyse des tickets": tickets, "Risque SLA": risk,
         "Performance du modèle": model, "Qualité des données": quality}
with st.sidebar:
    st.markdown("## SupportAI Analytics")
    st.caption("Pilotage intelligent du service client")
    page = st.radio("Navigation", list(PAGES), label_visibility="collapsed")
    live = st.toggle("Actualisation automatique (15 s)", value=False)
    st.caption("Données synthétiques. SLA de simulation : Élevée 8 h, Normale 24 h, Basse 48 h.")

st.title("SupportAI Analytics")
st.caption("Pilotage intelligent du service client")
st.header(page)


@st.fragment(run_every=15 if live else None)
def body() -> None:
    PAGES[page]()


body()
