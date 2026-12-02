import argparse
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from faker import Faker


CATEGORIES = ("Accesos", "Aplicaciones", "Conectividad", "Equipos")
SCENARIOS = ("resuelto_a_tiempo", "resuelto_tarde", "abierto_a_tiempo", "abierto_vencido")
SLA_HOURS = {"Alta": 8, "Media": 24, "Baja": 72}
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "raw" / "tickets_raw.csv"


def generate_tickets(count: int, seed: int, cutoff: datetime) -> pd.DataFrame:
    """Devuelve tickets reproducibles con al menos un caso de cada escenario."""
    if count < len(SCENARIOS):
        raise ValueError("Se requieren al menos cuatro tickets.")

    rng = np.random.default_rng(seed)
    fake = Faker("es_ES")
    fake.seed_instance(seed)
    analysts = [fake.unique.name() for _ in range(6)]
    scenarios = [*SCENARIOS, *rng.choice(SCENARIOS, size=count - len(SCENARIOS))]
    rng.shuffle(scenarios)
    tickets = []

    for number, scenario in enumerate(scenarios, start=1):
        priority = rng.choice(list(SLA_HOURS))
        sla_minutes = SLA_HOURS[priority] * 60
        resolution = None

        if scenario == "abierto_a_tiempo":
            age = int(rng.integers(1, sla_minutes + 1))
        elif scenario == "abierto_vencido":
            age = int(rng.integers(sla_minutes + 1, 90 * 24 * 60))
        else:
            if scenario == "resuelto_a_tiempo":
                duration = int(rng.integers(1, sla_minutes + 1))
            else:
                duration = int(rng.integers(sla_minutes + 1, 2 * sla_minutes + 1))
            age = int(rng.integers(duration, 90 * 24 * 60))
            resolution = cutoff - timedelta(minutes=age - duration)

        tickets.append({
            "ticket_id": f"TKT-{number:06d}",
            "fecha_apertura": cutoff - timedelta(minutes=age),
            "estado": "Cerrado" if resolution is not None else "Abierto",
            "categoria": rng.choice(CATEGORIES),
            "prioridad": priority,
            "analista": rng.choice(analysts),
            "fecha_resolucion": resolution,
            "sla_horas": SLA_HOURS[priority],
            "fecha_corte": cutoff,
        })

    return pd.DataFrame(tickets)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1000, help="Cantidad de tickets (mínimo 4).")
    parser.add_argument("--seed", type=int, default=42, help="Semilla de los generadores.")
    parser.add_argument("--cutoff", type=datetime.fromisoformat, default="2026-12-02T00:00:00",
                        help="Fecha de corte en formato ISO, por ejemplo 2026-12-02T00:00:00.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Ruta del CSV de salida.")
    args = parser.parse_args()

    if args.count < len(SCENARIOS):
        parser.error("--count debe ser mayor o igual a 4.")
    if args.seed < 0:
        parser.error("--seed debe ser mayor o igual a 0.")

    tickets = generate_tickets(args.count, args.seed, args.cutoff)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tickets.to_csv(args.output, index=False)
    print(f"Se guardaron {len(tickets)} tickets en {args.output}")


if __name__ == "__main__":
    main()
