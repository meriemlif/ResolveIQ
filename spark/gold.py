"""Silver → Gold en Spark SQL : schéma en étoile, réconciliation, variables ML, cube, KPI.

Silver contient déjà la fusion des deux chemins (une ligne par ticket, dernière version) ;
Gold la matérialise et mesure la contribution de chaque chemin.
"""
import time

from pyspark.sql import DataFrame, SparkSession

from spark.common import conf, connect, exists, table
from spark.insights import TABLES as INSIGHTS, insights


def register(spark: SparkSession) -> None:
    for name in ("tickets", "ticket_events", "feedbacks"):
        spark.read.format("delta").load(table("silver", name)).createOrReplaceTempView(f"s_{name}")
    rows = list(conf()["sla_hours"].items())
    spark.createDataFrame(rows, "priority string, sla_hours int").createOrReplaceTempView("sla")


def save(df: DataFrame, name: str) -> DataFrame:
    path, started = table("gold", name), time.monotonic()
    (df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(path))
    saved = df.sparkSession.read.format("delta").load(path)
    saved.createOrReplaceTempView(name)
    print(f"  gold/{name} : {time.monotonic() - started:.1f} s", flush=True)
    return saved


def paths_seen(spark: SparkSession) -> None:
    """Identifiants vus par chaque chemin dans Bronze : base de la réconciliation."""
    sources = [("batch", table("bronze", "tickets_batch"), "try_cast(id AS bigint)", "true"),
               ("streaming", table("bronze", "cdc"),
                "try_cast(get_json_object(value, '$.after.id') AS bigint)",
                "topic LIKE '%.tickets'")]
    queries = [f"SELECT DISTINCT {key} AS ticket_id, '{label}' AS path FROM delta.`{path}` "
               f"WHERE {where} AND {key} IS NOT NULL"
               for label, path, key, where in sources if exists(spark, path)]
    spark.sql(f"""
        SELECT ticket_id, concat_ws('+', sort_array(collect_set(path))) AS ingestion_path
        FROM ({' UNION ALL '.join(queries)}) GROUP BY ticket_id
    """).createOrReplaceTempView("paths_seen")


def ticket_facts(spark: SparkSession) -> None:
    paths_seen(spark)
    # Grain : un ticket. Le SLA court de la création à la PREMIÈRE résolution et
    # s'évalue sur la priorité INITIALE, connue à la création.
    save(spark.sql("""
        WITH ev AS (
            SELECT ticket_id,
                   min(CASE WHEN action = 'réponse envoyée (résolu)' THEN created_at END) AS first_resolved_at,
                   min(CASE WHEN action = 'pris en charge' THEN created_at END) AS first_taken_at,
                   min_by(split(detail, ' → ')[0], created_at)
                       FILTER (WHERE action = 'priorité modifiée') AS old_priority,
                   count_if(action = 'rouvert par le client') AS reopen_count
            FROM s_ticket_events GROUP BY ticket_id),
        fb AS (SELECT ticket_id, max_by(rating, created_at) AS rating
               FROM s_feedbacks GROUP BY ticket_id),
        base AS (
            SELECT t.*, coalesce(ev.old_priority, t.priority) AS initial_priority,
                   coalesce(ev.first_resolved_at, t.resolved_at) AS first_resolved_at,
                   ev.first_taken_at, coalesce(ev.reopen_count, 0) AS reopen_count, fb.rating
            FROM s_tickets t LEFT JOIN ev ON ev.ticket_id = t.id LEFT JOIN fb ON fb.ticket_id = t.id),
        due AS (
            SELECT b.*, s.sla_hours, b.created_at + make_interval(0, 0, 0, 0, s.sla_hours) AS sla_due_at
            FROM base b JOIN sla s ON s.priority = b.initial_priority)
        SELECT d.id AS ticket_id, cast(date_format(d.created_at, 'yyyyMMdd') AS int) AS date_key,
               d.category, d.initial_priority, d.priority AS current_priority, d.status, d.channel,
               coalesce(d.resolved_by_id, d.agent_id) AS agent_id, d.client_key,
               d.description_length, d.description_missing, d.created_at, d.first_taken_at,
               d.first_resolved_at, d.resolved_at, d.updated_at, d.sla_hours, d.sla_due_at,
               (unix_timestamp(d.first_resolved_at) - unix_timestamp(d.created_at)) / 3600.0
                   AS resolution_hours,
               d.status IN ('Ouvert', 'En cours') AS is_open,
               d.reopen_count, d.rating,
               -- Verdict : connu si le ticket est résolu ou si son échéance est passée ; sinon NULL.
               CASE WHEN d.first_resolved_at IS NOT NULL
                         THEN cast(d.first_resolved_at > d.sla_due_at AS int)
                    WHEN d.sla_due_at <= current_timestamp() THEN 1 END AS sla_breached,
               coalesce(p.ingestion_path, 'inconnu') AS ingestion_path,
               d._source AS last_source
        FROM due d LEFT JOIN paths_seen p ON p.ticket_id = d.id
    """), "fact_tickets")


def event_facts(spark: SparkSession) -> None:
    # Grain : un événement de ticket.
    save(spark.sql("""
        SELECT id AS event_id, ticket_id, cast(date_format(created_at, 'yyyyMMdd') AS int) AS date_key,
               action, created_at, _source AS source FROM s_ticket_events
    """), "fact_ticket_events")


def dimensions(spark: SparkSession) -> None:
    save(spark.sql("""
        SELECT cast(date_format(d, 'yyyyMMdd') AS int) AS date_key, d AS date, year(d) AS annee,
               quarter(d) AS trimestre, month(d) AS mois, date_format(d, 'yyyy-MM') AS annee_mois,
               day(d) AS jour, weekday(d) + 1 AS jour_semaine, weekday(d) >= 5 AS est_weekend
        FROM (SELECT explode(sequence(min(to_date(created_at)), current_date())) AS d FROM fact_tickets)
    """), "dim_date")
    c = conf()
    closed = {"Résolu", "Fermé"}
    save(spark.createDataFrame([(v,) for v in c["categories"]], "category string"), "dim_categorie")
    save(spark.createDataFrame([(p, h, i) for i, (p, h) in enumerate(c["sla_hours"].items(), 1)],
                               "priority string, sla_hours int, rang int"), "dim_priorite")
    save(spark.createDataFrame([(s, s in closed) for s in c["statuses"]],
                               "status string, est_termine boolean"), "dim_statut")
    save(spark.sql("""SELECT DISTINCT agent_id, concat('Conseiller ', lpad(agent_id, 2, '0')) AS libelle
                      FROM fact_tickets WHERE agent_id IS NOT NULL"""), "dim_agent")


def features(spark: SparkSession) -> None:
    """Variables disponibles À LA CRÉATION.

    La charge et l'historique sont arrêtés au DÉBUT de l'heure de création : ils ne
    contiennent que des faits strictement antérieurs au ticket, donc aucune fuite.
    """
    spark.sql("""
        WITH bounds AS (
            SELECT date_trunc('HOUR', min(created_at)) AS lo, date_trunc('HOUR', max(created_at)) AS hi
            FROM fact_tickets),
        hours AS (SELECT explode(sequence(lo, hi, INTERVAL 1 HOUR)) AS h FROM bounds),
        came AS (SELECT date_trunc('HOUR', created_at) AS h, count(*) AS n FROM fact_tickets GROUP BY 1),
        done AS (SELECT date_trunc('HOUR', first_resolved_at) AS h, count(*) AS n,
                        sum(least(resolution_hours / sla_hours, 5)) AS ratio
                 FROM fact_tickets WHERE first_resolved_at IS NOT NULL GROUP BY 1),
        -- Un verdict SLA est connu à la résolution, ou à l'échéance si elle passe avant.
        known AS (SELECT date_trunc('HOUR', least(coalesce(first_resolved_at, sla_due_at), sla_due_at)) AS h,
                         count(*) AS n, sum(sla_breached) AS b
                  FROM fact_tickets WHERE sla_breached IS NOT NULL GROUP BY 1),
        j AS (SELECT hours.h, unix_timestamp(hours.h) AS t, coalesce(came.n, 0) AS came,
                     coalesce(done.n, 0) AS done, coalesce(done.ratio, 0) AS ratio,
                     coalesce(known.n, 0) AS kn, coalesce(known.b, 0) AS kb
              FROM hours LEFT JOIN came ON came.h = hours.h LEFT JOIN done ON done.h = hours.h
                         LEFT JOIN known ON known.h = hours.h)
        SELECT h,
               coalesce(sum(came - done) OVER (ORDER BY t RANGE BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0)
                   AS open_tickets,
               coalesce(sum(came) OVER (ORDER BY t RANGE BETWEEN 86400 PRECEDING AND 1 PRECEDING), 0)
                   AS arrivals_24h,
               coalesce(sum(done) OVER (ORDER BY t RANGE BETWEEN 86400 PRECEDING AND 1 PRECEDING), 0)
                   AS resolved_24h,
               sum(kb) OVER (ORDER BY t RANGE BETWEEN 172800 PRECEDING AND 1 PRECEDING)
                   / nullif(sum(kn) OVER (ORDER BY t RANGE BETWEEN 172800 PRECEDING AND 1 PRECEDING), 0)
                   AS recent_breach_rate,
               -- Part moyenne du délai SLA consommée par les tickets résolus depuis 24 h.
               sum(ratio) OVER (ORDER BY t RANGE BETWEEN 86400 PRECEDING AND 1 PRECEDING)
                   / nullif(sum(done) OVER (ORDER BY t RANGE BETWEEN 86400 PRECEDING AND 1 PRECEDING), 0)
                   AS recent_sla_usage
        FROM j
    """).createOrReplaceTempView("load_by_hour")
    save(spark.sql("""
        SELECT f.ticket_id, f.created_at, f.sla_due_at, f.category, f.initial_priority, f.channel,
               hour(f.created_at) AS hour, weekday(f.created_at) + 1 AS weekday,
               cast(weekday(f.created_at) >= 5 AS int) AS is_weekend,
               cast(f.description_length AS double) AS description_length,
               cast(f.description_missing AS int) AS description_missing,
               cast(l.open_tickets AS double) AS open_tickets,
               cast(l.arrivals_24h AS double) AS arrivals_24h,
               cast(l.arrivals_24h - l.resolved_24h AS double) AS net_load_24h,
               coalesce(cast(l.recent_breach_rate AS double), 0.0) AS recent_breach_rate,
               coalesce(cast(l.recent_sla_usage AS double), 1.0) AS recent_sla_usage,
               cast(hour(f.created_at) < 7 OR hour(f.created_at) >= 21 AS int) AS off_hours,
               f.is_open, f.sla_breached,
               -- Apprentissage : échéance passée uniquement, sinon les tickets récents résolus
               -- vite seraient surreprésentés (censure à droite).
               f.sla_due_at <= current_timestamp() AS label_is_final
        FROM fact_tickets f JOIN load_by_hour l ON l.h = date_trunc('HOUR', f.created_at)
    """), "ml_features")


MEASURES = """
    count(*) AS tickets,
    count_if(is_open) AS tickets_ouverts,
    count_if(NOT is_open) AS tickets_resolus,
    count(sla_breached) AS tickets_evalues_sla,
    coalesce(sum(sla_breached), 0) AS depassements_sla,
    sum(sla_breached) / nullif(count(sla_breached), 0) AS taux_depassement_sla,
    1 - sum(sla_breached) / nullif(count(sla_breached), 0) AS taux_respect_sla,
    avg(resolution_hours) AS duree_moyenne_h,
    percentile_approx(resolution_hours, 0.5) AS duree_mediane_h,
    percentile_approx(resolution_hours, 0.9) AS duree_p90_h,
    avg(rating) AS satisfaction_moyenne,
    count(rating) AS evaluations,
    count_if(reopen_count > 0) / nullif(count(first_resolved_at), 0) AS taux_reouverture
"""


def live_indicators(spark: SparkSession) -> None:
    """Indicateurs rafraîchis à chaque passage du flux."""
    save(spark.sql(f"SELECT *, current_timestamp() AS calcule_le FROM (SELECT {MEASURES} FROM fact_tickets)"),
         "kpi_global")
    save(spark.sql("""
        SELECT ingestion_path, count(*) AS tickets, count_if(last_source = 'streaming') AS derniere_version_flux,
               max(updated_at) AS derniere_mise_a_jour, current_timestamp() AS calcule_le
        FROM fact_tickets GROUP BY ingestion_path
    """), "reconciliation")
    # Flux quotidiens : chaque mesure est rattachée au jour où le fait se produit. Le respect du SLA
    # se lit au jour d'ÉCHÉANCE : toutes les échéances passées ont un verdict, donc aucun biais récent.
    tz = conf()["product"]["timezone"]
    save(spark.sql(f"""
        SELECT date, category, priority, sum(c) AS crees, sum(r) AS resolus, sum(e) AS echeances,
               sum(d) AS depassements, current_timestamp() AS calcule_le
        FROM (
            SELECT to_date(from_utc_timestamp(created_at, '{tz}')) AS date, category, initial_priority AS priority,
                   1 AS c, 0 AS r, 0 AS e, 0 AS d FROM fact_tickets
            UNION ALL SELECT to_date(from_utc_timestamp(first_resolved_at, '{tz}')), category, initial_priority, 0, 1, 0, 0
                FROM fact_tickets WHERE first_resolved_at IS NOT NULL
            UNION ALL SELECT to_date(from_utc_timestamp(sla_due_at, '{tz}')), category, initial_priority, 0, 0, 1, sla_breached
                FROM fact_tickets WHERE sla_due_at <= current_timestamp())
        GROUP BY date, category, priority
    """), "kpi_flux_jour")


def aggregates(spark: SparkSession) -> None:
    live_indicators(spark)
    # Cube : toutes les combinaisons mois × catégorie × priorité, sous-totaux compris.
    save(spark.sql(f"""
        SELECT grouping_id(d.annee_mois, f.category, f.initial_priority) AS niveau,
               coalesce(d.annee_mois, 'Tous') AS annee_mois, coalesce(f.category, 'Toutes') AS category,
               coalesce(f.initial_priority, 'Toutes') AS priority, {MEASURES}
        FROM fact_tickets f JOIN dim_date d ON d.date_key = f.date_key
        GROUP BY CUBE (d.annee_mois, f.category, f.initial_priority)
    """), "cube_tickets")
    # Hiérarchie temporelle année > mois > jour.
    save(spark.sql(f"""
        SELECT grouping_id(d.annee, d.annee_mois, d.date) AS niveau, d.annee, d.annee_mois, d.date,
               {MEASURES}
        FROM fact_tickets f JOIN dim_date d ON d.date_key = f.date_key
        GROUP BY ROLLUP (d.annee, d.annee_mois, d.date)
    """), "rollup_temps")
    save(spark.sql(f"""
        SELECT d.date, f.category, f.initial_priority AS priority, {MEASURES}
        FROM fact_tickets f JOIN dim_date d ON d.date_key = f.date_key
        GROUP BY d.date, f.category, f.initial_priority
    """), "kpi_daily")
    save(spark.sql(f"""
        SELECT a.agent_id, a.libelle, {MEASURES}
        FROM fact_tickets f JOIN dim_agent a ON a.agent_id = f.agent_id GROUP BY a.agent_id, a.libelle
    """), "kpi_agent")
    insights(spark, save)


def quality_summary(spark: SparkSession) -> None:
    """Bilan Bronze → Silver, compté dans les tables elles-mêmes."""
    def count(layer: str, name: str, where: str = "true") -> int:
        path = table(layer, name)
        return (spark.read.format("delta").load(path).filter(where).count()
                if exists(spark, path) else 0)

    names = ("tickets", "ticket_events", "feedbacks")
    bronze = sum(count("bronze", f"{n}_batch") for n in names) + count("bronze", "cdc", "value IS NOT NULL")
    silver = sum(count("silver", n) for n in names)
    quarantine = count("silver", "quarantine")
    save(spark.createDataFrame(
        [(bronze, silver, quarantine, bronze - silver - quarantine)],
        "lignes_bronze long, lignes_silver long, lignes_quarantaine long, lignes_dedoublonnees long"),
        "data_quality")
    if quarantine:
        rejected = spark.read.format("delta").load(table("silver", "quarantine"))
        rejected.createOrReplaceTempView("quarantine")
        save(spark.sql("""SELECT concat(table_name, ' : ', motif) AS motif, count(*) AS lignes
                          FROM (SELECT table_name, explode(_reasons) AS motif FROM quarantine)
                          GROUP BY 1"""), "quarantine_reasons")
        publish(spark, ["quarantine_reasons"])


SERVED = ["kpi_global", "kpi_daily", "kpi_agent", "cube_tickets", "rollup_temps", "reconciliation",
          "kpi_flux_jour", "data_quality", *INSIGHTS]


def publish(spark: SparkSession, names: list[str]) -> None:
    """Copie les petites tables Gold vers PostgreSQL (schéma serving), de façon atomique."""
    import os

    for name in names:
        (spark.read.format("delta").load(table("gold", name)).write.format("jdbc")
         .option("url", f"jdbc:postgresql://{os.environ.get('PGHOST', 'postgres')}:5432/analytics")
         .option("driver", "org.postgresql.Driver").option("user", "analytics")
         .option("password", os.environ["ANALYTICS_PASSWORD"])
         .option("dbtable", f"serving.{name}__new").mode("overwrite").save())
        with connect() as cnx, cnx.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS serving.{name}")
            cur.execute(f"ALTER TABLE serving.{name}__new RENAME TO {name}")


def build_tables(spark: SparkSession) -> int:
    register(spark)
    ticket_facts(spark)
    event_facts(spark)
    dimensions(spark)
    features(spark)
    return spark.table("fact_tickets").count()


def build_cube(spark: SparkSession) -> int:
    for name in ("fact_tickets", "dim_date", "dim_agent"):
        spark.read.format("delta").load(table("gold", name)).createOrReplaceTempView(name)
    aggregates(spark)
    quality_summary(spark)
    publish(spark, SERVED)
    return spark.table("cube_tickets").count()


def build_live(spark: SparkSession) -> int:
    """Passage rapide du flux : mêmes fonctions que le calcul complet, sans cube ni dimensions."""
    register(spark)
    ticket_facts(spark)
    features(spark)
    live_indicators(spark)
    publish(spark, ["kpi_global", "reconciliation", "kpi_flux_jour"])
    return spark.table("fact_tickets").count()


def build(spark: SparkSession) -> int:
    count = build_tables(spark)
    build_cube(spark)
    return count
