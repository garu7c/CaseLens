import argparse
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
COLUMNS = [
    "ticket_id", "fecha_apertura", "estado", "categoria", "prioridad",
    "analista", "fecha_resolucion", "sla_horas", "fecha_corte",
]
INCIDENT_COLUMNS = ["fila_datos", "ticket_id", "campo", "incidencia", "valor_original"]
CATALOGS = {
    "estado": ("Abierto", "Cerrado"),
    "categoria": ("Accesos", "Aplicaciones", "Conectividad", "Equipos"),
    "prioridad": ("Alta", "Media", "Baja"),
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


def prepare_tickets(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    missing = set(COLUMNS).difference(raw.columns)
    if missing:
        raise ValueError(f"Faltan columnas obligatorias: {', '.join(sorted(missing))}")

    raw = raw[COLUMNS].reset_index(drop=True).astype("string").fillna("")
    clean = raw.apply(lambda column: column.str.strip())
    clean["ticket_id"] = clean["ticket_id"].str.upper()
    invalid = pd.Series(False, index=raw.index)
    incidents = []

    def report(mask: pd.Series, field: str, issue: str) -> None:
        invalid.loc[mask] = True
        for index in raw.index[mask]:
            incidents.append((index + 1, clean.at[index, "ticket_id"], field,
                              issue, raw.at[index, field]))

    report(clean["ticket_id"].eq(""), "ticket_id", "id_ausente")
    for field, canonical in CATALOGS.items():
        lookup = {value.casefold(): value for value in canonical}
        clean[field] = text_key(clean[field]).map(lookup)
        report(clean[field].isna(), field, "valor_fuera_de_catalogo")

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

    clean["sla_horas"] = pd.to_numeric(clean["sla_horas"], errors="coerce")
    valid_sla = clean["sla_horas"].gt(0) & clean["sla_horas"].lt(float("inf"))
    report(~valid_sla.fillna(False), "sla_horas", "sla_invalido")

    valid = clean.loc[~invalid]
    unique = valid.drop_duplicates()
    conflict_ids = unique.loc[unique["ticket_id"].duplicated(), "ticket_id"]
    conflicts = ~invalid & clean["ticket_id"].isin(conflict_ids)
    report(conflicts, "ticket_id", "duplicado_en_conflicto")
    duplicates = valid.index[valid.duplicated()]
    report(~invalid & clean.index.isin(duplicates), "ticket_id", "duplicado_identico")

    log = pd.DataFrame(incidents, columns=INCIDENT_COLUMNS).sort_values(
        "fila_datos", kind="stable", ignore_index=True
    )
    return clean.loc[~invalid].reset_index(drop=True), log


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
