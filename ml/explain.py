"""Publie de quoi expliquer exactement chaque score : paramètres du pipeline actif et variables lues.

    python -m ml.explain        (aucun réentraînement ; le modèle actif n'est pas modifié)
"""
import json

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

from decision.explain import explain
from ml.features import CATEGORICAL, CYCLIC, SUFFIX

INPUTS = ["category", "initial_priority", "channel", "hour", "weekday", "is_weekend",
          "description_length", "description_missing", "open_tickets", "arrivals_24h",
          "net_load_24h", "recent_breach_rate", "recent_sla_usage", "off_hours"]


def describe(model: PipelineModel, train) -> dict:
    """Ramène les coefficients standardisés à l'échelle d'origine, variable par variable."""
    _, indexer, encoder, assembler, scaler, _, classifier = model.stages
    weights, intercept = classifier.coefficients.toArray(), float(classifier.intercept)
    labels = dict(zip(CATEGORICAL, [list(x) for x in indexer.labelsArray]))
    count, offset, categories = train.count(), 0, {}
    # Avec handleInvalid=keep et dropLast, une position existe par valeur de 0 à taille - 1.
    for column, size in zip(CATEGORICAL + CYCLIC, encoder.categorySizes):
        values = labels.get(column, [str(i) for i in range(size)])
        poids = {v: float(weights[offset + i]) for i, v in enumerate(values) if i < size}
        seen = {str(r[column]): r["count"] for r in train.groupBy(column).count().collect()}
        categories[column] = {"poids": poids,
                              "reference": sum(poids.get(v, 0.0) * n for v, n in seen.items()) / count}
        offset += size
    raw = [float(w) / float(s) if s else 0.0
           for w, s in zip(weights[offset:], scaler.std)]
    means = [float(m) for m in scaler.mean]
    names = assembler.getInputCols()
    if offset + len(names) != len(weights):
        raise ValueError("Les coefficients ne correspondent pas aux variables du pipeline.")
    simple, crossed = {}, {}
    for name, weight, mean in zip(names, raw, means):
        base, _, suffix = name.partition("__")
        if suffix:
            c = crossed.setdefault(base, {"poids": {}, "moyenne": 0.0, "reference": 0.0})
            c["poids"][SUFFIX[suffix]] = weight
            c["moyenne"] += mean            # une seule des trois colonnes est non nulle par ticket
            c["reference"] += weight * mean
        else:
            simple[name] = {"poids": weight, "moyenne": mean}
    # La standardisation retranche déjà la moyenne : l'ordonnée est celle du ticket moyen.
    reference = intercept + sum(c["reference"] for c in categories.values())
    return {"reference": reference, "lignes_apprentissage": count, "categories": categories,
            "numeriques": simple, "croisees": crossed}


def verify(document: dict, model: PipelineModel, sample) -> float:
    """Plus grand écart entre le score de Spark et le score recalculé par les contributions."""
    rows = model.transform(sample).select(
        *INPUTS, vector_to_array("probability")[1].alias("score")).collect()
    return max(abs(explain(document, r.asDict())["risque"] - r["score"]) for r in rows)


def publish_document(spark, model: PipelineModel, meta: dict, train, sample) -> dict:
    from spark.gold import publish, save

    document = describe(model, train)
    gap = verify(document, model, sample)
    if gap > 1e-9:
        raise ValueError(f"Contributions non conformes au modèle : écart {gap:.2e}")
    document.update(version=meta["version"], ecart_maximal=gap, lignes_verifiees=sample.count())
    save(spark.createDataFrame([(json.dumps(document, ensure_ascii=False),)], "document string"),
         "ml_explication")
    publish(spark, ["ml_explication"])
    print(f"Contributions vérifiées : écart maximal {gap:.1e} sur {document['lignes_verifiees']} tickets")
    return document


def recover(spark, model: PipelineModel, version: str) -> tuple[int, int]:
    """Retrouve les variables des scores émis avant qu'on les conserve, par l'historique Delta.

    Des événements arrivés en retard ont pu modifier les variables depuis. On relit donc la version
    de `ml_features` en vigueur lors de chaque prédiction, et on ne garde que les variables qui
    redonnent exactement le score publié.
    """
    from delta.tables import DeltaTable

    from spark.common import table

    path = table("gold", "fact_predictions")
    missing = (spark.read.format("delta").load(path)
               .filter((F.col("model_version") == version) & F.col("features").isNull())
               .join(spark.read.format("delta").load(table("gold", "tickets_ouverts"))
                     .select("ticket_id"), "ticket_id")
               .select("ticket_id", "risk_score", "predicted_at").persist())
    runs = [r["predicted_at"] for r in missing.select("predicted_at").distinct().collect()]
    history = DeltaTable.forPath(spark, table("gold", "ml_features")).history().select(
        "version", "timestamp").collect()
    found = []
    for run in runs:
        before = [h["version"] for h in history if h["timestamp"] <= run]
        if not before:
            continue
        past = (spark.read.format("delta").option("versionAsOf", max(before))
                .load(table("gold", "ml_features"))
                .join(missing.filter(F.col("predicted_at") == F.lit(run)), "ticket_id"))
        found += (model.transform(past)
                  .filter(F.abs(vector_to_array("probability")[1] - F.col("risk_score")) < 1e-9)
                  .select("ticket_id", F.to_json(F.struct(*INPUTS)).alias("features")).collect())
    total = missing.count()
    missing.unpersist()
    if found:
        (DeltaTable.forPath(spark, path).alias("t").merge(
            spark.createDataFrame(found).alias("s"),
            f"t.ticket_id = s.ticket_id AND t.model_version = '{version}' AND t.features IS NULL")
         .whenMatchedUpdate(set={"features": "s.features"}).execute())
    return len(found), total


def main() -> None:
    from datetime import datetime

    from ml.predict import CURRENT, score
    from ml.train import labelled, window
    from spark.common import job_run, lake_lock, session

    with job_run("ml_explain") as job, lake_lock():
        spark = session("ml-explain")
        meta = json.loads((CURRENT / "meta.json").read_text(encoding="utf-8"))
        model = PipelineModel.load(str(CURRENT / "pipeline"))
        data = labelled(spark)
        train = window(data, None, datetime.fromisoformat(meta["test_from"]).timestamp()).persist()
        sample = data.orderBy(F.col("created_at").desc()).limit(5000).persist()
        job["rows"] = publish_document(spark, model, meta, train, sample)["lignes_verifiees"]
        score(spark)
        found, total = recover(spark, model, meta["version"])
        print(f"Variables retrouvées dans l'historique Delta : {found} scores sur {total}")
        if found:
            score(spark)


if __name__ == "__main__":
    main()
