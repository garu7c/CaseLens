# CaseLens

## Preparar los tickets

```powershell
python scripts/prepare_tickets.py
```

El script lee `data/raw/tickets_raw.csv` y genera `data/processed/tickets.csv`
para los indicadores y `data/processed/incidencias.csv` para la revisión.
Las opciones `--input`, `--output` y `--incidents` permiten elegir otras rutas.

Las fechas aceptan `AAAA-MM-DD` y `DD/MM/AAAA`, con hora opcional. Una fecha de
corte sin hora se interpreta a medianoche. Los estados, categorías y prioridades
se ajustan al catálogo del generador sin distinguir mayúsculas, tildes ni espacios
en los extremos.

Cada ID se compara en mayúsculas y sin espacios en los extremos. Si hay varias
filas válidas idénticas después de la limpieza, se conserva la primera. Si las
filas válidas de un ID difieren, se excluyen todas hasta corregir el origen.
Una fila inválida se excluye por sus propios errores y puede coexistir con una
fila válida del mismo ID.

El registro conserva el número de registro de datos (desde 1 y sin contar la
cabecera), el ID normalizado, el campo, el motivo y el valor original. Un
registro de datos puede tener varias incidencias.
