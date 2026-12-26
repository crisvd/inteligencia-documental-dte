# inteligencia-documental-dte: DTE chilenos, primero el XML, luego el PDF, y una revisión de que ambos coinciden

English: [README.md](README.md)

## El problema

Una factura electrónica chilena (DTE) viaja como **XML** (el registro legal, con timbre y firma) y como **PDF** que una persona abre y aprueba. Las áreas de cuentas por pagar suelen leer el PDF, y ahí fallan dos cosas: leer un PDF o un escaneo pierde información, y **nada garantiza que el PDF muestre lo que dice el XML**. Si alguien edita un monto en el PDF, quien aprueba nunca ve el XML.

Este repositorio es la capa de inteligencia documental entre ambos, basada en las ideas de [`facturas-chile`](https://github.com/crisvd/facturas-chile) (el modelo extrae, el código valida, las personas deciden ante la duda) y aplicada a la forma real de un DTE:

```text
 XML del DTE ──► parseo seguro (sin DTD ni entidades) ──► validación (RUT, totales, IVA, fechas, TED, folio, duplicados)
                  └─ opcional, con anclas de confianza: XMLDSig + firmas TED/CAF (lxml c14n, cryptography)
 PDF impreso ──► capa de texto ─┐
 imagen de página ──► OCR (opc.) ┴─► extracción de campos ──► cruce XML vs PDF ──► OK | MISMATCH | REVIEW
```

**Reglas de la casa:** el XML es el registro; el PDF es solo evidencia para compararlo. Un campo que no se pudo leer es *desconocido*, nunca cero ni una coincidencia. Nada se aprueba solo ante la duda y no hay ningún modelo en tiempo de ejecución: es código determinista.

## Qué se implementa del formato del SII y qué no

| Pieza del DTE real | Aquí |
|---|---|
| Nombres y anidación de elementos (`EnvioDTE > SetDTE > DTE > Documento`, `TED`), tipos 33, 34, 39, 56, 61, RUT módulo 11, `TasaIVA`, `IndExe` | **Implementado** |
| TED: `RE, TD, F, FE, RR, MNT` deben coincidir con el encabezado; el folio debe caer en el rango del CAF | **Implementado** como chequeos de consistencia |
| Validación contra los XSD oficiales | **No hecha** |
| Firma XMLDSig del `DTE` (RSA-SHA1 / SHA-256, c14n, cadena de certificados, defensas contra wrapping y URI) | **Implementado, verificado solo contra las anclas que tú entregues.** El repo genera claves de **prueba** propias; el éxito se informa como `SIGNATURE_VERIFIED_AGAINST_TEST_KEY`. Sin anclas queda `SIGNATURE_NOT_VERIFIED` |
| `FRMT` del TED (clave del CAF sobre `DD`) y `FRMA` del CAF (autoridad sobre `DA`) | **Implementado contra claves de prueba**, con códigos análogos. La cadena exacta de bytes que firma el SII para `DD` está modelada desde su descripción pública, **no** contrastada con un timbre real |
| CAF y certificado digital reales del SII | **No se consiguen sin costo**: nada de esto valida contra el SII real ni su cadena de confianza real. Revocación, fechas de autorización del CAF y la firma del `SetDTE` no se revisan |
| Estado real en el SII, código de barras PDF417, otros tipos (52, 110...) | **Fuera de alcance** (sin red; otros tipos se informan como `UNSUPPORTED_TIPO`) |

"CONSISTENT" significa *internamente consistente*; **no** es "válido ante el SII", y `..._AGAINST_TEST_KEY` **no** es "auténtico".

## Pruébalo (sin claves, sin costo, sin red)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -t .      # 78 pruebas; 9 se saltan con un aviso si faltan los extras
python -m dtedoc validate data/sample/*.xml
python -m dtedoc crosscheck data/sample/factura_33_ok.xml data/sample/factura_33_pdf_adulterado.pdf
python -m dtedoc sign-demo --out work/signed   # claves de PRUEBA en memoria; solo se escriben las anclas públicas
python -m dtedoc validate --trust work/signed/trust work/signed/firmado_ok.xml
python -m dtedoc eval --gate                   # ruido simulado
python -m dtedoc eval-crypto --gate            # capa de firmas
pip install -r requirements-ocr.txt            # opcional: RapidOCR (unos 150 MB con OpenCV y onnxruntime)
python -m dtedoc ocr data/sample/factura_33_ok.pdf --show-text
python -m dtedoc eval-ocr --gate               # OCR real sobre imágenes degradadas (split dev)
pip install -r requirements-interop.txt        # opcional: signxml, segunda opinión independiente
```

## Qué se midió

Todo con datos **sintéticos** generados desde una semilla. Tres mediciones independientes; las tablas completas están en `reports/`.

### 1. Ruido simulado sobre la capa de texto (evaluación original)

60 documentos por split; dev (semillas 0-59) para construir; held-out (1000-1059) ejecutado **una sola vez** con candado. El validador detecta 18 de 18 tipos de defecto sin rotular mal ninguno y sin marcar ninguno de 60 documentos limpios (un baseline de RUT y suma detecta 3 de 18). 5 de 5 XML hostiles se rechazan antes de parsear. Extracción por campo con ruido 0 / 1 / 2 / 3: tolerante **1,000 / 1,000 / 1,000 / 0,894** contra **1,000 / 0,957 / 0,370 / 0,202** del baseline ingenuo. El cruce marca el 100 % de las 6 ediciones del PDF con ruido 0-2, pero con ruido 3 **37 de 60 PDF intactos también se marcan** (24 REVIEW y 13 MISMATCH).

### 2. OCR real sobre imágenes de página degradadas (nuevo)

**Motor:** RapidOCR 1.4.4 (modelos ONNX incluidos), CPU, offline, unos 1,4 s por página. El PDF se convierte en imagen, **la dañamos nosotros a nivel de imagen** (desenfoque, ruido, inclinación de 2°, 80 dpi, JPEG calidad 15 y una mezcla "hard"), se lee, se reconstruyen las líneas y el texto pasa al mismo extractor tolerante. **Plantilla: el único diseño sintético de este repo.** Las semillas dev 0-29 sirvieron para construir un pequeño adaptador de espaciado; las held-out 2000-2039, nunca vistas, se corrieron **una vez** (candado `reports/ocr_heldout.lock`). Un primer intento de la corrida held-out murió sin producir resultados (código de salida 4, sin candado ni informe) antes de ver ningún número; se relanzó sin cambios y el hash del código coincide (`70e02be71719d1c3`).

Held-out, 40 documentos por condición. "Antes" es el extractor **sin cambios** sobre el texto crudo del OCR; "adaptador" solo restituye espacios (no puede cambiar un dígito):

| Condición | Exactitud de campos: antes | + adaptador | regex ingenuas | PDF intactos marcados: antes → adaptador | Total editado · edición coherente marcados | Baseline "solo comparar total" detecta total editado |
|---|---|---|---|---|---|---|
| clean | 0.936 | 1.000 | 0.275 | 20/40 → 0/40 | 40/40 · 40/40 | 26/40 |
| blur | 0.872 | 1.000 | 0.019 | 40/40 → 0/40 | 40/40 · 40/40 | 0/40 |
| noise | 0.930 | 1.000 | 0.058 | 22/40 → 0/40 | 40/40 · 40/40 | 1/40 |
| skew | 0.936 | 1.000 | 0.412 | 20/40 → 0/40 | 40/40 · 40/40 | 37/40 |
| lowdpi | 0.984 | 1.000 | 0.575 | 5/40 → 0/40 | 40/40 · 40/40 | 34/40 |
| jpeg | 0.847 | 0.971 | 0.003 | 40/40 → 9/40 | 40/40 · 40/40 | 0/40 |
| hard | 0.447 | 0.530 | 0.000 | 40/40 → 40/40 | 40/40 · 40/40 | 0/40 |

- **La simulación fue demasiado optimista con el extractor.** El ruido simulado nunca pegaba palabras, así que el extractor jamás había visto `FechaEmision:27deFebrerode2026`: con una página *limpia* leyó mal todas las fechas y marcó 20 de 40 PDF intactos (la simulación predecía 0). El adaptador lo corrige, pero se escribió mirando la salida dev: léase su 1,000 como "esta plantilla, este motor".
- **El daño moderado (desenfoque, ruido, inclinación, 80 dpi) no afecta**: 1,000 y 0 intactos marcados, mucho mejor que el nivel 3 simulado (0,894 y 37 de 60 marcados): el OCR no se equivoca como lo hacía el ruido simulado.
- **JPEG calidad 15 y la mezcla "hard" lo rompen.** JPEG: RUT del emisor correcto solo el 80 %, 9 de 40 intactos a revisión. "Hard": exactitud 0,530 y **los 40 intactos marcados (39 MISMATCH)**; el "100 % detectado" ahí no significa nada, porque todo se marca.
- **El cruce nunca dejó pasar una edición** (100 % en las 7 condiciones) y los baselines muestran por qué importa: comparar solo el total deja pasar entre 35 y 100 % de los totales editados con texto OCR real; el baseline de aritmética del PDF deja pasar toda edición coherente.

### 3. Capa de firmas contra claves de prueba propias (nuevo)

XMLDSig y TED/CAF reales, contra una CA, un certificado, una "autoridad CAF" y claves por emisor generados en memoria (`reports/crypto_eval.md`).

- **60/60** documentos genuinos verificados con RSA-SHA1 y con RSA-SHA256; 0 rechazos falsos.
- **47 ataques x 3 documentos = 141 ejecuciones: 0 aceptadas**, cada una rechazada con el código previsto (contenido editado, digest recalculado sin re-firmar, bits cambiados, CAF ajeno o autoemitido, **un interno con el certificado que edita y re-firma** (solo lo frena el `FRMT` del TED), CA atacante, certificados vencidos o sin uso de firma, **signature wrapping**, trucos de URI, transformaciones prohibidas, MD5).
- **Análisis de mutación** (20 defensas apagadas una por una): **14 son independientemente necesarias**; 5 quedan cubiertas por otra capa; 1 (`key_size`) no se puede ejercitar porque la librería se niega a generar claves de menos de 1.024 bits.
- **Segunda opinión independiente:** `signxml` verifica lo que firma este código y viceversa. La primera versión **falló**: el c14n de lxml sobre un subelemento omitía declaraciones de espacios de nombres heredadas; está corregido.

## Hallazgos

- Comparar dos fuentes es más fuerte que revisar una por consistencia: quien edita neto, IVA y total a la vez pasa todas las reglas aritméticas del PDF.
- "No se pudo leer" debe ser una respuesta propia; un baseline que responde OK cuando no lee deja pasar la mayoría de las ediciones.
- El extractor nunca repara montos con aritmética; el adaptador del OCR tampoco, y una prueba de propiedad (que cazó un bug mío que perdía un cero) verifica que no cambia dígitos.
- Simular el daño no bastó: el primer OCR real mostró un modo de falla que la simulación, escrita por el mismo autor, no contenía. Una implementación independiente encontró un error de canonicalización que mis propias pruebas pasaban.

## Límites honestos

- **Todos los datos son sintéticos y los generó el mismo autor** del validador, extractor, adaptador, verificador y corpus de ataques. Que se detecten 18 de 18 defectos y se acepten 0 de 141 ataques significa que las reglas disparan ante lo que se me ocurrió, no ante lo real.
- **El OCR se probó en UNA plantilla sintética, con daño aplicado por nosotros.** Escáneres y cámaras reales traen luz despareja, timbres sobre el texto, sombras, perspectiva y otras tipografías. El adaptador se afinó con la salida dev de la misma plantilla del held-out, así que dev ≈ held-out dice poco sobre otro diseño.
- **No se usó ni se incluye ningún CAF ni certificado real del SII.** Un documento que pasa aquí aún puede ser rechazado por el SII. Los bytes exactos del timbre están modelados, no verificados.
- El corpus de ataques es mío; 14 defensas necesarias significa que *estos* ataques las necesitan, no que no existan otros.
- Sin validación XSD, sin consultas al SII, sin código de barras. El OCR es opcional y pesado (~150 MB); imágenes y PDF no confiables llegan a OpenCV, ONNX Runtime y PyMuPDF: aíslalo con entradas reales.

Más detalle: [`docs/DECISIONS.md`](docs/DECISIONS.md) (27 decisiones), [`docs/CONFIGURATION.md`](docs/CONFIGURATION.md), [`docs/enterprise-qa.md`](docs/enterprise-qa.md), [`docs/risk-matrix.md`](docs/risk-matrix.md) (R1-R25) y [`AI-USAGE.md`](AI-USAGE.md).
