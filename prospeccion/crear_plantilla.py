from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import CellIsRule

COLUMNAS = [
    "Negocio", "Rubro", "Ciudad", "Usuario IG", "Web", "Contacto publicado",
    "Seguidores aprox.", "Publica seguido", "Interés (1-3)", "Estado",
    "Fecha contacto", "Puntaje", "Notas",
]
RUBROS = ["Gastronomía", "Moda", "Belleza", "Salud", "Educación", "Tecnología", "Servicios", "Otro"]
ESTADOS = ["Por contactar", "Contactado", "Respondió", "En negociación", "Cliente", "Descartado"]

wb = Workbook()
ws = wb.active
ws.title = "Prospectos"

ws.append(COLUMNAS)
for c in ws[1]:
    c.font = Font(bold=True, color="FFFFFF")
    c.fill = PatternFill("solid", fgColor="1F4E78")
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
ws.row_dimensions[1].height = 32

# Fila de ejemplo para entender el formato (borrar después)
ws.append(["Ejemplo Panadería", "Gastronomía", "Lima", "@ejemplo_pan", "https://ejemplo.com",
           "WhatsApp Business", 1200, "Sí", 2, "Por contactar", "", None, "Ejemplo, borrar"])

# Fórmula de puntaje: interés x 10 + bonus si publica seguido y tiene web
for r in range(2, 502):
    ws[f"L{r}"] = f'=IF(I{r}="","",I{r}*10+IF(H{r}="Sí",5,0)+IF(E{r}<>"",3,0))'

# Desplegables
dv_rubro = DataValidation(type="list", formula1='"' + ",".join(RUBROS) + '"', allow_blank=True)
dv_interes = DataValidation(type="whole", operator="between", formula1="1", formula2="3", allow_blank=True)
dv_estado = DataValidation(type="list", formula1='"' + ",".join(ESTADOS) + '"', allow_blank=True)
dv_si_no = DataValidation(type="list", formula1='"Sí,No"', allow_blank=True)
for dv, rango in [(dv_rubro, "B2:B501"), (dv_interes, "I2:I501"), (dv_estado, "J2:J501"), (dv_si_no, "H2:H501")]:
    ws.add_data_validation(dv)
    dv.add(rango)

# Filtro automático en los encabezados
ws.auto_filter.ref = f"A1:{chr(64 + len(COLUMNAS))}501"
ws.freeze_panes = "A2"

# Resaltar interés alto
ws.conditional_formatting.add("I2:I501", CellIsRule(operator="equal", formula=["3"], fill=PatternFill("solid", fgColor="C6EFCE")))

anchos = [24, 16, 14, 18, 26, 20, 16, 15, 14, 18, 16, 11, 40]
for i, ancho in enumerate(anchos, start=1):
    ws.column_dimensions[chr(64 + i)].width = ancho

# Hoja de instrucciones
ins = wb.create_sheet("Instrucciones")
textos = [
    "Cómo usar esta plantilla",
    "1. Llena una fila por negocio, solo con datos comerciales publicados (nombre, rubro, ciudad, web, contacto del negocio).",
    "2. Usa los filtros de la fila 1 (flechita) para ver por Rubro, Ciudad, Interés o Estado.",
    "3. Interés: 3 = muy relevante, 2 = posible, 1 = bajo.",
    "4. Puntaje se calcula solo: interés x10 + 5 si publica seguido + 3 si tiene web.",
    "5. Ordena por Puntaje (descendente) para atacar primero los mejores.",
    "6. Borra la fila de ejemplo (fila 2) antes de empezar.",
    "No guardes teléfonos o correos personales de particulares; usa solo los canales comerciales del negocio.",
]
for t in textos:
    ins.append([t])
ins["A1"].font = Font(bold=True, size=14)
ins.column_dimensions["A"].width = 110

wb.save("C:/Users/User/Desktop/2026/proyectos/kiro/prospeccion/plantilla_prospectos.xlsx")
print("OK")
