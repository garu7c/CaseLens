import argparse
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
COLUMNS = [
    "ticket_id", "fecha_apertura", "estado", "categoria", "prioridad",
    "analista", "fecha_resolucion", "sla_horas", "fecha_corte",
]
INCIDENT_COLUMNS = ["fila_datos", "ticket_id", "campo", "incidencia", "valor_original"]
SLA_HOURS = {"Alta": 8, "Media": 24, "Baja": 72}
WORKDAY_START = 8 * 3600
WORKDAY_END = 17 * 3600
CATALOGS = {
    "estado": ("Abierto", "Cerrado"),
    "categoria": ("Accesos", "Aplicaciones", "Conectividad", "Equipos"),
    "prioridad": SLA_HOURS,
}


def text_key(values: pd.Series) -> pd.Series:
    return (values.str.normalize("NFKD")
            .str.replace(r"[\u0300-\u036f]", "", regex=True)
            .str.strip().str.casefold())


def parse_dates(values: pd.Series) -> pd.Series:
    values = values.str.strip().str.replace("T", " ", regex=False)
    result = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    for pattern, date_format in (
        (r"\d{4}-\d{2}-\d{2}", "%Y-%m-%d"),
        (r"\d{1,2}/\d{1,2}/\d{4}", "%d/%m/%Y"),
    ):
        for suffix, time_format in (
            ("", ""), (r" \d{2}:\d{2}", " %H:%M"),
            (r" \d{2}:\d{2}:\d{2}", " %H:%M:%S"),
        ):
            matches = values.str.fullmatch(pattern + suffix)
            result.loc[matches] = pd.to_datetime(
                values.loc[matches], format=date_format + time_format, errors="coerce"
            )
    return result


def business_seconds_at(values: pd.Series) -> np.ndarray:
    """Cuenta segundos hábiles acumulados desde una fecha de referencia."""
    timestamps = values.to_numpy(dtype="datetime64[s]")
    days = timestamps.astype("datetime64[D]")
    seconds_of_day = (timestamps - days).astype("int64")
    workday_length = WORKDAY_END - WORKDAY_START
    complete_days = np.busday_count("1970-01-01", days)
    partial_day = np.clip(seconds_of_day - WORKDAY_START, 0, workday_length)
    return complete_days * workday_length + partial_day * np.is_busday(days)


def prepare_tickets(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    missing = set(COLUMNS).difference(raw.columns, {"sla_horas"})
    if missing:
        raise ValueError(f"Faltan columnas obligatorias: {', '.join(sorted(missing))}")

    raw = raw.reindex(columns=COLUMNS).reset_index(drop=True).astype("string").fillna("")
    clean = raw.apply(lambda column: column.str.strip())
    clean["ticket_id"] = clean["ticket_id"].str.upper()
    excluded = pd.Series(False, index=raw.index)
    insufficient = pd.Series(False, index=raw.index)
    incidents = []

    def report(mask: pd.Series, field: str, issue: str) -> None:
        for index in raw.index[mask]:
            incidents.append((index + 1, clean.at[index, "ticket_id"], field,
                              issue, raw.at[index, field]))

    missing_id = clean["ticket_id"].eq("")
    report(missing_id, "ticket_id", "id_ausente")
    excluded |= missing_id
    for field, canonical in CATALOGS.items():
        lookup = {value.casefold(): value for value in canonical}
        clean[field] = text_key(clean[field]).map(lookup)
        report(clean[field].isna(), field, "valor_fuera_de_catalogo")
    excluded |= clean["categoria"].isna()
    insufficient |= clean["estado"].isna() | clean["prioridad"].isna()

    for field in ("fecha_apertura", "fecha_resolucion", "fecha_corte"):
        supplied = clean[field].ne("")
        clean[field] = parse_dates(clean[field])
        report(supplied & clean[field].isna(), field, "fecha_invalida")
        if field != "fecha_resolucion":
            report(~supplied, field, "fecha_ausente")

    resolution_supplied = raw["fecha_resolucion"].str.strip().ne("")
    closed = clean["estado"].eq("Cerrado")
    opened = clean["estado"].eq("Abierto")
    report(closed & ~resolution_supplied, "fecha_resolucion", "cierre_sin_resolucion")
    report(opened & resolution_supplied, "fecha_resolucion", "abierto_con_resolucion")
    report(clean["fecha_apertura"].gt(clean["fecha_corte"]), "fecha_apertura",
           "apertura_posterior_al_corte")
    report(clean["fecha_resolucion"].lt(clean["fecha_apertura"]), "fecha_resolucion",
           "resolucion_anterior_a_apertura")
    report(clean["fecha_resolucion"].gt(clean["fecha_corte"]), "fecha_resolucion",
           "resolucion_posterior_al_corte")

    end = clean["fecha_resolucion"].where(closed, clean["fecha_corte"])
    insufficient |= (
        clean["fecha_apertura"].isna() | end.isna()
        | (opened & resolution_supplied)
        | end.lt(clean["fecha_apertura"])
        | end.gt(clean["fecha_corte"])
    )
    supplied_sla = clean["sla_horas"].ne("")
    source_sla = pd.to_numeric(clean["sla_horas"], errors="coerce")
    clean["sla_horas"] = clean["prioridad"].map(SLA_HOURS).astype("Int64")
    mismatch = ~source_sla.eq(clean["sla_horas"]).fillna(False)
    report(supplied_sla & clean["sla_horas"].notna() & mismatch,
           "sla_horas", "sla_distinto_de_prioridad")

    clean["estado_sla"] = pd.Series("no_evaluable", index=clean.index, dtype="string")
    evaluable = ~excluded & ~insufficient
    elapsed_seconds = (
        business_seconds_at(end.loc[evaluable])
        - business_seconds_at(clean.loc[evaluable, "fecha_apertura"])
    )
    on_time = pd.Series(False, index=clean.index)
    on_time.loc[evaluable] = elapsed_seconds <= clean.loc[evaluable, "sla_horas"] * 3600
    clean.loc[evaluable & opened & ~on_time, "estado_sla"] = "abierto_vencido"
    clean.loc[evaluable & opened & on_time, "estado_sla"] = "abierto_dentro_del_plazo"
    clean.loc[evaluable & closed & ~on_time, "estado_sla"] = "resuelto_fuera_de_plazo"
    clean.loc[evaluable & closed & on_time, "estado_sla"] = "cumplido"

    evaluable_ids = clean.loc[evaluable, "ticket_id"]
    incomplete_duplicate = ~excluded & insufficient & clean["ticket_id"].isin(evaluable_ids)
    report(incomplete_duplicate, "ticket_id", "duplicado_no_evaluable")
    excluded |= incomplete_duplicate

    candidates = clean.loc[~excluded]
    unique = candidates.drop_duplicates()
    conflict_ids = unique.loc[unique["ticket_id"].duplicated(), "ticket_id"]
    conflicts = ~excluded & clean["ticket_id"].isin(conflict_ids)
    report(conflicts, "ticket_id", "duplicado_en_conflicto")
    duplicates = ~excluded & ~conflicts & clean.index.isin(candidates.index[candidates.duplicated()])
    report(duplicates, "ticket_id", "duplicado_identico")

    log = pd.DataFrame(incidents, columns=INCIDENT_COLUMNS).sort_values(
        "fila_datos", kind="stable", ignore_index=True
    )
    return clean.loc[~(excluded | conflicts | duplicates)].reset_index(drop=True), log


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/raw/tickets_raw.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "data/processed/tickets.csv")
    parser.add_argument("--incidents", type=Path, default=ROOT / "data/processed/incidencias.csv")
    args = parser.parse_args()
    if len({path.resolve() for path in (args.input, args.output, args.incidents)}) != 3:
        parser.error("La entrada, la salida y el registro deben tener rutas distintas.")

    try:
        raw = pd.read_csv(args.input, dtype="string", keep_default_na=False)
        clean, incidents = prepare_tickets(raw)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.incidents.parent.mkdir(parents=True, exist_ok=True)
    clean.to_csv(args.output, index=False, date_format="%Y-%m-%d %H:%M:%S")
    incidents.to_csv(args.incidents, index=False)
    print(f"{len(clean)} tickets válidos y {len(incidents)} incidencias registradas.")


if __name__ == "__main__":
    main()
