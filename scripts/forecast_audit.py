"""Compare one WindOps forecast with hourly telemetry. Python 3.11+."""
import argparse
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

IDS = {"WT_1": "WT-01", "WT_2": "WT-02"}
HOUR = timedelta(hours=1)


def parse(data, forecast=False):
    field = "forecasts" if forecast else "readings"
    if not isinstance(data, dict) or not isinstance(data.get(field), list) or not data[field]:
        raise ValueError(f"Expected a non-empty {field} array")
    result = {}
    for index, row in enumerate(data[field]):
        try:
            turbine = IDS[row["turbine"]] if forecast else row["turbineId"]
            stamp = datetime.fromisoformat(row["time" if forecast else "timestamp"])
            value = row["predicted_power" if forecast else "power"]
            if turbine not in IDS.values() or stamp.tzinfo is None:
                raise ValueError("expected known turbine and explicit timezone")
            stamp = stamp.astimezone(timezone.utc)
            if stamp.minute or stamp.second or stamp.microsecond:
                raise ValueError("expected an hourly UTC boundary")
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise ValueError("expected normalized power in [0, 1]")
            key = (turbine, stamp)
            if key in result:
                raise ValueError("duplicate turbine and timestamp")
            result[key] = value * 100
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"{field}[{index}]: {exc}") from exc
    return result


def compare(predictions, measurements, turbine):
    rows = sorted((t, v, measurements.get((name, t)))
                  for (name, t), v in predictions.items() if name == turbine)
    matched = [(t, p - a) for t, p, a in rows if a is not None]
    drops = [(t, prev - actual, pred - current)
             for (s, pred, prev), (t, current, actual) in zip(rows, rows[1:])
             if t - s == HOUR and prev is not None and actual is not None and prev > actual]
    if not matched:
        return rows, None
    errors = [error for _, error in matched]
    return rows, dict(count=len(errors), mae=mean(map(abs, errors)),
                      rmse=math.sqrt(mean(e**2 for e in errors)), bias=mean(errors),
                      worst=max(matched, key=lambda pair: abs(pair[1])),
                      drop=max(drops, key=lambda item: item[1], default=None))


def chart(rows):
    def x(t):
        return 48 + 820 * ((t - rows[0][0]) / HOUR) / max(1, (rows[-1][0] - rows[0][0]) / HOUR)

    def y(value):
        return 218 - 2 * value

    svg = ['<svg viewBox="0 0 900 255" aria-label="Мощность в процентах по часам UTC">']
    for level in range(0, 101, 25):
        svg.append(f'<path d="M48 {y(level)}H868" stroke="#dae3ea"/>'
                   f'<text x="4" y="{y(level)+5}">{level}%</text>')
    for i, (stamp, _, _) in enumerate(rows):
        if i % math.ceil(len(rows) / 6) == 0:
            svg.append(f'<text x="{x(stamp)}" y="244" text-anchor="middle">{stamp:%d.%m %Hh}</text>')
    for col, color in [(1, "#4159d7"), (2, "#007865")]:
        previous = None
        for row in rows:
            stamp, value = row[0], row[col]
            if value is None:
                continue
            if previous and stamp - previous[0] == HOUR:
                svg.append(f'<line x1="{x(previous[0])}" y1="{y(previous[col])}" '
                           f'x2="{x(stamp)}" y2="{y(value)}" stroke="{color}" stroke-width="3"/>')
            svg.append(f'<circle cx="{x(stamp)}" cy="{y(value)}" r="3" fill="{color}">'
                       f'<title>{stamp:%d.%m %H:%M} UTC · {value:.2f}%</title></circle>')
            previous = row
    return "".join(svg) + "</svg>"


def section(name, rows, scores):
    if scores is None:
        return f"<section><h2>{name} · 0/{len(rows)}</h2>Нет совпадающих измерений.</section>"
    worst, error = scores["worst"]
    drop = scores["drop"]
    note = "Спадов между соседними измеренными часами нет."
    if drop:
        stamp, actual, predicted = drop
        note = (f"Самый резкий спад к {stamp:%d.%m %H:%M} UTC. "
                f"Изменение мощности −{actual:.2f} п.п., прогноз {-predicted:+.2f} п.п.")
    table = []
    for t, p, a in rows:
        values = "<td>—</td><td>—</td>" if a is None else f"<td>{a:.2f}</td><td>{p-a:+.2f}</td>"
        mark = ' class="peak"' if t == worst else ""
        table.append(f"<tr{mark}><td>{t:%Y-%m-%d %H:%M}</td><td>{p:.2f}</td>{values}</tr>")
    return f"""<section><h2>{name} · {scores['count']}/{len(rows)} ч</h2>
    <b>MAE {scores['mae']:.2f} · RMSE {scores['rmse']:.2f} · Смещение {scores['bias']:+.2f} п.п.</b>
    <p><strong style="color:#4159d7">● Прогноз</strong>　<strong style="color:#007865">● Факт</strong></p>
    {chart(rows)}<p>{note}</p>
    <p>Максимальная по модулю ошибка {error:+.2f} п.п. в {worst:%d.%m %H:%M} UTC.</p>
    <details><summary>По часам</summary><table><tr><th>UTC</th><th>Прогноз, %</th>
    <th>Факт, %</th><th>Ошибка, п.п.</th></tr>{''.join(table)}</table></details></section>"""


def report(predictions, measurements, demo=False):
    label = "Демо · измерения синтетические" if demo else "Сопоставление с телеметрией"
    parts = [f"""<!doctype html><html lang="ru"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>WindOps | Проверка прогноза</title><style>
    body{{background:#edf2f6;color:#172b44;font:16px/1.5 system-ui;max-width:960px;margin:4% auto;padding:12px}}
    section{{background:white;border-radius:18px;padding:3%;margin:20px 0;overflow:auto}}
    h2{{margin:0 0 12px}}svg{{width:100%;font-size:13px;fill:#42536a}}
    table{{width:100%;text-align:right;border-collapse:collapse}}td,th{{padding:6px;border-bottom:1px solid #edf2f6}}
    summary{{cursor:pointer;color:#4159d7}}.peak{{background:#ffedcc}}
    </style><body><b>WINDOPS　/　{label}</b><h1>Проверка прогноза мощности</h1>
    Ошибка = прогноз − факт. Мощность указана в процентах от номинальной. Время в UTC."""]
    for name in sorted({key[0] for key in predictions}):
        parts.append(section(name, *compare(predictions, measurements, name)))
    return "".join(parts) + "</body></html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--forecast", type=Path, default=Path("predictions/live/forecast_live.json"))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--telemetry", type=Path)
    source.add_argument("--demo", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("forecast-audit.html"))
    args = parser.parse_args()
    try:
        if args.output.suffix.lower() != ".html":
            raise ValueError("Output must be an .html file")
        predictions = parse(json.loads(args.forecast.read_text(encoding="utf-8-sig")), True)
        if args.demo:
            start = min(t for _, t in predictions)
            measurements = {}
            for key, value in predictions.items():
                turbine, stamp = key
                hour = (stamp - start) / HOUR
                offset = 0 if turbine == "WT-01" else 3
                simulated = value + 5 * math.sin(hour + offset)
                if hour in (15 + offset, 16 + offset):
                    simulated *= 0.1
                measurements[key] = min(100, max(0, simulated))
        else:
            measurements = parse(json.loads(args.telemetry.read_text(encoding="utf-8-sig")))
        if predictions.keys().isdisjoint(measurements):
            raise ValueError("No matching turbine and timestamp")
        args.output.write_text(report(predictions, measurements, args.demo), encoding="utf-8")
        print(args.output.resolve())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
