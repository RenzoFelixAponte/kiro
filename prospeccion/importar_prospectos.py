"""Rellena plantilla_prospectos.xlsx con los datos de prospectos.csv.

Uso:
    python importar_prospectos.py
    python importar_prospectos.py otro.csv

El CSV debe tener estas columnas (en cualquier orden):
    Negocio, Rubro, Ciudad, Usuario IG, Web, Contacto publicado,
    Seguidores aprox., Publica seguido, Interés (1-3), Estado, Notas
"""
import csv
import sys
from pathlib import Path

from openpyxl import load_workbook

CARPETA = Path(__file__).parent
PLANTILLA = CARPETA / "plantilla_prospectos.xlsx"
CSV_ENTRADA = Path(sys.argv[1]) if len(sys.argv) > 1 else CARPETA / "prospectos.csv"

RUBROS = {"Gastronomía", "Moda", "Belleza", "Salud", "Educación", "Tecnología", "Servicios", "Otro"}
ESTADOS = {"Por contactar", "Contactado", "Respondió", "En negociación", "Cliente", "Descartado"}


def cargar_existentes(ws):
    """Devuelve los usuarios de IG ya cargados para no duplicar."""
    existentes = set()
    for fila in ws.iter_rows(min_row=2, values_only=True):
        if fila[3]:
            existentes.add(str(fila[3]).strip().lower())
    return existentes


def primera_fila_libre(ws):
    """Primera fila sin negocio. La plantilla trae fórmulas hasta la fila 501, así que max_row no sirve."""
    for r in range(2, ws.max_row + 1):
        if not ws.cell(row=r, column=1).value:
            return r
    return ws.max_row + 1


def validar(fila):
    """Devuelve un mensaje de error o None si la fila es válida."""
    if not fila.get("Negocio", "").strip():
        return "sin nombre de negocio"
    if fila.get("Rubro") and fila["Rubro"] not in RUBROS:
        return f"rubro no válido: {fila['Rubro']}"
    if fila.get("Estado") and fila["Estado"] not in ESTADOS:
        return f"estado no válido: {fila['Estado']}"
    interes = fila.get("Interés (1-3)", "").strip()
    if interes and interes not in {"1", "2", "3"}:
        return f"interés debe ser 1, 2 o 3: {interes}"
    return None


def main():
    if not CSV_ENTRADA.exists():
        print(f"No encuentro {CSV_ENTRADA}. Crea el CSV con tus prospectos.")
        return

    wb = load_workbook(PLANTILLA)
    ws = wb["Prospectos"]
    columnas = [c.value for c in ws[1]]
    existentes = cargar_existentes(ws)

    # Limpia la fila de ejemplo sin borrar la fila (las fórmulas de Puntaje dependen de ellas)
    if ws["A2"].value == "Ejemplo Panadería":
        for col in list(range(1, 12)) + [13]:
            ws.cell(row=2, column=col).value = None

    agregados, saltados = 0, []
    with CSV_ENTRADA.open(encoding="utf-8-sig", newline="") as f:
        for n, fila in enumerate(csv.DictReader(f), start=2):
            usuario = fila.get("Usuario IG", "").strip().lower()
            if usuario and usuario in existentes:
                saltados.append(f"línea {n}: {usuario} ya existe")
                continue
            error = validar(fila)
            if error:
                saltados.append(f"línea {n}: {error}")
                continue

            # Escribe la fila en la siguiente posición libre, respetando el orden de columnas
            destino = primera_fila_libre(ws)
            for col, nombre in enumerate(columnas, start=1):
                if nombre == "Puntaje":
                    continue  # la fórmula ya existe en la plantilla
                valor = fila.get(nombre, "").strip()
                if nombre == "Estado" and not valor:
                    valor = "Por contactar"
                if nombre == "Seguidores aprox." and valor:
                    valor = int(valor) if valor.isdigit() else valor
                if nombre == "Interés (1-3)" and valor:
                    valor = int(valor)
                ws.cell(row=destino, column=col, value=valor or None)
            if usuario:
                existentes.add(usuario)
            agregados += 1

    wb.save(PLANTILLA)
    print(f"Agregados: {agregados}")
    for s in saltados:
        print(f"Saltado -> {s}")


if __name__ == "__main__":
    main()
