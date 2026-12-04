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
Las filas sin ID o con categoría fuera del catálogo se excluyen. Si un ID tiene
una fila evaluable y otra con datos insuficientes para el SLA, se prioriza la
evaluable y se registra el duplicado.

El registro conserva el número de registro de datos (desde 1 y sin contar la
cabecera), el ID normalizado, el campo, el motivo y el valor original. Un
registro de datos puede tener varias incidencias.

### Estado del SLA

El CSV limpio incluye `estado_sla`. El plazo se deriva de la prioridad
(Alta: 8 horas hábiles, Media: 24, Baja: 72). Se registra cualquier discrepancia
con `sla_horas` del CSV de origen y se usa el plazo de la prioridad.

Se cuentan las horas de lunes a viernes de 08:00 a 17:00, sin descontar feriados.
El intervalo va desde la apertura hasta la resolución en tickets cerrados
y hasta la fecha de corte del informe en tickets abiertos. Llegar exactamente
al límite cuenta como estar dentro del plazo.

| Estado original | Dentro del plazo | Fuera del plazo |
| --- | --- | --- |
| Cerrado | `cumplido` | `resuelto_fuera_de_plazo` |
| Abierto | `abierto_dentro_del_plazo` | `abierto_vencido` |

Si faltan datos necesarios para calcular el SLA o son incoherentes, el ticket
se conserva como `no_evaluable` y se registra la incidencia.
