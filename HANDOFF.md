# HANDOFF — CabraSpace AstroWeather

Estado vigente. El detalle de cada sesión anterior está en `docs/HANDOFF_HISTORICO.md` (no se lee entero: `grep -n "<etiqueta>"`).

## 29-12-2026 — Consejos de la noche (noche del 28 al 29, Opus 5.6)

Detalle, medidas y lo refutado: `CHANGELOG.md`, entrada del 29-12-2026. Subido a `main` con el sí de Nino
(«si lo ves muy claro no me preguntes y súbelo a producción»). Cuatro pasadas de Gemini: 31 hallazgos, ciertos salvo
el de la extinción en el cielo publicado, que la medida contra el fotómetro desmintió. Uno, sin tocar: con 0 h de noche
astronómica las series saldrían en verde; en Nerpio no puede pasar.

Pendiente de aquí:
- **C1** (extinción de la hora en la luz de la Luna de `targets.py`): **HECHO** el 29-12-2026: medido, empeoraba, y corregido. Aguanta con el filtro de horas simétrico y con nube prevista <= 10 % (729 h: 0,148 y 0,169); en 2024 empatan. Los tres restos (fase de cada hora, texto de calima y halo de `dome.moon_glow_profile`), corregidos el mismo día. Cenit, 1.336 h planas con Luna, 397 noches (`AstroWeather-Archive`, 2024-2026): error mediano 0,157 mag con k=0,18 fija y 0,178 con la de la hora (IC 95 % de la diferencia +0,009 a +0,035); con k >= 0,20, 0,135 y 0,172. Con Luna baja (8-35 grados) el cielo sí responde a k, pero la fija también acierta más (0,164 y 0,202). Fuera del cenit no hay medida. Además, `evaluate_night` resta con la k de la hora una Luna cenital que `predict` sumó con 0,18. Efecto en la lista, 60 noches: el top 10 cambia en 5 y siempre un objeto; el n.º 1, en 2; objetos sueltos, hasta -81 % de E[Q]. Ahora las dos `moon_brightness` van con 0,18 y la k de la hora se queda en la masa de aire.
- **C2** (planetarias grandes puntuadas con el filtro de Hα) y **D5** (en noches de polvo o bruma el consejo decía «otra noche» y la lista las recomendaba): **HECHO** el 29-12-2026, en `main` con el sí de Nino. Pasadas a OIII, con M27 y M97, y una sola regla para lista y consejos (`targets.OTRA_NOCHE_MAG`). Medidas en `CHANGELOG.md`, 29-12-2026 (4) y (5). Quedan, a decisión de Nino: **D2** (el factor 0,20 del OIII parece alto para un filtro de 3 nm), **D9** (la misma regla para restos de supernova y galaxias) y **D10** (4 noches de 60 en que chocan por la Luna).
- **D7** (contar en todos los objetos lo que el aerosol quita en el cenit): **HECHO** el 29-12-2026, en `main` con el sí de Nino. Horas x0,75 en noches turbias y x0,91 en limpias; recomendados, de 256 a 205 y de 376 a 362 por noche. Medidas en `CHANGELOG.md`, 29-12-2026 (6); antes y después en `capturas/para_nino_2026-12-29/d7/lista_antes_ahora.png`. La web ya nombra el polvo en «Qué son estas horas» (`horasQueSon`, ES y EN). Quedan, a decisión de Nino: **D12** (dar letra y color a «aerosol» en `limita`: hoy sale como «nada», en verde; primero la web y luego `LIMITA_CODIGO`), **D13** (la masa de aire del Hα usa la k de V, algo pesimista), **D14** (la web en inglés enseña en español la frase del motor, «equivalentes en OIII si despeja») y **D15** («Qué son estas horas» dice que cada instante vale entre 0 y 1, y hay instantes al 153 %).
- **C3** (evolución dentro de la noche): decir si el seeing o la transparencia mejoran o empeoran con las horas.
- **C4** (vista de Nino): los textos nuevos en `cabraspace.com/astroforecast.html`, ES y EN.

### Ramas del 29-12 por la tarde, SIN publicar (solo en PC_Cabra)
- **N11** (camara): rama `n11-camara` en `wt-n11-motor` y en `wt-n11-web`. Causa: `images.weserv.nl` ya no acepta el puerto 85 y lo disfraza de fallo de DNS. Ahora la foto la deja el motor en la rama `camara` del repo de datos (un solo commit, 2 fotos, cada ~30 min). Orden: motor a `main`, esperar una pasada, comprobar que `camara.json` da 200, y despues la web. Falta: subida real desde Actions, foto de noche y ajustar el README del repo de datos.
- **C2 y D5** (planetarias grandes en OIII y noches con polvo): **PUBLICADAS** el 29-12-2026 (`dc8bbc2`), pasada forzada en verde y web comprobada. Al unir esta rama vale el texto de C2 de `main`. Bateria con el archivo completo: 2.345 pasan, 2 saltadas.
- **D11** (`test_webexport.py` en Windows con el archivo completo): DuckDB 1.5.5 se cierra a veces con «access violation» tras varios `build()` en el mismo proceso, tambien con el codigo anterior (`33bc310`); una prueba por proceso pasa. No es falta de memoria (68 GB libres). Causa sin buscar; en Actions, las ultimas 100 pasadas en verde.
- **C3** (evolucion de la noche): medido y NEGATIVO, no se publica consejo; estudio en la rama `c3-evolucion-noche`, en `wt-c3-motor`.

Decisiones de Nino abiertas (29-12):
- **D2** (factor 0,20 del OIII frente a la Luna): sin medir, probablemente exagerado; lo usan la lista y los consejos.
- **D3** (permiso de AstroCamp para guardar sus 2 ultimas fotos en un repo publico): Nino dijo «Ok con D3» el 30-12-2026. N11 unida con `main` y probada ese dia; ramas sin subir: motor y web `n11-camara` (web v=87), README del repo de datos `n11-readme` en `wt-n11-datos` (la foto es de AstroCamp, fuera de la CC BY). Subirlas espera el si de Nino a publicar.
- **D4** (camara cada minuto con una funcion en Vercel): opcional, sin probar.
- **D5** (noches con polvo): HECHO y publicado (`1643220`). El consejo exageraba en 15 de 18 noches turbias; ahora lista y consejo dejan las planetarias grandes para otra noche solo si el aerosol pide 2,5 veces mas tiempo en OIII.
- **D6** (grafica de seeing hora a hora): avisar de que sus cambios dentro de la noche no estan comprobados (C3).
- **D7** (contar en TODOS los objetos la luz que el aerosol quita ya en el cenit): **PUBLICADO** el 29-12-2026 con el si de Nino, motor `98e1fb9` y web `568f619` (texto `horasQueSon`, v=85). Al unir esta rama vale el texto de D7 de `main`, que trae D12 (color propio para el aerosol), D13 (masa de aire del Ha), D14 (frase en espanol en la web inglesa) y D15 ("entre 0 y 1" con instantes al 153 %). D8 queda resuelto por D7. D14 y D15: **PUBLICADOS** el 30-12-2026 con el si de Nino, web `083d7da` (v=86), comprobados en ES y EN. Las frases de `targets._reason` se traducen en `astroweather.js` (`T.en.porque`): si se cambia una frase del motor, hay que cambiar su patron alli o saldra en castellano.
- **D8** (el 10-04 M97 sigue de n.º 1 aunque diga «mejor otra»): bajarlo de puesto o no.
- **D9** (misma regla del polvo para restos de supernova y galaxias): en restos, 17 de 18 noches turbias con lista y consejo en desacuerdo.
- **D10** (contradiccion por Luna en las planetarias grandes): quedan 4 noches de 60.

## CIERRE 23-12-2026 (PC_CABRA, Opus 5.6 coordinando; agentes opus-xhigh por petición de Nino)

### 1. Estado git
- **Motor** (`Ninocabra/CabraSpace-AstroWeather`, PÚBLICO; subir a `main` = desplegar): las nueve mejoras y el suelo del cielo están en `main` desde las 21:28 UTC, con el sí de Nino (`0b9997a` → `78c07b7`). Encima, solo este traspaso y los commits automáticos del EPS.
- **Sin subir, en esta máquina:** rama local `arreglo/seguro-sin-datos` (4 ficheros del motor y sus pruebas, encima de `main`). Espera el sí de Nino: N4.
- **Web** (`CabraSpace-Web`): el correo de avisos está en `main` desde las 22:08 UTC (`f662dc4`), con su sí. La rama local `astroweather-mas-noches` (`47256cb`) sigue sin subir: N8.
- **Archivo** (`AstroWeather-Archive`) y **datos**: no se han tocado a mano. El histórico sigue sin corregir: N7.
- `prueba/linux` (local y en GitHub): pasa la batería en Linux con datos inventados al subir algo a ella. N4 aún no ha pasado por ahí. Las ramas de las nueve mejoras, ya unidas a `main`, están borradas.

### 2. En una pantalla
- **El programa nuevo está en marcha.** Tres pasadas reales en verde. La primera previsión completa (22:30 UTC) tardó 4 min 27 s (las pasadas largas de antes, de 3 min 33 s a 5 min 45 s; el tope son 15), y la web la pinta bien: 89 % esta noche y 97 % mañana, como la anterior; 40 objetos, 9 recomendados; suelo del cielo 22,07. El único trabajo en FALLO es `polvo`, que ya fallaba: el sensor de AstroCamp no manda datos (N9).
- **Qué cambia ya para Nino:** la probabilidad de la noche en curso se corrige con el techo de ahora mismo (`noche_en_curso` en `ahora.json`; el 23-12 a las 21:30 UTC pasó de 87 % a 97 %, con los techos abiertos). La web publicada todavía NO la enseña: la lee solo la rama de N8.
- **Qué NO cambia todavía:** la fórmula del techo publicada es la de antes (`rooflayers.PUBLISHED_FORMULA = "vigente"`). Las nuevas se calculan en la sombra y el examen decidirá: 45 noches como mínimo, 72 de mediana.
- **Los fallos llegan por correo** (decisión de Nino, 23-12): `tools/avisos_astroweather.py` en el repo de la web, cada 3 h. Primera pasada, hacia las 00:37 UTC del 24-12; **sin comprobar** al cerrar.
- **El CloudWatcher saldrá en rojo en un segundo correo**, unas 6 h después del primero, y es falsa alarma: desaparece al corregir el histórico (N7).

### 3. Qué hace cada mejora
| | Mejora | Estado |
|---|---|---|
| 1 | Lectura del CloudWatcher y de la allsky, e histórico corregible desde el crudo | En marcha; el histórico, sin corregir (N7) |
| 2, 3, 6 | Fórmula de capas, viento suave y la misma vara para las dos noches | En la sombra |
| 4 | La noche en curso, corregida con el techo de ahora (`ahora.json`) | En marcha; falta la web (N8) |
| 5 | Más noches | En marcha; hoy no enseña ninguna: ningún plazo pasa la prueba |
| 7 | El examen compara fórmulas y recomienda | En marcha |
| 8 | Satélite como segundo juez | Estudio: no mejora la fórmula de hoy (`docs/satelite_2026-12.md`) |
| 9 | Fuentes calladas, claves que caducan y clones a medias | En marcha; falta la clave de AEMET (N1) |
| + | El suelo del cielo subía solo cada día | En marcha; queda en 22,00-22,07 (réplica: clava 99 de 106 días) |
| + | Correo de avisos | En marcha (web) |
| + | «Seguro para abrir» sin datos sale nulo, no `true` | Listo, sin subir (N4) |

### 4. Comprobado
- Batería en Windows, con N4 dentro: **2.078 pasan, 4 saltadas, 0 fallos** (`python -m pytest -q`; en 134 s repartida en 13 procesos, receta en la ficha `metodo/partir-una-bateria-de-pytest-en-procesos.md` de CabraBase). En Linux, sin N4: 2.055 pasan, 4 saltadas ([pasada](https://github.com/Ninocabra/CabraSpace-AstroWeather/actions/runs/51438997806)).
- N4 contra las puertas de antes, 200.000 casos al azar: la probabilidad no cambia en ninguno; 13.780 pasan de «seguro» a «sin comprobar», y ninguno que cerraba deja de cerrar. En el archivo, desde el 01-09, ninguna hora se quedó sin esos datos (0 de 1.922): es un seguro para el día que falle una fuente.
- Correo: 37 pruebas; 31 roturas a propósito, todas detectadas; ensayo con dos meses de `marcador.json` reales: 14 correos en 58 días (las reglas ingenuas daban 57).
- Revisión de Gemini de N4 y del correo: 7 hallazgos, 6 ciertos y arreglados.
- **Sin comprobar:** un envío real por Gmail.

### 5. Hipótesis refutadas, con su medida
- «El CloudWatcher lleva caído desde el 18-12»: no. Estaba nublado y con los techos cerrados; la lectura vieja tiraba los «nublado». Con el archivo corregido sale al día.
- «La allsky se apaga de madrugada» (M13): no. Se leían sus horas UTC como hora de Madrid; el corte era el amanecer.
- «30 noches bastan para comparar fórmulas»: no. 45 como mínimo, 72 de mediana.
- «El satélite mejora la fórmula de hoy»: no (`docs/satelite_2026-12.md`).
- «Los NaN del archivo pueden dar un falso seguro»: hoy no hay ninguno (0 de 2.966.486 filas); N4 los trata como hueco por si acaso.
- Más antiguas: `grep -n "refutadas" docs/HANDOFF_HISTORICO.md`.

### 6. Pendientes
Los N1-N6 son los 1-6 de la lista anterior de este día; los O1-O9, los 1-9 de octubre.

**Esperan a Nino**
- **N4** ¿Subir «seguro para abrir»? Subirlo a `main` lo pone en marcha: `git push origin arreglo/seguro-sin-datos:main` (si `main` ha avanzado por el EPS, antes `git rebase origin/main`).
- **N7** ¿Corregir el histórico de sensores? Pasos en §7. Quita la falsa alarma del CloudWatcher. Hay que repetirlo al día siguiente.
- **N8** ¿Publicar la web con la noche en curso y más noches? Montaje para mirar en §8.
- **N1** Clave nueva de AEMET (caducó el 05-12): la pone Nino en los secretos de GitHub, sin pasarla por el chat. Después, cambiar `date(2026, 12, 5)` en `scheduler.CREDENTIAL_DEADLINES`.
- **N9** ¿Avisar a AstroCamp de que su sensor de polvo no manda datos desde el 21-11? Su gráfico sale vacío; no es un fallo nuestro.
- **O1** El marcador de aciertos en la web (`marcador.json` ya se publica; la web no lo lee).

**Sin él**
- **N11** La web dice «La cámara no responde», pero la cámara sí contesta (200, 308 kB). Falla el intermediario que la sirve por HTTPS, `images.weserv.nl`: 404, «hostname unresolvable (DNS)», medido el 23-12 a las 22:36 UTC. No lo toca nada de lo subido hoy; no se sabe desde cuándo pasa. Si mañana sigue igual, buscar otra vía (el colector ya lee esa foto en cada pasada) y enseñársela a Nino antes de publicar.
- **N2** Comprobar el correo: `gh run list --repo Ninocabra/CabraSpace-Web --workflow avisos_astroweather.yml`. Bien = verde, «Correo enviado» en el registro y un commit «🤖 Avisos de AstroWeather».
- **N5** `comprobar_sensores.py` no mira las columnas que la corrección no toca en los ficheros NUEVOS del CloudWatcher (en la copia del 23-12, las 451 filas nuevas eran idénticas salvo el veredicto).
- **N6** `pipeline_version` se ordena como texto en `queries.py`: fallará al llegar a la 0.10.0.
- **N10** Nueve PR de Dependabot del 03-12 (#3-#11). `duckdb` 2, `numpy` 2.5 y `pyarrow` 26 cambian de versión mayor o menor: probar en una rama y no mezclar sin Nino.
- **O4** Horas esperadas cortas tras M6 (−1,9 h por noche). **O5** M2, M3 y M4 (piden invierno). **O6** M10, cielo más oscuro (0,13 mag; revisar ahora que el suelo ya no sube). **O7** Retroanálisis en enero (M18). **O8** Salto de escala de ICON, NO VERIFICADO.
- Cerrados: N3 (suelo del cielo), O2, O3 y O9 (el repo es público: Actions ya no gasta minutos).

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

### 8. Para el ojo de Nino
- La web con la noche en curso y más noches, antes y después (N8): `C:\Users\ninoc\Documents\PixInsight\CabraSpace\Astroweather Cabraspace\capturas\para_nino_2026-12-23\antes_despues.png`
- El correo de avisos, con los fallos de hoy: `C:\Users\ninoc\Documents\PixInsight\CabraSpace\Astroweather Cabraspace\capturas\para_nino_2026-12-23\correo_avisos.png`

---

Sesiones anteriores: `docs/HANDOFF_HISTORICO.md`.
