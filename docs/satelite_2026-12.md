# ¿Sirve la máscara de nubes del satélite como verdad de varios años sobre Nerpio?

**Sirve, y mejor que el fotómetro, pero no con nube baja.** Es gratis, sin cuenta, cada 15 minutos desde septiembre de 2020 y ya está bajada desde febrero de 2024. Coincide con el techo con kappa 0,50 en todas las horas; donde también hay fotómetro, 0,57 frente a 0,33 (CloudWatcher: 0,91).
**Si se prevé nube baja y el satélite dice «limpio», el techo solo estaba abierto el 39 % de las horas.** Ahí no vale como verdad. En lo demás, cuando dice «limpio» acierta en torno al 90 %.
**No mejora hoy la fórmula en producción (empatan).** Su sitio es comprobar las estaciones en las que no hubo techo y sustituir al fotómetro allí donde este todavía enseña.

23-12-2026. Herramienta: `tools/estudio_satelite.py`. Todas las salidas: `satelite_2026-12/resultados.txt` (al final, cinco comprobaciones hechas con guiones sueltos, fuera de la herramienta).
Etiquetas: **MEDIDO** (lo he ejecutado yo), **LEÍDO** (en la fuente enlazada), **BUSCADOR** (solo visto en el resumen del buscador, sin abrir la página), **SUPUESTO**.
Todo intervalo es del 95 %, remuestreando noches enteras.

## 1. Lo medido contra el techo y el CloudWatcher

Horas oscuras del 28-08 al 22-12-2026. No se usa la cámara allsky ni el consenso: sus horas archivadas están corridas 1-2 h (aviso del coordinador, no comprobado aquí).

| Mismas 725 horas, 105 noches | Kappa con el techo | Acierto | «Limpio» y estaba cerrado | «Nublado» y estaba abierto |
|---|---|---|---|---|
| **Satélite** | **0,57** [0,42, 0,69] | 82 % | 90 h | 42 h |
| Fotómetro | 0,33 [0,23, 0,43] | 75 % | 163 h | 19 h |
| CloudWatcher | 0,91 [0,85, 0,95] | 96 % | 27 h | 2 h |

- Satélite menos fotómetro: **+0,23 [+0,08, +0,40]**. Contra el CloudWatcher sale lo mismo: 0,62 frente a 0,36, diferencia +0,25 [+0,10, +0,42].
- Como probabilidad (cada noche con una curva ajustada solo con las anteriores): Brier 0,144 y AUC 0,84 el satélite; 0,210 y 0,60 el fotómetro; 0,042 y 0,92 el CloudWatcher. La AUC favorece al satélite porque da una fracción y los otros dos un sí/no; con el satélite también en sí/no, 0,72.
- **Esa tabla favorece a los dos**, porque solo cuenta las horas en que el fotómetro dio dato. En las 852 horas con techo, el satélite baja a **0,50 [0,37, 0,63]** y 78 % de acierto; contra el CloudWatcher, a 0,55. En las 115 horas sin fotómetro apenas acierta más que el azar: 0,17 [−0,02, +0,44].
- Cobertura: el satélite tiene las 1.182 horas; el fotómetro, 1.042.

**Por nube prevista (ECMWF 9 km, la de las 15 UTC):**

| Previsto | Satélite | Fotómetro | Satélite, todas sus horas | Dice limpio → techo abierto | Dice nublado → techo abierto |
|---|---|---|---|---|---|
| Despejado | 0,49 | 0,13 | 0,46 | 93 % de 346 h | 19 % de 16 h |
| **Bajas** | **0,36** | 0,29 | **0,29** | **39 % de 174 h** | 1 % de 88 h |
| Medias | 14 h: muy pocas para concluir | – | – | 83 % de 6 h | 0 % de 10 h |
| Altas | 0,53 | 0,22 | 0,49 | 89 % de 88 h | 37 % de 124 h |
| Todo menos bajas | 0,66 [0,48, 0,79] | 0,20 [0,07, 0,34] | 0,61 [0,46, 0,74] | | |

Las dos primeras columnas son kappas en las mismas horas; las tres últimas usan todas las horas con techo. Con nube baja prevista, la ventaja sobre el fotómetro no se distingue del cero: +0,06 [−0,06, +0,22].

Con nubes altas se pasa: ve cirros con los que el techo abre. Con bajas se queda corto. En `satelite_2026-12/tres_noches.png` se ve por qué: Nerpio cae en el borde de un mar de nubes, y un píxel decide.

**Con Luna y sin ella:** 0,52 [0,32, 0,69] y 0,60 [0,42, 0,76]; los intervalos se solapan. El fotómetro, 0,35 y 0,29. La ventaja del satélite es clara sin Luna (+0,32 [+0,07, +0,55]) y no se distingue del cero con ella (+0,17 [−0,03, +0,35]).

**Controles:**
- Con las noches barajadas el kappa cae a 0,00 [−0,16, +0,18].
- Con muestras de 15 minutos, el mejor acuerdo sale sin desfase, contra el techo y contra el CloudWatcher: los relojes cuadran. Por horas enteras, adelantar el satélite 1 h saldría un poco mejor, sin distinguirse del cero (0,03 [0,00, 0,07]); retrasarlo 1 h es claramente peor.
- La costa del mapa que sirve EUMETSAT, contra la máscara de agua de MODIS, está corrida de media 1,4 km al sur y 1,4 km al este: menos de medio píxel, aunque algunas noches llega a 3-4 km. No lo he corregido.

- **El fotómetro está medido con el suelo de cielo correcto.** Recalculé su verdad con el `sky_floor.json` del archivo (22,068 hoy, con su deriva por años): no cambia ninguna de sus 7.883 horas ni ninguna cifra de aquí. Importaba comprobarlo: sin ese fichero el motor usa 21,71 sin avisar, cambian 113 de las 1.042 horas del otoño y el fotómetro bajaría a 0,23.

**Píxel elegido por geometría, antes de puntuar.** El satélite se ve a 44° del cénit, así que una nube a 6 km sale dibujada 5,8 km al norte. Se usa la media de lo que ve un cono de 45° a 3, 6 y 10 km de altura. Otras seis huellas dan entre 0,50 y 0,55; la elegida es de las más bajas (0,50 en esas 852 h) y no la he cambiado. Incluso la paralaje puesta del revés da 0,55. Solo el círculo de 25 km se separa de la elegida, y por muy poco (0,05 [0,00, 0,11], una de seis pruebas): con un solo otoño, la huella no se puede decidir midiendo.

**¿Y la imagen de niebla nocturna?** Es otra capa pública, hecha para ver nube baja ([receta](https://rgb-satellite-community.github.io/RGB-Composite-Recipes/latest/night-microphysics/), BUSCADOR). Sumada a la máscara mejora algo (kappa 0,47 → 0,54, +0,07 [+0,03, +0,12]), pero con nube baja prevista siguen escapándose 88 de 247 horas. No lo arregla.

## 2. ¿Se porta igual en todas las estaciones?

No hubo techo antes de agosto de 2026, así que comparo con otro satélite, VIIRS (una pasada por noche, píxel de 500 m), de febrero de 2024 a noviembre de 2026:

| Contra VIIRS | Año | Otoño | Invierno | Primavera | Verano |
|---|---|---|---|---|---|
| Satélite (Meteosat), noches con fotómetro | 0,72 | 0,71 | 0,66 | 0,73 | 0,73 |
| Fotómetro, las mismas noches | 0,33 | 0,25 | 0,24 | 0,33 | 0,45 |
| Satélite, todas las noches | 0,71 | 0,72 | 0,61 | 0,73 | 0,75 |

Estable, con el invierno algo peor. **Ojo:** los dos satélites miran en infrarrojo y pueden callar la misma nube baja; esta tabla no prueba que la vean. En las 33 noches en que además hay techo, VIIRS y Meteosat dijeron siempre lo mismo, también en las 6 en que fallaron.

## 3. Lo que decide: ¿enseña mejor?

Curvas ajustadas con nube prevista de 4 modelos y verdad de febrero de 2024 a agosto de 2026, **sin ver nunca el techo**, y examinadas con el techo de este otoño. Brier, menor es mejor:

| Quién enseña | 1 día antes | 2 días | 3 días |
|---|---|---|---|
| **Satélite** | **0,156** | **0,169** | **0,168** |
| Fotómetro | 0,218 | 0,236 | 0,236 |
| El propio techo, noche a noche | 0,167 | 0,181 | 0,177 |

- El satélite gana al fotómetro: 0,062 [0,020, 0,104] a 1 día. Y sin haber visto el techo empata con aprender del techo: 0,011 [−0,004, +0,028].
- **La ventaja es de nivel, no de orden.** La AUC es la misma (0,855 y 0,857). El fotómetro cree limpio el 82 % de las horas y el satélite el 64 %; el techo abrió el 57 %. Si después se corrige el nivel con el techo, satélite y fotómetro quedan iguales.
- Parte de ese buen nivel puede ser compensación: calla nubes bajas y cuenta cirros de más. Nada garantiza que se compense igual en otra estación.
- **La nube total del ECMWF cambió de escala el 21-11-2025** (`m17_nube_total_ecmwf025.md`) y estas curvas mezclan las dos escalas; producción no lo hace. No decide nada: solo con la escala nueva, el satélite gana al fotómetro por 0,070, 0,069 y 0,065 a 1, 2 y 3 días, todas distintas del cero.
- **Contra la curva en producción**, en las noches desde el 27-10 que ella no vio: 0,166 frente a 0,178 a 1 día, 0,183 frente a 0,170 a 2, y 0,181 en los dos casos a 3. **Ninguna diferencia se distingue del cero.**
- **¿Era grave haber entrenado solo en otoño? Poco.** Con el satélite de juez en 2026, una curva enseñada solo con otoños pierde 0,003-0,004 de Brier en invierno, primavera y verano frente a la de todo el año (entre el 2 y el 4 %; solo en primavera se distingue del cero). Las dos curvas aprendieron casi todo con la escala antigua del ECMWF.

## 4. Opciones

Peso y tiempo para 3 años de noches (unas 9.300 horas oscuras). Píxel en Nerpio calculado por geometría.

| Producto | Años y cadencia | Píxel | De noche | Retraso | Bajar 3 años | Licencia y cuenta |
|---|---|---|---|---|---|---|
| **1. Máscara MSG por [EUMETView](https://view.eumetsat.int/geoserver/ows?service=WMS&version=1.3.0&request=GetCapabilities)** (la usada) | Desde 01-09-2020, 15 min (MEDIDO) | 4,4 × 3,1 km; servido a 4,6 × 3,6 | Sí | ~20 min (MEDIDO) | **~12 MB, ~1,7 h** a 4 por hora (de lo MEDIDO: ~0,3 kB y 6,2 imágenes/s) | CC-BY-4.0, producto público sí (LEÍDO, [política](https://www-cdn.eumetsat.int/files/2026-01/45173%20-%20Data_Policy.pdf), art. 4-6). Sin cuenta |
| 2. La misma por [Data Store](https://api.eumetsat.int/data/browse/1.0.0/collections/EO%3AEUM%3ADAT%3AMSG%3ACLM?format=json) | Desde 29-01-2004, 15 min (LEÍDO) | 4,4 × 3,1 km | Sí | Sin mirar | 15 GB: disco entero de 408 kB (LEÍDO en su catálogo) | Igual. Cuenta y [clave](https://classroom.eumetsat.int/mod/resource/view.php?id=17231) (BUSCADOR) |
| 3. Máscara MTG/FCI por Data Store ([0678](https://api.eumetsat.int/data/search-products/1.0.0/os?format=json&pi=EO%3AEUM%3ADAT%3A0678&si=0&c=1&sort=start,time,1), [0800](https://api.eumetsat.int/data/search-products/1.0.0/os?format=json&pi=EO%3AEUM%3ADAT%3A0800&si=0&c=1&sort=start,time,1)) | Desde 24-01-2025, 10 min (LEÍDO) | ~2,9 × 2,1 km | Sí | Sin mirar | No hay 3 años; serían ~185 GB en GRIB2 | Igual que 2. No está como máscara en EUMETView (MEDIDO) |
| 4. [CLAAS-3](https://essd.copernicus.org/articles/15/5153/2023/) de CM SAF | Desde 2004, 15 min (LEÍDO) | 4,4 × 3,1 km | Sí, con probabilidad de nube | Días (LEÍDO) | No averiguado | [Gratis con atribución](https://ewds.climate.copernicus.eu/licences/eumetsat-cm-saf) (LEÍDO). Pedido con cuenta (SUPUESTO) |
| 5. [NWC SAF](https://sci.ncas.ac.uk/swift/pages/nwcsaf-guide) GEO | Programa que ejecuta uno mismo (BUSCADOR) | El del satélite | Sí | – | Exige bajar los canales crudos | Sus páginas no cargaron: licencia y archivo sin comprobar |
| 6. VIIRS [VNP46A2](https://developers.google.com/earth-engine/datasets/catalog/NASA_VIIRS_002_VNP46A2) por Earth Engine | Desde 2012, **1 por noche** (LEÍDO) | 500 m | Sí | ~7 semanas (MEDIDO: llega al 02-11-2026) | 942 noches en menos de 3 min (MEDIDO) | Datos libres. Earth Engine, gratis [solo sin ánimo comercial](https://earthengine.google.com/noncommercial/) (LEÍDO). Acceso ya configurado |
| 7. VIIRS de NOAA en [AWS](https://registry.opendata.aws/noaa-jpss/) | Solo desde otoño de 2026 (MEDIDO) | 750 m | Sí | ~20 min (MEDIDO) | No hay 3 años | Libre, sin cuenta (LEÍDO) |
| 8. MODIS [MOD35](https://ladsweb.modaps.eosdis.nasa.gov/missions-and-measurements/products/MOD35_L2) | Pocas pasadas por noche | 1 km (BUSCADOR) | Sí | Sin mirar | No averiguado | Uso libre (BUSCADOR). No está en Earth Engine (MEDIDO) |
| 9. Mosaico infrarrojo [GMGSI](https://registry.opendata.aws/noaa-gmgsi/) en AWS | Desde 07-2021, 1 h (MEDIDO) | ~8 km (LEÍDO) | Es temperatura, **no máscara** | ~40 min (MEDIDO) | ~68 GB | Libre, sin cuenta (LEÍDO) |
| 10. [GridSat-B1](https://www.ncei.noaa.gov/products/gridded-geostationary-brightness-temperature) | Desde 1980 (LEÍDO), cada 3 h (MEDIDO) | ~8 km | Temperatura, no máscara | 7 meses (MEDIDO) | 43 MB por fichero | Sin registro (LEÍDO) |
| 11. Copias de terceros: [Hugging Face](https://huggingface.co/datasets/jacobbieker/eumetsat-cloudmask-0deg) y Google Cloud (Open Climate Fix) | 2020-2023 la máscara; 2008-2022 los canales (MEDIDO) | El del satélite | Sí | Paradas | 107 GB la primera (LEÍDO) | Sin documentar. No aportan nada sobre la 1 |

Earth Engine no tiene Meteosat, ni MTG, ni MOD35 (MEDIDO: busqué en los títulos de las 1.209 colecciones de su catálogo). De noche, lo útil allí es VIIRS. Planetary Computer tampoco: ninguna de sus 144 colecciones trae Meteosat ni una máscara de nubes nocturna sobre España (MEDIDO en su catálogo).

**Fragilidades de la opción 1:**
- EUMETSAT la define como servicio de visualización: leo el color de la leyenda, no el dato original. Si algún día cierra, la 2 es el mismo producto.
- Si falta una imagen sirve la más cercana **sin dar error**. La herramienta lo detecta: 95 huecos de 15.766 en 2024-2026, y ninguno en los 4.728 del otoño.
- El servicio de 0° tuvo cortes y relevos de satélite en noviembre de 2025 y abril de 2026 ([avisos](https://ospo.noaa.gov/data/messages/2025/11/MSG_20251112_1620.html), BUSCADOR). No encontré fecha de retirada.
- Atribución obligatoria: «Contains modified EUMETSAT Meteosat data [año]».

## 5. Plan

Coste en dinero: 0 €. Los tiempos son de agente, estimados a partir de lo que ha llevado este estudio.

1. **Segundo juez para enero-agosto (recomendado; ~40 min).** Que cada cambio de fórmula se puntúe también con `satelite_2026-12/clm_nerpio_horario.csv.gz` (8.987 horas), por estaciones. Regla: el techo manda donde lo hay, y las horas con nube baja prevista no puntúan. *Hecho cuando* el examen imprime las cuatro estaciones y un cambio que empeore una se ve.
   Falta una pieza: el histórico de previsiones guarda la nube total, no las capas. Sin capas no se pueden apartar esas horas, y hay que decirlo en el resultado.
2. **Quitar al fotómetro de maestro (~40 min).** `cloud_calibration.json` y `cloud_calibration_weathernext3.json` se ajustan con él; la primera solo actúa si falta la curva del techo. Enseñarlas con el satélite. *Hecho cuando* ganan en el examen contra el techo, sin mirar este otoño para afinar.
3. **Mantener la serie: nada en Actions.** El archivo no caduca de un día para otro; basta una pasada manual al mes, de unos 4 minutos en invierno. La segunda orden añade las horas nuevas y conserva las que ya estaban:
   ```powershell
   python tools/estudio_satelite.py fetch --since 2026-12-23 --until 2027-01-23 --db clm.sqlite
   python tools/estudio_satelite.py export --db clm.sqlite --out docs/satelite_2026-12/clm_nerpio_horario.csv.gz
   ```
   Si se quisiera a diario, serían unas 40 imágenes: de 10 a 15 s por día (calculado, no probado en el runner).
4. **No hacer:** tratar satélite y techo como la misma verdad, ni afinar la huella o el umbral con este otoño.
5. **Repetir la sección 1 en abril de 2027**, con un invierno entero de techo. Es lo que dirá si 0,50 era de este otoño.

Nino no tiene que abrir ninguna cuenta. Solo haría falta para las opciones 2 y 3, y hoy no compensan.

## 6. Lo que no se sabe

- Si el acuerdo con el techo aguanta fuera de septiembre-diciembre. La sección 2 lo sugiere; no lo prueba.
- Cuánta nube baja calla en primavera y verano.
- Si la máscara de MTG, con píxel de la mitad de área, vería los bordes que esta pierde.
- La validación nocturna publicada tampoco ayuda: un [estudio de 2025](https://amt.copernicus.org/articles/18/1927/2025/) sobre niebla y estratos con este mismo satélite dice que de noche no pudo medir su acierto (LEÍDO).

## 7. Repetirlo

`live2.parquet` y `hist.parquet` son las tablas de la auditoría de diciembre de 2026 y no están en el repo. Hacen falta pandas y pyarrow (`fetch` funciona sin ellos).

```powershell
python tools/estudio_satelite.py measure --live live2.parquet --sat docs/satelite_2026-12/clm_nerpio_horario.csv.gz --viirs docs/satelite_2026-12/viirs_nerpio.csv
python tools/estudio_satelite.py years --hist hist.parquet --sat docs/satelite_2026-12/clm_nerpio_horario.csv.gz --viirs docs/satelite_2026-12/viirs_nerpio.csv
python tools/estudio_satelite.py train --live live2.parquet --hist hist.parquet --sat docs/satelite_2026-12/clm_nerpio_horario.csv.gz
```

En el CSV: `sat` es la fracción de nube de la huella elegida (0-1), `n_slots` las imágenes de esa hora (4 en otoño de 2026, 2 antes) y `fog_*` los tres canales de niebla (solo ese otoño). Usar 2 imágenes por hora en vez de 4 no cambia nada medible (kappa 0,51 y 0,50).

Contains modified EUMETSAT Meteosat data 2024-2026.
