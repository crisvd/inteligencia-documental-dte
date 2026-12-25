# inteligencia-documental-dte: DTE chilenos, primero el XML, luego el PDF, y una revisión de que ambos coinciden

English: [README.md](README.md)

## El problema

Una factura electrónica chilena (DTE) viaja como **XML** (el registro legal, con timbre y firma) y como **PDF** que una persona abre y aprueba. Las áreas de cuentas por pagar suelen leer el PDF, y ahí fallan dos cosas: leer un PDF o un escaneo pierde información, y **nada garantiza que el PDF muestre lo que dice el XML**. Si alguien edita un monto en el PDF, quien aprueba nunca ve el XML.

Este repositorio es la capa de inteligencia documental entre ambos. Parte de las ideas de [`facturas-chile`](https://github.com/crisvd/facturas-chile) (el modelo extrae, el código valida, las personas deciden ante la duda), aplicadas a la forma real de un DTE.

```text
 XML DTE ──► lectura (defusedxml: sin DTD ni entidades) ──► validación (RUT, totales, IVA, fechas, TED, folio, duplicados)
                                                                   │
 PDF impreso ──► capa de texto ──► extracción de campos ──────────┴──► cruce XML vs PDF ──► OK | MISMATCH | REVIEW
```

**Reglas:** el XML es el registro y el PDF es solo evidencia para compararlo. Un campo que no se pudo leer es *desconocido*, nunca cero y nunca una coincidencia. No se aprueba nada automáticamente ante la duda, y no interviene ningún modelo: es código determinista.

## Qué del formato del SII está implementado y qué no

| Pieza del DTE real | Aquí |
|---|---|
| Nombres y anidación de elementos (`EnvioDTE > SetDTE > Caratula, DTE > Documento > Encabezado, Detalle, Referencia, TED`) | **Implementado**: se lee y se escribe, con el namespace del SII y codificación ISO-8859-1 |
| Tipos 33, 34, 39, 56, 61, `TasaIVA` como `19.00`, `IndExe`, `MntExe` | **Implementado** |
| RUT con dígito verificador módulo 11; receptor genérico de boleta `66666666-6` | **Implementado** |
| TED: `RE, TD, F, FE, RR, MNT` deben coincidir con el encabezado; el folio debe estar en el rango del CAF | **Implementado** como chequeos de consistencia |
| Validación contra los XSD oficiales | **No se hace.** Los chequeos de elementos y enteros están escritos a mano |
| Firma XMLDSig | **Solo presencia.** Nunca se verifica; todo informe dice `SIGNATURE_NOT_VERIFIED` |
| Firmas RSA del TED/CAF y la autoridad del SII | **No se verifican.** El CAF, las claves y las firmas generadas son de relleno |
| Estado real en el SII | **Fuera de alcance.** No hay acceso a red |
| Código de barras PDF417 | **No se dibuja ni se lee** |
| Otros tipos (guía de despacho 52, exportación...) | Se marcan `UNSUPPORTED_TIPO` para una persona |

Por eso "CONSISTENT" significa *internamente consistente*, **no** "válido en el SII".

## Probarlo (sin claves, sin costo, sin red)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -t .
python -m dtedoc validate data/sample/*.xml
python -m dtedoc crosscheck data/sample/factura_33_ok.xml data/sample/factura_33_pdf_adulterado.pdf
python -m dtedoc eval --gate
```

## Qué se midió

Todo con un corpus **sintético** generado desde una semilla: 60 documentos por partición (tipos 33, 34, 39, 56, 61). La partición de desarrollo (semillas 0-59) sirvió para construir y ajustar; la reservada (1000-1059) se corrió **una sola vez**, y un archivo de bloqueo impide repetirla.

**El ruido de escaneo es simulado, no medido.** En este entorno no hay motor de OCR, así que el OCR **no se ejercitó**. Los PDF son reales (reportlab y PyMuPDF), pero el "ruido" se aplica después sobre su capa de texto: caracteres parecidos (`0`↔`O`, `1`↔`l`), separadores de miles perdidos, tildes quitadas y, en el nivel 3, líneas perdidas o pegadas y algunos dígitos cambiados por otros. El extractor tolerante se escribió contra ese mismo modelo, así que sus resultados perfectos en los niveles 1-2 dicen poco sobre escaneos reales.

| Medición (partición reservada) | Resultado |
|---|---|
| Validador: 18 tipos de defecto inyectados | 18 de 18 detectados, ninguno con la etiqueta equivocada; 0 de 60 documentos limpios marcados. Una línea base que solo mira el dígito del RUT y `neto + IVA = total` detecta 3 de 18 |
| XML hostil (XXE de archivo, XXE HTTP, billion laughs, DTD externa, documento de 5 MB) | 5 de 5 rechazados antes de interpretarse; 3.000 mutaciones de bytes de un archivo válido nunca produjeron una excepción |
| Exactitud por campo con ruido 0 / 1 / 2 / 3 | tolerante **1,000 / 1,000 / 1,000 / 0,894**; línea base de patrones exactos **1,000 / 0,957 / 0,370 / 0,202** |
| Documento con *todos* los campos bien, ruido 3 | tolerante 0,38; línea base 0,00 |
| Cruce con PDF editado después del XML, ruido 0-2 | los 6 tipos de edición (total, neto, montos coherentes, folio, RUT emisor, fecha) se marcan al **100 %**; 0 de 60 PDF intactos marcados |
| Cruce con ruido 3 | 90-100 % como MISMATCH y 100 % marcado en total. **Pero 37 de 60 PDF intactos también se marcan** (24 REVIEW y 13 MISMATCH): con ese daño la herramienta no distingue un escaneo dañado de un documento alterado y lo pasa a una persona |
| Línea base: comparar solo el total | detecta 0 % de ediciones de folio, RUT o fecha, y no detecta 45-73 % de las de total con ruido 2-3 porque responde OK cuando no puede leer |
| Línea base: juzgar el PDF por su propia aritmética | detecta un cambio solo del total, pero **0 % de una edición que cambia neto, IVA y total de forma coherente** (el cruce con el XML detecta 100 %) |

## Lo que enseña

- **Comparar dos fuentes es más fuerte que revisar una.** Quien edita neto, IVA y total a la vez pasa todas las reglas aritméticas del PDF; solo el XML lo delata.
- **"No pude leerlo" debe ser una respuesta propia.** La línea base de "solo el total" parece inofensiva con documentos limpios porque responde OK cuando no lee, y por eso deja pasar la mayoría de las ediciones cuando el texto se daña.
- **El extractor nunca repara montos con aritmética**: eso borraría la evidencia de la adulteración. Su única reparación es el dígito verificador del RUT, y solo si exactamente una corrección de un carácter da un RUT válido.
- **Una prueba de fuzzing encontró una caída** (una declaración de codificación corrupta lanzaba `LookupError`). Ahora es un archivo rechazado y tiene prueba.

## Límites honestos

- **Todos los datos son sintéticos y los generó quien escribió el validador y el extractor.** 18 de 18 significa que las reglas funcionan como se diseñaron frente a defectos que se me ocurrieron, no que cubran problemas reales. No se usó ningún DTE, RUT ni empresa reales; un RUT aleatorio con dígito válido podría coincidir con uno real por azar.
- **No se ejecutó OCR.** Los escaneos reales traen inclinación, borrosidad, timbres sobre el texto y errores propios de cada motor. Además hay una sola plantilla de PDF; el extractor se ancla en etiquetas, así que otra plantilla necesitaría patrones nuevos.
- **No se verifica ninguna criptografía** (XMLDSig, TED, CAF), ni XSD, ni consultas al SII. Un documento que pasa aquí puede ser rechazado por el SII.
- **Reservada ≈ desarrollo es evidencia débil de generalización**, porque ambas salen del mismo generador.
- La detección de duplicados es por lote, en memoria.
- Con ruido 3, más de la mitad de los PDF intactos pasan a una persona: el repositorio mide ese costo en vez de esconderlo.

Detalle en [`docs/`](docs/) y en [`reports/`](reports/). Cómo se usó la IA: [AI-USAGE.md](AI-USAGE.md).
