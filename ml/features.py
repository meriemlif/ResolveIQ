"""Variables et pipelines MLlib du risque SLA. Toutes sont connues à la création du ticket."""
from pyspark.ml import Pipeline
from pyspark.ml.feature import (OneHotEncoder, SQLTransformer, StandardScaler, StringIndexer,
                                VectorAssembler)

CATEGORICAL = ["category", "initial_priority", "channel"]
CYCLIC = ["hour", "weekday"]
# Jeu d'origine (version 1), conservé pour comparer avant et après.
INITIAL = ["is_weekend", "description_missing", "log_description", "open_tickets", "arrivals_24h",
           "net_load_24h", "recent_breach_rate"]
BASE = INITIAL + ["recent_sla_usage", "off_hours"]
# Une même surcharge pèse différemment sur un délai de 8 h et de 48 h : d'où les croisements.
CROSSED = ["open_tickets", "recent_breach_rate", "recent_sla_usage", "off_hours"]
SUFFIX = {"basse": "Basse", "normale": "Normale", "elevee": "Élevée"}
ENRICHED = INITIAL + ["recent_sla_usage"] + [f"{c}__{s}" for c in CROSSED for s in SUFFIX]


def pipeline(classifier, numeric: list[str]) -> Pipeline:
    crossed = "".join(
        f", {c} * cast(initial_priority = '{p}' AS int) AS {c}__{s}"
        for c in CROSSED for s, p in SUFFIX.items()) if numeric is ENRICHED else ""
    return Pipeline(stages=[
        SQLTransformer(statement="SELECT *, log1p(description_length) AS log_description"
                                 f"{crossed} FROM __THIS__"),
        StringIndexer(inputCols=CATEGORICAL, outputCols=[f"{c}_idx" for c in CATEGORICAL],
                      handleInvalid="keep"),
        OneHotEncoder(inputCols=[f"{c}_idx" for c in CATEGORICAL] + CYCLIC,
                      outputCols=[f"{c}_vec" for c in CATEGORICAL + CYCLIC], handleInvalid="keep"),
        VectorAssembler(inputCols=numeric, outputCol="numeric_raw"),
        StandardScaler(inputCol="numeric_raw", outputCol="numeric_vec", withMean=True),
        VectorAssembler(inputCols=[f"{c}_vec" for c in CATEGORICAL + CYCLIC] + ["numeric_vec"],
                        outputCol="features"),
        classifier,
    ])


def feature_names(model, sample, numeric: list[str]) -> list[str]:
    """Nom de chaque position du vecteur assemblé, lu dans les métadonnées du pipeline ajusté."""
    attrs = model.transform(sample.limit(1)).schema["features"].metadata["ml_attr"]["attrs"]
    names = {a["idx"]: a["name"] for group in attrs.values() for a in group}
    label = {f"numeric_vec_{i}": n for i, n in enumerate(numeric)}
    return [label.get(names[i], names[i]) for i in range(len(names))]
