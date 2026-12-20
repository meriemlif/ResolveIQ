"""Tables d'analyse des écrans ResolveIQ. Uniquement des effectifs additifs au grain le plus fin, ou
des mesures calculées d'un bloc : l'API n'additionne jamais une moyenne ni une médiane.
"""
from pyspark.sql import SparkSession

from spark.common import conf

TABLES = ["analyse_horaire", "analyse_statuts", "analyse_satisfaction", "equipes", "equipes_charge"]
WINDOWS = {"90 jours": "created_at >= current_timestamp() - INTERVAL 90 DAYS", "Historique": "true"}


def insights(spark: SparkSession, save) -> None:
    tz = conf()["product"]["timezone"]
    save(spark.sql(f"""
        SELECT date_format(t, 'yyyy-MM') AS annee_mois, category, priority, weekday(t) + 1 AS jour_semaine,
               hour(t) AS heure, count(*) AS tickets, count(sla_breached) AS evalues,
               coalesce(sum(sla_breached), 0) AS depassements
        FROM (SELECT from_utc_timestamp(created_at, '{tz}') AS t, category, initial_priority AS priority,
                     sla_breached FROM fact_tickets)
        GROUP BY 1, 2, 3, 4, 5"""), "analyse_horaire")
    save(spark.sql("""
        SELECT d.annee_mois, f.category, f.initial_priority AS priority, f.status, count(*) AS tickets
        FROM fact_tickets f JOIN dim_date d ON d.date_key = f.date_key GROUP BY 1, 2, 3, 4"""),
        "analyse_statuts")
    # Population : tickets ayant reçu une première réponse ; `note` est vide si le client n'a pas répondu.
    save(spark.sql("""
        SELECT d.annee_mois, f.category, f.sla_breached AS depasse, f.reopen_count > 0 AS rouvert,
               CASE WHEN resolution_hours < 4 THEN '1. Moins de 4 h' WHEN resolution_hours < 12 THEN '2. 4 à 12 h'
                    WHEN resolution_hours < 24 THEN '3. 12 à 24 h' WHEN resolution_hours < 48 THEN '4. 24 à 48 h'
                    ELSE '5. Plus de 48 h' END AS delai,
               cast(f.rating AS int) AS note, count(*) AS tickets
        FROM fact_tickets f JOIN dim_date d ON d.date_key = f.date_key
        WHERE f.first_resolved_at IS NOT NULL GROUP BY 1, 2, 3, 4, 5, 6"""), "analyse_satisfaction")
    teams(spark, save)


def teams(spark: SparkSession, save) -> None:
    """Mesures par conseiller, avec le taux de dépassement ATTENDU pour des dossiers comparables.

    Attendu : pour chaque ticket, taux moyen de toute l'équipe sur la même semaine, la même priorité et
    la même catégorie. On compare donc à charge et à difficulté observables égales. L'écart n'est
    signalé qu'au-delà de l'aléa (3 erreurs-types, car une quarantaine de conseillers sont comparés).
    """
    parts = []
    for name, where in WINDOWS.items():
        parts.append(f"""
            SELECT '{name}' AS fenetre, agent_id, count(*) AS tickets, count_if(is_open) AS ouverts,
                   count(sla_breached) AS evalues, coalesce(sum(sla_breached), 0) AS depassements,
                   sum(CASE WHEN sla_breached IS NOT NULL THEN attendu END) AS depassements_attendus,
                   sqrt(sum(CASE WHEN sla_breached IS NOT NULL THEN attendu * (1 - attendu) END)) AS alea,
                   percentile_approx((unix_timestamp(first_taken_at) - unix_timestamp(created_at)) / 3600.0, 0.5)
                       AS prise_en_charge_h,
                   percentile_approx(resolution_hours, 0.5) AS resolution_h,
                   avg(rating) AS note, count(rating) AS notes,
                   count_if(reopen_count > 0) AS rouverts, count(first_resolved_at) AS resolus,
                   avg(cast(initial_priority = 'Élevée' AS double)) AS part_elevee
            FROM (SELECT *, avg(sla_breached) OVER (PARTITION BY date_trunc('WEEK', created_at),
                                                    initial_priority, category) AS attendu
                  FROM fact_tickets WHERE agent_id IS NOT NULL AND {where})
            GROUP BY agent_id""")
    save(spark.sql(" UNION ALL ".join(parts)), "equipes")
    save(spark.sql("""
        SELECT agent_id, category, initial_priority AS priority, count(*) AS tickets, count_if(is_open) AS ouverts
        FROM fact_tickets WHERE agent_id IS NOT NULL AND created_at >= current_timestamp() - INTERVAL 90 DAYS
        GROUP BY 1, 2, 3"""), "equipes_charge")
