# HANDOFF histórico — CabraSpace AstroWeather

Lo más nuevo arriba. No se lee entero: `grep -n "<etiqueta>"` y se lee esa sección. El estado vigente está en `HANDOFF.md`.
Los enlaces relativos se escribieron para la raíz del repo.

---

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

### Trabajo del 29-12 por la tarde y del 30-12 (sin publicar solo C3)
- **N11** (camara): publicada el 30-12-2026 con el si de Nino. La foto la deja el motor (`webcamera.py`) en la rama `camara` del repo de datos (un solo commit, 2 fotos, cada ~30 min) y la web la lee de ahi. Causa: `images.weserv.nl` ya no acepta el puerto 85 y lo disfraza de fallo de DNS. Web `60d6a73` (v=87), README del repo de datos `6544abf`. Comprobada en ES y EN con dos pasadas reales. Falta ver una foto de noche; en las copias sin `data/` fallan 16 pruebas por falta de datos, no por codigo.
- **C2 y D5** (planetarias grandes en OIII y noches con polvo): **PUBLICADAS** el 29-12-2026 (`dc8bbc2`), pasada forzada en verde y web comprobada. Al unir esta rama vale el texto de C2 de `main`. Bateria con el archivo completo: 2.345 pasan, 2 saltadas.
- **D11** (`test_webexport.py` en Windows con el archivo completo): DuckDB 1.5.5 se cierra a veces con «access violation» tras varios `build()` en el mismo proceso, tambien con el codigo anterior (`33bc310`); una prueba por proceso pasa. No es falta de memoria (68 GB libres). Causa sin buscar; en Actions, las ultimas 100 pasadas en verde.
- **C3** (evolucion de la noche): medido y NEGATIVO, no se publica consejo; estudio en la rama `c3-evolucion-noche`, en `wt-c3-motor`.

Decisiones de Nino abiertas (29-12):
- **D2** (factor 0,20 del OIII frente a la Luna): sin medir, probablemente exagerado; lo usan la lista y los consejos.
- **D3** (permiso de AstroCamp para guardar sus 2 ultimas fotos en un repo publico): **CONCEDIDO**, lo confirma Nino el 30-12-2026.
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

## NUEVE MEJORAS — 23-12-2026 (PC_CABRA, Opus 5.6 coordinando; agentes opus-xhigh por petición de Nino)

### 1. Estado git
- Todo en la rama local `integracion/nueve-mejoras`, salida de `0b9997a`. **Sin subir: falta el sí de Nino.** Subir a `main` es desplegar, y el repo es público: subir la rama ya la publica.
- La web de la mejora 5 va aparte, en la rama `astroweather-mas-noches` del repo de la web. También sin subir.
- El archivo y los datos reales no se han tocado.

### 2. Qué hace cada una
| | Mejora | Estado |
|---|---|---|
| 1 | Lectura del CloudWatcher y de la allsky, e histórico corregible desde el crudo | Hecha; el archivo real, sin corregir |
| 2, 3, 6 | Fórmula de capas, viento suave y la misma vara para las dos noches | Hecha, en la sombra (`rooflayers.PUBLISHED_FORMULA = vigente`) |
| 4 | La noche en curso, corregida con el techo de ahora (`ahora.json`) | Hecha; vista con datos reales el 23-12 |
| 5 | Más noches | Hecha; hoy no enseña ninguna: ningún plazo pasa la prueba |
| 7 | El examen compara fórmulas y recomienda | Hecha; 45 noches como mínimo, 72 de mediana |
| 8 | Satélite como segundo juez | Estudio: no mejora la fórmula de hoy (`docs/satelite_2026-12.md`) |
| 9 | Fuentes calladas, claves que caducan y clones a medias | Hecha; falta la clave nueva de AEMET |

### 3. Comprobado el 23-12
- Batería: **2.043 pasan, 4 saltadas**, sobre `9f138e7`. Después solo cambian un comentario y estos textos.
- Una pasada entera del colector sobre copias, con el archivo sin corregir y corregido: 0 trabajos fallidos. Publicar no tarda más que con `main` en el mismo PC (396-475 s contra 549 s; en el runner son 127 s).
- La corrección del histórico, repetida sobre tres versiones del archivo y también con el suelo del cielo del día siguiente: mismo resultado.
- **En Linux (GitHub Actions), 23-12:** 2.055 pasan, 4 saltadas, y el cerrojo con `fcntl` de `gitclone.py`, con procesos de verdad. Rama publica `prueba/linux` (esta misma mas `.github/pruebas` y `pruebas.yml`), con datos inventados y sin secretos: https://github.com/Ninocabra/CabraSpace-AstroWeather/actions/runs/51438997806
- **No comprobado:** una pasada real del colector en Actions.

### 4. Lo que se creía y no era
- «El CloudWatcher lleva caído desde el 18-12»: no. Estaba nublado y con los techos cerrados; el fallo de la mejora 1 tiraba los «nublado». Con el archivo corregido sale al día.
- «La allsky se apaga de madrugada» (M13): no. Se leían sus horas UTC como hora de Madrid.
- «30 noches bastan para comparar fórmulas»: no. 45 como mínimo.

### 5. Orden para desplegar
1. ~~Subir la rama y pasar la batería en Linux~~: hecho (`prueba/linux`; se puede borrar al desplegar).
2. Juntarla en `main` y mirar la primera pasada: `noche_en_curso` en `ahora.json`, 10 filas en `formula_shadow`, 0 trabajos en FALLO.
3. Corregir el archivo: `tools/rehacer_sensores.py --archivo <archivo> --aplicar`; subir solo si `tools/comprobar_sensores.py` sale con 0. Pasarlo ANTES del push, y repetir todo al día siguiente.
4. La web, después del motor.

### 6. Pendientes
1. Clave de AEMET (la pone Nino) y su fecha en `scheduler.CREDENTIAL_DEADLINES`.
2. Nadie recibe los avisos de `salud`: decidir si van a la web o por correo.
3. ~~`skybackground.fit_epoch_floor` acumula la misma corrección cada día~~: **HECHO** el 23-12 en `integracion/nueve-mejoras` (sin subir). Al desplegar, el suelo queda en 22,07.
4. `gates.py` publica `seguro_para_abrir: true` cuando no hay datos (0 de 422 casos).
5. `comprobar_sensores.py` no mira las columnas que la corrección no toca en los ficheros NUEVOS del CloudWatcher. En la copia del 23-12, las 451 filas nuevas son idénticas a su original salvo el veredicto.
6. `pipeline_version` se ordena como texto en `queries.py`: fallará al llegar a la 0.10.0.

---

## CIERRE 27-10-2026 (PC_CABRA, Opus 5.5 solo; en paralelo, otra sesión hizo M7/M8/M16)

### 1. Estado git
- Motor `main`, todo subido. Cabeza `0b08b1e`.
  - Commits de esta sesión: `53393b0` M13 y `0b08b1e` M9.
  - Commits de la otra sesión: `53e05dd` M7, `ac4d151` M8, `d9fca9c` y `4cf3341` M16.
- Batería: **1299 passed** sobre lo subido.
- Archivo y datos: no se han tocado (solo `pull`).

### 2. En una pantalla
- **Noche 26/27-10: acierto.**
  - Real: despejada (los tres sensores) y techo abierto unas 11 h, 7,8 h de ellas en noche astronómica.
  - Publicado la tarde del 26: Abierto, P = 0,72, todavía con la curva vieja, que se cambió a las 22 UTC.
  - Publicado la víspera: Abierto, P = 0,97.
- **La web ya publica con M1 y M6:** para la noche del 27, P(abrir) = 0,874 y 6,0 h esperadas sobre 10,3 h de noche astronómica.
- **Salud a 13 noches:**
  - misma tarde: acierto 0,85 (BSS +0,39);
  - víspera: acierto 0,92 (BSS +0,66);
  - «siempre Abierto» acierta 0,69.
- **«Curva del techo sin decisión registrada» NO es un fallo.** El runner de las 22:00 del 26 corría `1d1b9a5`, anterior al aprendizaje continuo, y reentrenó la curva sin examen. El primer examen real es el 27 a las 22 UTC.
- **M13: la conclusión de este día quedó REFUTADA el 23-12-2026** (CHANGELOG). La allsky no corta a ninguna hora: sus etiquetas son UTC, las leíamos como hora de Madrid, y el «corte» era el amanecer. Lo que sigue es lo que se creyó entonces:
  - La ventana de verdad pasa a hora local, hasta las 05:00 (`nighttruth.allsky_hour_valid`).
  - El aviso de salud solo salta si el corte cae dentro de esa ventana.
- **M9, aplicado con la opción A, que eligió Nino.** Terciles propios del último año, recalculados cada semana (`seeingterciles.py`, trabajo `seeing_terciles`, fichero `seeing_terciles.json` en el archivo).
  - Hoy: 0,957″ / 1,009″, que reparten las 62 noches en 21/20/21. Antes salía «favorable» 58 de 58.
  - El tercil ordena las noches por el chorro; no mide segundos de arco.

### 3. Hipótesis refutadas (27-10)
- «La allsky se apaga por rocío o exposición»: no. Tampoco «corta a una hora fija del reloj local», que fue la conclusión de este día: refutada el 23-12-2026, era el amanecer con la hora mal leída.
- «Los cortes 1,35/1,90″ son los terciles del modelo»: el seeing previsto va de 0,91 a 1,49″ (domina la constante A, que da 0,90″ sin jet). Esos cortes piden 43 y 63 m/s de chorro, y el p90 es 33.

### 4. Pendientes (misma numeración que el 26/27)
1. **Paso 4, el marcador en la web.** Lo valida Nino.
2. **Mirar en el runner real:**
   - el primer examen de `techo_curva` (27-10, 22 UTC), en `curve_decisions` y en `salud.curva_techo`;
   - el primer `seeing_terciles.json` (pasada desde las 10 UTC) y la etiqueta en la web;
   - ~~que `salud.allsky_corte` diga «corte habitual …»~~ (ese texto ya no existe desde el 23-12-2026);
   - que los sensores salgan del «aviso» del 26-10, que solo tuvo lecturas desde las 20:30.
3. M7, M8 y M16: **HECHOS** por la otra sesión (27-10).
4. Horas esperadas cortas tras M6 (−1,9 h por noche): revisar con más noches.
5. M2, M3 y M4: necesitan invierno.
6. M9 y M13: **HECHOS** (27-10). Queda **M10**, el sesgo del cielo más oscuro, de 0,13 mag.
7. Retroanálisis en enero (M18).
8. Salto de escala de ICON: NO VERIFICADO.
9. Minutos de Actions en noviembre. Desde el 26-10 a las 20:30 hay una pasada cada 30 min, en verde.

### 5. Para el ojo de Nino
- Web: la etiqueta de seeing debe alternar entre favorable, normal y desfavorable después del recálculo de las 10 UTC. Con lo que hay hoy, el 31-10 saldría «desfavorable» (chorro de 30 m/s).
- Informe con M9 y M13 marcados: `C:\Users\ninoc\Documents\PixInsight\CabraSpace\Astroweather Cabraspace\docs\verificacion_2026-10-26.md`

---

## CIERRE 26/27-10-2026 (PC_CABRA, Opus 5.5 coordinando; agentes opus-xhigh, opus-high, sonnet-high; 2 sesiones en la nube)

### 1. Estado git

- Motor (`Ninocabra/CabraSpace-AstroWeather`, `main`): todo subido, cabeza `4d9fd4d`. Commits del día, por orden:
  - `9666e02` M1+M6;
  - las PR #1 (M12) y #2 (M17), fusionadas;
  - `1d1b9a5` M17 medido;
  - `b3fb5e1` aprendizaje continuo 1+2+5;
  - `bc40b73` paso 3.
- Archivo (`AstroWeather-Archive`): subido.
  - `60cc4904`: relleno del fotómetro de octubre.
  - `1834bb99`: relleno de la nota de cada noche (59 noches).
  - Queda sin subir, a propósito, `raw/site=nerpio/source=tess_stars289/`: el crudo del fotómetro no viaja (`archivepush.py`) y se puede volver a pedir.
- Batería del motor: **1263 passed** sobre lo subido.

### 2. Lo que hay que saber en una pantalla

- **Retroanálisis previsto vs. real** (28-08 → 25-10): [docs/verificacion_2026-10-26.md](docs/verificacion_2026-10-26.md), con las mejoras M1-M18 en la sección 10.
  - El veredicto acertaba 36 de 42 noches (0,86), pero publicaba probabilidades bajas: la curva del techo tenía un tope de 0,72 con 0 % de nube.
- **Arreglado y en producción:**
  - **M1:** curva del techo horaria, solo con noche astronómica y sin fuga. Tope 0,72 → 0,89; Brier del veredicto 0,159 → 0,119, con IC que roza el 0.
  - **M6:** la ventana y las horas esperadas, dentro de la noche astronómica.
  - **M12:** el fotómetro rellena sus propios huecos.
  - **M17:** la nube del ECMWF 0,25° cambia de escala el 21-11-2025; medido.
- **El producto aprende solo** ([docs/aprendizaje_continuo.md](docs/aprendizaje_continuo.md)):
  - `nota` (diario): puntúa cada noche en `night_scores`.
  - `techo_curva` (diario): aspirante contra vigente, K = 14 noches, margen 0,02.
  - `nube_curva` (semanal): curva del fotómetro en escala nativa, K = 30, margen 0,0005.
  - `modelo_d1` (semanal): ranking a 1 día, solo registrado.
  - `salud` (cada pasada): bloque en `estado_colector.json` y `marcador.json`.
  - Cada decisión queda en `curve_decisions`.
- **M11, la caída del colector desde el 30-09: CAUSA ENCONTRADA por otra sesión el 26-10** (ver CabraBase/DIARIO). El job de cron-job.org tenía meses `4-9`, así que no hubo citas desde el 01-10. Corregido a las 20:30 del 26-10. Lo no raspado entre el 01-10 y el 26-10 (techo, CloudWatcher, estación) se perdió.

### 3. Mapa de lo hecho

| Bloque | Qué | Dónde |
|---|---|---|
| Retroanálisis | `python -m astroweather.hindcast` (~5 min; `--m1`, `--m6`, `--from-json`) | `astroweather/hindcast.py`, `asof.py`, `docs/verificacion_2026-10-26/` |
| M1 | 2 parámetros por horas, Sol < −18°, nube disponible a las 15 UTC | `roofcalibration.py` |
| M6 | `dark_slot_weights`; las casillas de crepúsculo no cuentan | `ephem.py`, `tonight.py`, `gates.py`, `webexport.py`, `nightview.py`, `dome.py` |
| M12 | `top_up` pide los huecos de los últimos 4 días | `workers/fetch_tess.py` |
| M17 | Informe y herramienta | `docs/m17_nube_total_ecmwf025.md`, `tools/m17_nube_total.py` |
| Aprendizaje 1/2/5 | nota, aspirante contra vigente, salud | `nightscore.py`, `curvecontest.py`, `health.py`, `nighttruth.py`, `skill.py` |
| Paso 3 | `NATIVE_TCC_SINCE`, `nube_curva`, `modelo_d1` | `calibration.py`, `curvecontest.py`, `scheduler.py` |

### 4. Hipótesis refutadas, con su medida (no repetir)

- «El veredicto calibrado bate claramente a las reglas tontas»: acierta 0,86 frente a 0,83 de «siempre Abierto» y 0,88 de «como anoche». Su valor está en ordenar las noches (AUC 0,89), no en el acierto.
- «El fotómetro solo basta como verdad de nubes»: κ = 0,22 contra el CloudWatcher; de 41 horas nubladas para el CloudWatcher, 32 el fotómetro las llamó despejadas. El ECMWF da AUC 0,65 contra el fotómetro y 0,82 contra el voto de los tres sensores.
- «M6 mejora el veredicto»: no cambia ninguna de las 42 noches (Brier +0,003, dentro del ruido). Arregla la ventana y las horas imposibles, no los aciertos.
- «Leer la previsión por `run_utc` da lo que se sabía al publicar»: falso, coincide en el 56 % (42 % en noche astronómica). Hay que reconstruir por `retrieved_at` (`asof.py`).
- «Con la escala nativa la curva del fotómetro mejora mucho»: −0,0022 de Brier fuera de muestra (sep-oct). La ganancia es pequeña y está en el extremo nublado.
- «WeatherNext gana claramente a 1 día»: −0,0035 [−0,0077, +0,0008], dentro del ruido.
- «Con K = 7 noches basta para el examen del techo»: 7 de 37 ventanas no tienen ninguna noche cerrada. Con K = 21 se queda atrás (+0,036).

### 5. Pendientes numerados (por valor)

1. **Paso 4: marcador visible en la web** (repo `CabraSpace-Web`, `Pagina Web/astroweather.js`). Lee `marcador.json` del repo de datos; el formato está en `docs/aprendizaje_continuo.md`. Público: Nino lo valida antes de publicar. Sonnet · high.
2. **Comprobar en el runner real** las primeras pasadas con `nota`, `techo_curva` (examen), `salud` y el push de `marcador.json`. Mirar el log de Actions y `estado_colector.json` del archivo. Cuidado: la primera `techo_curva` en el runner debería decidir «sustituye» (M1 gana por −0,054).
3. **M7** (la fila archivada dice qué curva la produjo), **M8** (`p_despejado` publica P(techo abierto)) y **M16** (elegir por `retrieved_at` en `scoreboard.py` y `queries.py`). Ya no chocan con nada.
4. **Horas esperadas cortas** tras M6: −1,9 h por noche contra horas oscuras de techo (24 noches). La curva es prudente (tope 0,89). Revisar con más noches.
5. **M2/M3/M4**: ICON o una mezcla de modelos, verdad por voto de sensores, capas de nube. Necesitan un invierno de datos.
6. **M9** (terciles de seeing: «favorable» 58 de 58 noches), **M10** (cielo más oscuro, sesgo de 0,13 mag) y **M13** (allsky sin estrellas desde las 03 UTC).
7. **Repetir el retroanálisis en enero** (M18), con noches cerradas de invierno, antes de tocar el umbral del 50 %.
8. **ICON y su posible salto de escala**: NO VERIFICADO.
9. Coste de Actions: unos 30 min más al mes por la pasada diaria de 2 minutos. Vigilar noviembre junto con el reloj nuevo de cron-job.org.

### 6. Para revisión visual de Nino

- `C:\Users\ninoc\Documents\PixInsight\CabraSpace\Astroweather Cabraspace\docs\verificacion_2026-10-26\calendario.png`: noche a noche, previsto frente a real.
- `C:\Users\ninoc\Documents\PixInsight\CabraSpace\Astroweather Cabraspace\docs\verificacion_2026-10-26\m1_curva_techo.png`: curva antes y después.
- `C:\Users\ninoc\Documents\PixInsight\CabraSpace\Astroweather Cabraspace\docs\verificacion_2026-10-26\fiabilidad.png`, `proveedores.png`, `sesgos.png`.
- La web real, cuando el runner publique con M1+M6: la P(abrir) de esta noche debería rondar el 0,89, y las horas esperadas no pueden superar las de noche astronómica.

### 7. Qué puede avanzarse sin él

- Pendientes 2 y 3, y la parte de datos del 6 (M9 se puede re-derivar contra la propia distribución archivada).
