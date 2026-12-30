# HANDOFF — CabraSpace AstroWeather

Estado vigente. Lo de cada sesión anterior está en `docs/HANDOFF_HISTORICO.md` (no se lee entero: `grep -n "<etiqueta>"`);
las medidas, en `CHANGELOG.md`.

## CIERRE 30-12-2026 (PC_CABRA, Opus 5.6)

### 1. Estado git
- **Motor** (`Ninocabra/CabraSpace-AstroWeather`, PÚBLICO; subir a `main` = desplegar): todo lo publicado está en `main`.
- **Web** (`Ninocabra/CabraSpace-Web`): `main` en `60d6a73` más los commits de los robots; `astroweather.js` v=87, `.css` v=68.
- **Datos** (`Ninocabra/CabraSpace-AstroWeather-Data`): `main` y la rama `camara` (la foto; un solo commit que se reescribe).
- **Solo en este PC, sin subir:** motor `arreglo/seguro-sin-datos` (N4) y `c3-evolucion-noche` (`98ad0ff`, estudio de C3, abierta
  en `wt-c3-motor`); web `astroweather-mas-noches` (`47256cb`, N8). Si el disco falla, se pierden.
- `prueba/linux` pasa la batería en Linux al subir algo a ella; nada de lo del 29 y el 30-12 ha pasado por ahí.

### 2. En una pantalla
- **La cámara vuelve a verse en la web (N11).** `images.weserv.nl` ya no acepta el puerto 85 y lo disfraza de fallo de DNS. Ahora
  el colector (`astroweather/webcamera.py`, trabajo `camara`) deja la foto en la rama `camara` y la web la lee de ahí, con hora y
  antigüedad. Avisa si pasa de 120 min y la retira a las 6 h. Comprobado el 30-12 a las 20:59 UTC: foto de noche con estrellas, de
  las 20:32; la anterior, de las 20:12; solo dos guardadas.
- **La lista de objetos es más prudente con el polvo (D7).** Cuenta en todos los objetos la luz que el aerosol quita ya en el cenit:
  horas x0,75 en noches turbias y x0,91 en limpias; recomendados por noche, de 256 a 205 y de 376 a 362.
- **Las planetarias grandes se puntúan en OIII (C2)** y lista y consejos usan una sola regla con polvo (D5, `targets.OTRA_NOCHE_MAG`).
- **No se dice si la noche mejora o empeora (C3):** la previsión no lo acierta (§4).

### 3. Hecho el 29 y el 30-12
| Qué | Dónde |
|---|---|
| Consejos «Qué hacer esta noche», revisados enteros | motor `814b613`, `9d518c1` |
| C1 (extinción de la hora en la luz de la Luna de la lista): medido, empeoraba, corregido | motor `1f2c40e` |
| C2 (planetarias en OIII) y D5 (noches de polvo) | motor `dc8bbc2`, `1643220` |
| D7 (aerosol en el cenit, para todos) | motor `98e1fb9`, web `568f619` |
| D14 (frase en español en la web inglesa) y D15 («entre 0 y 1») | web `083d7da` |
| N11 (cámara), con D3 (permiso de AstroCamp) concedido por Nino | motor `b9b1711`, web `60d6a73`, nota de licencia `6544abf` (datos) |
| N2 (correo de avisos): cerrado, «Correo enviado» el 24-12 a las 06:39 UTC | registro de Actions de la web |

Ojo: las frases de `targets._reason` se traducen con patrones en `astroweather.js` (`T.en.porque`). Si se cambia una en el motor, hay
que cambiar su patrón allí o saldrá en castellano en la web inglesa.

### 4. Hipótesis refutadas, con su medida
- «La previsión de las 16 UTC sabe si la noche irá a mejor»: no. Acierta el sentido del seeing el 65 % (IC 45-85, 20 noches), la
  extinción 40 %, el aerosol 50 % (52 noches), la nube alta 53-58 % (52 y 89 noches). El seeing previsto cambia 0,009" y el medido
  0,30". Lo más cerca de servir: nube alta con cambio previsto de 8 puntos o más, 73 % en 45 noches. Rama `c3-evolucion-noche`.
- «La extinción de cada hora mejora la luz de la Luna»: no. Error mediano, 0,157 mag con k fija y 0,178 con la de la hora (1.336 h).
- «La cámara de AstroCamp no responde»: sí respondía (200, 308 kB); fallaba el intermediario.
- «Los 16 rojos de la batería en una copia son del código»: no. A un worktree le falta `data/`; con la carpeta copiada, pasan.
- «El cierre de DuckDB en Windows (D11) es falta de memoria»: no, había 68 GB libres, y pasa también con el código anterior.
- Más antiguas: `grep -n "refutadas" docs/HANDOFF_HISTORICO.md`.

### 5. Pendientes (etiquetas de siempre)

**Esperan a Nino**
- **N1** Clave nueva de AEMET (caducó el 05-12): la pone Nino en los secretos de GitHub, sin pasarla por el chat. Después, cambiar
  `date(2026, 12, 5)` en `scheduler.CREDENTIAL_DEADLINES`.
- **N8** ¿Publicar la web con la noche en curso y más noches? Montaje en §6. Hay que unirla con la web de hoy.
- **N7** ¿Corregir el histórico de sensores? Quita la falsa alarma del CloudWatcher. Pasos en §7; se repite al día siguiente.
- **N4** ¿Subir «seguro para abrir» sin datos = nulo? Hecha y revisada el 23-12; hay que unirla con `main` y repetir la batería.
- **C3-rama** ¿Guardar en GitHub el estudio de C3? No cambia el producto: un guion, su prueba y su entrada en `CHANGELOG.md`.
- **N9** ¿Avisar a AstroCamp de que su sensor de polvo no manda datos desde el 21-11?
- **C4** Leer los consejos nuevos en la web, ES y EN, y decir qué frase no convence.
- **D9** ¿La misma regla del polvo para restos de supernova y galaxias? En restos, 17 de 18 noches turbias con lista y consejo en
  desacuerdo.
- **D12** Letra y color propios para las horas que se pierden por aerosol: hoy salen como «nada», en verde. Primero la web, luego
  `LIMITA_CODIGO`.
- **D6** Avisar en la gráfica de seeing hora a hora de que sus cambios dentro de la noche no están comprobados (C3).
- **D4** Cámara cada minuto con una función en Vercel: opcional, sin probar.
- **O1** El marcador de aciertos en la web (`marcador.json` ya se publica; la web no lo lee).

**Sin él** (medir o arreglar; publicar, siempre con su sí)
- **N12** Lo primero: pasar pyarrow a 26.0.1. Alertas críticas 33 y 34 de Dependabot, abiertas el 30-12 (GHSA-9v8h-qqgm-4m35, descompresor
  Brotli). Riesgo bajo hoy, leído en el código: solo se abren Parquet de nuestro archivo, y las descargas no aceptan Brotli. Es la PR #9:
  rama aparte, los dos `requirements`, batería en Windows y en `prueba/linux`, y a `main` con el sí de Nino.
- **D2** Factor 0,20 del OIII frente a la Luna: sin medir, parece alto para un filtro de 3 nm. Lo usan la lista y los consejos.
- **D10** Quedan 4 noches de 60 en que lista y consejo chocan por la Luna en las planetarias grandes.
- **D13** La masa de aire del Hα usa la k de V: algo pesimista.
- **D11** `test_webexport.py` en Windows con el archivo completo: DuckDB 1.5.5 se cierra a veces con «access violation» tras varios
  `build()` en el mismo proceso. Rodeo: una prueba por proceso. Causa sin buscar; en Actions, las últimas 100 pasadas en verde.
- **N5** `comprobar_sensores.py` no mira las columnas intactas de los ficheros NUEVOS del CloudWatcher.
- **N6** `pipeline_version` se ordena como texto en `queries.py`: fallará en la 0.10.0.
- **N10** Nueve PR de Dependabot del 03-12 (#3-#11): `duckdb` 2, `numpy` 2.5 y `pyarrow` 26, en una rama; no mezclar sin Nino.
- **O4** Horas esperadas cortas tras M6 (−1,9 h por noche). **O5** M2, M3 y M4 (piden invierno). **O6** M10, cielo más oscuro
  (0,13 mag). **O7** Retroanálisis en enero (M18). **O8** Salto de escala de ICON, NO VERIFICADO.

D8 (M97 de n.º 1 el 10-04 aunque dijera «mejor otra») se dio por resuelto con D7.

### 6. Para el ojo de Nino
- La web, «Mirar afuera» y consejos: https://cabraspace.com/astroforecast.html y https://cabraspace.com/astroforecast-en.html .
  Falta verla en un móvil real (a 390 px se miró en el navegador del PC, bien).
- N8, antes y después: `C:\Users\ninoc\Documents\PixInsight\CabraSpace\Astroweather Cabraspace\capturas\para_nino_2026-12-23\antes_despues.png`

En marcha a propósito: la tarea de Windows «AstroWeather Allsky» (`tools/capturar_allsky.py`) guarda las fotos de cada noche en
`capturas/allsky` (4,7 GB desde el 18-09). No se borran: no se pueden volver a obtener.

### 7. Cómo se hace
**Corregir el histórico (N7)**, en PowerShell, desde la carpeta del motor y con los dos repos al día (`git pull --rebase` en el archivo, `git pull` aquí):

```powershell
$arch = "C:\Users\ninoc\Documents\PixInsight\CabraSpace\AstroWeather-Archive"
python tools\rehacer_sensores.py --archivo $arch
python tools\rehacer_sensores.py --archivo $arch --aplicar --lista "$env:TEMP\sensores_tocados.txt"
python tools\comprobar_sensores.py --archivo $arch
```

La primera solo enseña lo que haría. Solo si la última sale con 0: en el archivo, `git add measurements night_scores`, commit, `git pull --rebase` y push. Al día siguiente, otra vez entera.

**Volver a la versión anterior** si el programa nuevo falla (`main` no deja reescribir la historia: se avanza con un commit nuevo). Restaura el código de `0b9997a` y conserva los EPS nuevos y este traspaso:

```powershell
git pull --ff-only
git restore --source 0b9997a --staged --worktree -- astroweather tools tests .github
git commit -m "Vuelta a la version anterior a las nueve mejoras"
git push
```

Ensayado el 23-12 en una copia: deja el código idéntico a `0b9997a` (34 ficheros cambiados y 22 borrados).

**Batería:** motor, `python -m pytest -q` (repartida en procesos: ficha `metodo/partir-una-bateria-de-pytest-en-procesos.md` de
CabraBase). Web: `python tools/atlas3/servir.py 8821` y `bash tools/atlas3/pruebas.sh <url>` (~15 min; sin `| tail`, que tapa el
código de salida).

---

Sesiones anteriores: `docs/HANDOFF_HISTORICO.md`.
