# CHANGELOG — CabraSpace AstroWeather

La especificación vigente es **`astroweather_cabraspace_v8_SPEC.md`** (solo estado en vigor). Este fichero conserva la historia: qué cambió en cada versión, qué auditorías hubo y qué se verificó. Los documentos v4–v7 se conservan como archivo histórico de consulta (razonamientos completos, fórmulas con contexto, snippets extensos).

| Versión | Fichero | Estado |
|---|---|---|
| v8 (27-08-2026) | `astroweather_cabraspace_v8_SPEC.md` | **VIGENTE** |
| v7 (27-08-2026) | `astroweather_cabraspace_v7_MAESTRO.md` | histórico |
| v6 (27-08-2026) | `astroweather_cabraspace_v6.md` | histórico |
| v5 (26/27-08-2026) | `astroweather_cabraspace_v5.md` | histórico |
| v4 (original) | `astroweather_cabraspace (3).md` | histórico |

---

## 29-12-2026 (6) — D7: las horas de todos cuentan lo que el aerosol quita en el cenit

Publicado el 29-12-2026 con el si de Nino, junto con el texto de la web que explica las horas.

**Que pasaba.** La extincion se contaba respecto al cenit de ESA noche, `10^(-0.8 k (X-1))`: con
calima, un objeto en el cenit rendia lo mismo que en la noche mas limpia.

**El cambio.** La referencia es el cenit del sitio sin aerosol: `10^(-0.8 (k X - k0))`, con
`k0 = total_k(0, elevacion)`. Solo entra el aerosol, el de cada hora y en la linea del filtro (Ha
656,3 nm, OIII 500,7, sin filtro V). La masa de aire no se toca: el Ha sigue ahi con la k de V.

- El exponente es 0,8 en todas las clases: `hourly_yield` ya las trata a todas como limitadas por
  fondo. En un objeto compacto y brillante, limitado por su propia luz, seria 0,4; no se ha cambiado.
- No se cuenta dos veces. Lo que pierde la lista en OIII y sin filtro es justo `aerosol_time_factor`,
  lo que citan los consejos; la regla de "otra noche" solo toca el veredicto, nunca las horas.
- El motivo lo dice: "ya descontado el N % que quita el aerosol", si pasa del 12 %. Y si un objeto baja
  de 0,3 h por la bruma, ya no culpa a la altura ni al cielo.
- Sin AOD (`None`) no se quita nada. El producto nunca pasa `None`: `night_inputs` pone el aire
  supuesto de siempre (0,07) y lo declara; quita un 10 %, como la noche mediana del archivo.
- La traza por hora distingue "aerosol", pero la web no tiene letra para el: se publica como "n", "nada".

**Medido** contra `dc8bbc2` en las mismas 60 noches, 60.416 puntuaciones. Horas (mediana por noche):
x0,75 en las 18 turbias (de 0,43 a 0,85) y x0,91 en las 42 limpias. Por filtro, en turbias: Ha 0,79,
sin filtro 0,75, OIII 0,73. Recomendados por noche: 256 -> 205 en turbias y 376 -> 362 en limpias;
ninguno sube. De los 10 primeros siguen recomendados casi todos (10,0 de media). El top 10 cambia algun objeto en 16 noches (7
turbias) y el n.o 1 en 5. La estimacion de la entrada (5) decia 3: usaba un solo aerosol por noche y el
Ha en V. Con el de cada hora son 11, y con el Ha en su linea, 16; el corte del 10 al 14 es a menudo de centesimas.
El 10-04, M97 deja de ser la n.o 1. Consejos: identicos. Planetarias grandes contra el consejo: 0 choques por
aerosol y 4 por Luna, como antes. Control: con AOD 0, ninguna puntuacion distinta.

**Lo que no se sabe.** Lo que se descuenta es un techo: se supone que el fondo no cambia con el aerosol,
y el fotometro dice que sin Luna baja hasta 0,145 mag (un 13 %). El corte de 1,5 h de "recomendado" es
de criterio y no se ha tocado. Con calima densa sigue sin haber ninguna toma propia que lo compruebe.

## 29-12-2026 (5) — Planetarias grandes con polvo o bruma: la lista y los consejos dicen lo mismo

**Que pasaba.** Con aire turbio (k > 0,25) el consejo de planetarias mandaba las grandes a otra
noche, y la lista recomendaba alguna esa misma noche.

**Quien acertaba.** La lista, casi siempre. 18 noches turbias de 60: el aerosol se lleva en OIII del
11 al 33 % de la luz en el cenit, y con el objeto a 50 grados pide de 1,4 a 2,9 veces mas tiempo.
En 15 el consejo exageraba; "otra noche" era sensato en una por el aerosol (10-04-2026, k = 0,53) y
en dos por la Luna. Con la Luna ese mismo consejo no salta hasta pasar de 10 veces.

**La regla.** Una sola para los dos: el aerosol las deja para otra noche cuando pide lo mismo que la
Luna fuerte que ya cambiaba el plan, 1 mag de fondo o 2,5 veces mas tiempo (`targets.OTRA_NOCHE_MAG`),
en OIII y a 1,3 masas de aire, la mediana de las grandes recomendadas (1,29 en 145 casos).

- Por debajo, el consejo sigue en ambar y dice cuanto tiempo mas piden, a 50 y a 30 grados. Si hay
  Luna lo avisa, y separa las horas sin ella.
- Por encima, la lista baja la planetaria de "recomendado" a "posible" y dice por que. Sus horas y su
  puesto no se tocan. En el archivo son 18 noches de 1.066.
- Las filas de OIII y dual-band, que tambien nombran las planetarias, siguen la misma regla.

**Medido** contra `77edc57`. Consejo "otra noche" por aerosol con alguna grande recomendada: de 16
noches a 0. Por Luna: 4 y 4, sin tocar. Top 10 y n.o 1: iguales en las 60. 60.059 puntuaciones de los
demas objetos: ninguna distinta. 42 noches limpias: consejos y lista identicos. Ningun color cambia.

**La lista peca de optimista, y no solo aqui.** `hourly_yield` cuenta la extincion respecto al cenit de
ESA noche (es asi desde la primera version), y lo que el aerosol quita ya en el cenit no entra en las
horas de nadie. Contarlo en todos daria x0,76 de horas en las noches turbias y x0,91 en las limpias
(medianas), y 206 recomendados por noche turbia en vez de 256; el top 10 cambia en 3 noches de 60. Sin hacer: es decision de Nino.

**Lo que no se sabe.** En 14 de las 18 noches no hay polvo desglosado (anteriores al 27-08-2026) y se
supuso bruma; si todo fuera polvo la regla saltaria en 3 y no en 1. La extincion prevista solo se ha
podido comparar en una noche turbia con tomas propias (07-09-2026, k = 0,25): 0,070 mag medidos entre
esa noche y otra limpia, 0,085 previstos; pero la pendiente con la altura da k = 0,10 en R donde se
preveia 0,18, asi que no cierra. Con calima densa no hay ninguna toma. Las veces suponen que
el fondo no cambia con el aerosol; el fotometro dice que baja hasta 0,145 mag, asi que son un techo.

## 29-12-2026 (4) — Las planetarias grandes, con el filtro de OIII

**Que pasaba.** Toda la banda estrecha se puntuaba con el filtro de Ha (deja pasar el 5 % del fondo),
tambien las planetarias de 2' o mas: Helix, NGC 246, 1360, 1514 y 2371. Con Luna llena la lista las
recomendaba y los consejos de la misma noche decian "otra noche". M27 y M97, puestas a mano,
iban sin filtro.

**El cambio.** Cada objeto lleva su filtro (`Target.line_filter`). El de esas es OIII: 20 % del fondo
(SPEC 2.3), extincion a 500,7 nm y el motivo publicado lo dice. M27 y M97 siguen ya la regla de su
tamanio (banda estrecha, alpha 0,5; M97 tenia 1). Las pequenias y M57 siguen sin filtro. La vista
interna (`nightview`) ya no dice que el OIII "cunde" con Luna.

**Medido** en 60 noches despejadas, contra `33bc310`: 60.059 puntuaciones de los demas objetos,
ninguna distinta. El top 10 cambia en 20 noches, 14 con Luna; el n.o 1, en 13. Las que iban en Ha:
-51 % con Luna de mas del 50 % arriba y -5 % sin Luna, que es la extincion. Las que iban sin filtro
suben con Luna: M27, de 0,60 a 1,78 h de media por noche; M97, de 1,11 a 2,25. Sin Luna, M27 pasa de
2,12 a 3,08 y M97 baja de 6,23 a 5,77: el filtro le suma 1,05 y el alpha le quita 1,51.

**Lo que no se sabe.** El 0,20 del OIII es el respaldo de SPEC, `approximation_quality=low`. Son 1,5 mag
mas de fondo que en Ha; la dispersion sola da de 0,4 a 1,2. Con 0,10 la caida con Luna seria -29 %.
Y el modelo no cuenta la senial que se pierde al pasar de sin filtro a OIII: la subida de M27 es un techo.

**Sin tocar.** Con polvo o bruma los consejos dejan las grandes para otra noche y la lista las sigue
recomendando (17 de 18 noches; antes, 16): la extincion resta poco cuando el objeto esta alto.
Corregido el mismo dia: entrada (5).

## 29-12-2026 (3) — La fase de cada hora, el texto de calima y el halo de la cupula

- `evaluate_night` usaba la fase de media noche para toda la noche, y `predict` la de cada hora: la
  Luna que se restaba no era la sumada. Hasta 0,07 mag en el cenit. Ahora es la misma.
- La calima ya no dice "la Luna molesta mas" (ni en ingles, en la web): el fotometro no lo ve.
- `dome.moon_glow_profile` va tambien con k=0,18, como `skymodel` y `targets`.

## 29-12-2026 (2) — La lista de objetos, sin la extincion de la hora en la luz de la Luna

**El fallo.** `evaluate_night` metia la k de cada hora en la luz de la Luna, y ademas restaba con
ella una Luna cenital que `predict` habia sumado con 0,18. Con calima el cielo salia mas claro de
lo que mide el fotometro.

**Medido** en el cenit, 1.336 h planas con Luna de 397 noches (2024-2026): error mediano 0,157 mag
con 0,18 y 0,178 con la k de la hora (diferencia, IC 95 %: +0,009 a +0,035); con k >= 0,20, 0,135 y
0,172; con la Luna a 8-35 grados, 0,164 y 0,202. Fuera del cenit no hay fotometro: se supone igual.

**El arreglo.** Las dos `moon_brightness` de `targets.py` van con la k de serie. La k de la hora se
queda en la perdida por masa de aire. En 60 noches el top 10 cambia en 5, y siempre un objeto.

## 29-12-2026 — Los consejos de la noche, revisados enteros

**Que fallaba.** El bloque "Que hacer esta noche" juzgaba la noche con UN cielo (la mediana) y
la fase de la Luna. El 28-12 habia 3,8 h sin Luna a 21,75 mag/arcsec² y decia "hoy no" a la
luminancia y al OIII. Ademas:

- Planetas mal situados: `get_body(...).icrs` traslada al baricentro. Venus, 93° de error; se
  publicaba "Venus 70°" con el planeta de dia. Tambien se dibujaban mal en la cupula.
- Humedad, rocio y viento salian del sensor en el momento de publicar, tambien para maniana.
- El polvo se trataba como humo (es casi neutro), el IR hablaba de bandas que un CMOS no ve, y
  "despejado 2 h" valia para recomendar un transito de 4.
- El viento en altura (el seeing) y el AOD salian de una fila AL AZAR entre modelos con la misma
  etiqueta de pasada: con los mismos datos, 8,9 a 9,5 m/s segun la ejecucion, y el 29-12 cambio
  de seeing "favorable" a "normal". 3,2 m/s de mediana entre empatados, 9 en el p90.

**Que hace ahora.** Cada regla se aplica por separado a las horas con Luna y sin ella y dice
CUANDO, con la hora de Nerpio. El titular empieza por ahi. Polvo y humo dan consejos distintos.
Transitos y variables miran el claro seguido. Rocio, viento y humedad son la prevision de esa
noche sin su sesgo de 30 dias (`queries.night_surface`), y el sensor solo cuenta con la noche en
curso. El empate de modelos lo gana siempre el ECMWF (`queries.JET_ORDER`, `AOD_ORDER`).

Noche nublada: por debajo del 15 % (`NOCHE_PERDIDA`) dice que no se cuente con ella, y nombra que tirar si
abre un rato; antes, "plan corto y tomas cortas" con un 0 %.

**Medido.** Error mediano en 101 noches (67 en rocio y viento): humedad, de 16 puntos (sensor de
mediodia) a 7; margen de rocio, sesgo de +3,6 °C a error de 1,2. Desempate: 4 noches de 124
cambian de tercil. Barrido de 56.160 noches sinteticas sin contradicciones entre filas.

**Refutado, no repetir.** Usar la extincion prevista de la noche en `mag_cenit_*`: contra el
fotometro (835 h con Luna, 409 noches) el error mediano sube de 0,189 a 0,210 mag, y con Luna
gruesa y k >= 0,22 de 0,187 a 0,254. Se queda la k de serie.

**Queda.** Las planetarias grandes se puntuan con el filtro de Hα y emiten sobre
todo en OIII. Ningun consejo cuenta como cambian el seeing y la transparencia dentro de la noche.

## 23-12-2026 (4) — El suelo del cielo subia solo

**El fallo.** `fit_epoch_floor` mide cada dia el sesgo del modelo y se lo restaba al suelo
que habia escrito la vispera. Desde el 30-08-2026 el modelo ya no usa ese numero, sino la
serie por fechas, asi que restar no cambiaba el sesgo del dia siguiente: la misma correccion
(0,01-0,04 mag) se sumaba cada dia. Al pasar de 22,5 el lector la rechazaba, entraba la
constante 21,71 y vuelta a empezar. Caidas de 0,78 el 02-10, el 12-11 y el 14-12.

**El arreglo.** Se resta al suelo que USO el modelo en esas horas. Medir dos veces lo mismo da
lo mismo. Y un suelo imposible no se escribe: se queda el anterior y sale un aviso.

**Medido** (107 ajustes, 30-08 a 22-12, sobre una copia del archivo): publicado, de 21,73 a
22,52; con el arreglo, de 22,00 a 22,07, y 0,003 de cambio diario como mucho. La replica del
calculo viejo clava el historial en 99 de 106 dias (0,002) y repite las tres caidas.

**A que afectaba.** Solo al rendimiento de los objetos (`targets.py`): la puntuacion mediana
iba de x0,68 (suelo en 22,49) a x1,28 (en 21,73; x1,35 con Luna llena). El orden de los diez
primeros casi no cambiaba, pero si el veredicto: el 23-12, con Luna llena, «recomendado» habria
salido en 0 objetos o en 13, segun el dia del ciclo, y con el arreglo en 6. No tocaba la
probabilidad de abrir ni la verdad de nubes, que leen la serie.

**La misma trampa en la serie** (la vio la revision externa): `fit_floor_series` restaba al suelo del
centro de la ventana, y repetirla movia el ultimo punto de 22,10 a 21,94 en ocho vueltas. Con la
media de los suelos usados, 0,000. Solo se ha lanzado una vez, a mano: la serie guardada no cambia.

De paso, `fit_epoch_floor`, `fit_floor_series` y `photometer_bias` leen el suelo del archivo que
se les pasa (`root`) y no el de `data/`. Tests: `tests/test_suelo_del_cielo.py`.

---

## 23-12-2026 (3) — El examen compara fórmulas distintas, y recomienda

**Cambio.** `formulacontest.py`: un registro de fórmulas del techo y dos exámenes. El
reajuste de cada una contra ella misma (la de capas, en el trabajo `formulas_ajuste`; la
vigente sigue en `techo_curva`, con la misma regla) y, aparte, si conviene PUBLICAR otra
(`formula_examen`): solo con lo que archivó la sombra, 45 noches como mínimo y 3,25 errores
estándar. **Recomienda, no cambia nada**: la frase sale en `salud.formulas.examen` y en
`curve_decisions`. La sombra se puntúa ahora también hora a hora (`night_scores.shadow_json`).

**Medido** (simulación con 51 noches reconstruidas): con dos fórmulas iguales recomendaría
cambiar en falso el 0,5-9 % de los años; una mejora como la de capas se ve en 72 noches de
mediana, 323 si es la mitad. Este otoño no la habría recomendado ningún día. Las 53
decisiones registradas de la curva vigente salen iguales. `docs/aprendizaje_continuo.md`,
sección 5. Tests: `tests/test_examen_formulas.py`.

---

## 23-12-2026 (2) — Más noches, medidas y a la espera, y dos defectos de `noche.json`

**Cambio.** Con la fórmula de capas encendida (hoy no lo está), cada noche dice lo fiable que
es su antelación (`fiabilidad`) y `noche.json` gana `noches_siguientes`: noches ligeras, solo
de los plazos con pericia demostrada. **Hoy sale vacía: ninguno pasa.**

**Medido** (17-09 a 21-12, prequencial, intervalos por bloques de noches seguidas): a 2 días
acierta 69 de 80 noches contra 59 de decir siempre «abre», +0,125 [−0,025, +0,275]: se queda
en la puerta. A 3 días, 66 de 79 contra 58; a 4, 63 de 78 contra 57. El mismo día y la víspera
sí pasan.

**Arreglado, con cualquier fórmula.** El plan B de la nube firmaba con el modelo que no
era, podía publicar la nube cruda de WeatherNext y se leía a sí mismo. Y faltaba la cita
de Open-Meteo (CC BY 4.0). Con `vigente` nada más cambia: 29.857 valores iguales, 0
distintos. Informe: `docs/mas_noches_2026-12.md`. Tests: `tests/test_mas_noches.py`.

---

## 23-12-2026 — La fórmula de capas, en la sombra

**Cambio.** Una fórmula nueva para P(techo abierto): nube baja, media y alta de cuatro
modelos, lluvia y viento, ajustada contra el techo (`rooflayers.py`). NO se publica: el
interruptor `rooflayers.PUBLISHED_FORMULA` sigue en `vigente` y `noche.json` sale igual
salvo los campos nuevos `formula`, `formula_aviso` (cada noche) y `confianza.formula`,
`confianza.formula_capas`. El trabajo nuevo `sombra` archiva las dos fórmulas para las
noches 0 a 4 en `formula_shadow`, y la nota diaria las puntúa (`salud.formulas`).

**Medido** (27-10 a 22-12, prequencial, contra lo publicado): hora a hora el mismo día,
Brier 0,093 contra 0,141 (−0,048 [−0,088, −0,014]). Por noche y la víspera sale mejor,
pero dentro del ruido. Informe, límites y cómo se enciende:
`docs/formula_capas_2026-12.md`. Tests: `tests/test_formula_capas.py`.

---

## 23-12-2026 — La noche en curso: la previsión corregida con el techo de ahora

`noche.json` se rehace cada 6 h; el techo se lee cada 30 min. `nowcast.py` mueve la
probabilidad horaria publicada hacia el último estado del techo, con un peso que se
apaga en 2,6-3,2 h, y `webpublish.publicar_ahora` lo saca en `ahora.json` como
`noche_en_curso` (`null` de día; sin la clave si el cálculo falla). Fuera de muestra
(54 noches, 27-10 a 22-12) el Brier baja 0,067 a media hora, 0,051 a 1 h y 0,032 a
2 h, y no empeora a ninguna distancia. Las puertas de seguridad siguen cerrando.
Si falta un dato (el techo, el «Safe/Unsafe», la previsión de alguna hora) no corrige
y lo dice en `motivo`: ningún valor de repuesto.
Formato, examen y límites: `docs/noche_en_curso_2026-12.md`.

Si la página llega sin techos se usa la última fila del archivo, juzgada como una lectura en
vivo: con su cuenta (1 de 18 no es «abierto») y sin cruzarla con un «Safe» de más de 5 min
después. `sensores` gana para eso `techos_abiertos_archivo` y `techos_total_archivo`.

---

## 23-12-2026 — Dos sensores mal leidos desde agosto, y M13 refutado

**CloudWatcher.** `to_rows` hacia `veredicto_del_sensor or veredicto_del_log`: un
"nublado" del sensor (`False`) caia al log y se guardaba nulo, o despejado si el log
lo decia. Ahora manda el sensor y el log solo responde cuando el sensor calla
(`scrape_astrocamp._clear_flag`). En el archivo: 430 nublados perdidos y 21
invertidos. Ademas, la frescura de una lectura se juzga a la hora de la recogida, no
a la del reloj, para que releer el crudo de lo mismo que se leyo en vivo.

**Allsky.** Sus etiquetas `HH:MM:SS` son UTC, no hora de Madrid. Medido en 526
recogidas con crudo: la ultima etiqueta cae 0-47 s antes de la recogida en UTC, y
7.200 / 3.600 s despues leida en hora local (verano / invierno). Todo estaba guardado
2 h antes de su hora en verano y 1 h en invierno, y 33.603 filas, un dia en el futuro.
Si el servidor cambiase de huso, `fetch_allsky._timestamps` lo rechaza en vez de
fechar mal (el crudo ya esta guardado).

Una falsa alarma sale de aqui: del 19 al 22-12 el CloudWatcher daba 0 lecturas al dia
y `salud` lo ponia en rojo. No estaba caido: 152 lecturas, todas nubladas, con los
techos cerrados. Con el archivo corregido sale `ok`.

**M13 queda refutado.** La camara no "para a su hora del reloj local": el corte era el
amanecer, leido antes de su hora, y el salto del 25-10 era nuestro cambio de hora. Con
las horas bien, las 159 horas de noche cerrada que se tiraban valen lo mismo que las
demas (kappa 0,541 contra 0,560 con el CloudWatcher; 0,545 contra 0,578 con el techo).
Fuera `allsky_hour_valid`: la acota la noche cerrada. `salud.allsky_corte` conserva sus
claves, pero ya no perdona ningun corte "habitual"; con el archivo corregido no habria
avisado ninguno de los 110 dias del 05-09 al 23-12 (maximo, 2 noches de 7). El umbral de
100 estrellas se vuelve a medir y no se cambia (`nighttruth.ALLSKY_CLEAR_STARS`).

**El historico.** `tools/rehacer_sensores.py` lo rehace desde el crudo (en seco salvo
`--aplicar`; se puede repetir) y `tools/comprobar_sensores.py`, que no comparte codigo
con el motor, lo comprueba. Medido sobre una COPIA del archivo del 23-12:

| | antes | despues |
|---|---|---|
| CloudWatcher, horas de noche cerrada (nubladas) | 738 (180) | 846 (292) |
| allsky, horas de noche cerrada (nubladas) | 808 (215) | 1.002 (285) |
| kappa contra el techo: CloudWatcher | 0,875 | 0,918 |
| kappa contra el techo: allsky | 0,532 | 0,575 |
| kappa contra el techo: consenso | 0,674 | 0,741 |
| voto de la noche igual a "el techo abrio" | 88 de 97 | 91 de 100 |

Se rehace la nota de 110 noches de 116 y 10 cambian de voto. No cambian ni el fotometro
(0 noches), ni lo publicado, ni sus aciertos (se miden contra el techo), ni las curvas
(se ajustan con el fotometro y el techo).

**El suelo del cielo viaja con su archivo.** `observed_clear_hours(root=...)` leia las
medidas de `root` y el suelo, siempre, de `data/sky_floor.json`; sin ese fichero caia
callada a la constante 21,71 (el archivo mide 22,06). En una copia del repo sin `data/`,
la primera version de la herramienta movio asi el fotometro de 44 noches. Ahora el suelo
sale de `root`, la constante se avisa en el log, y `rehacer_sensores.py` usa el fotometro
de control: si falta el suelo o lo recalculado no da lo que dice cada nota, se niega
antes de escribir. En produccion los dos sitios son el mismo y nada cambia.

**La puerta antes de subirlo.** El comprobador solo miraba si lo guardado cuadra con el
crudo: con la allsky entera borrada decia "todo cuadra". Ahora compara ademas con el
commit de partida del archivo (el ultimo comun con el remoto; `--desde` pone otro) y sale
1 si falta una sola fila de las que habia, tenga crudo o no, o si una fila de la allsky
lleva una version que los lectores no cuentan. Lo que ya faltaba se dice y no es un fallo:
6 capturas de la allsky y 14 lecturas del CloudWatcher.

**Mientras el archivo no este corregido**, las filas de la allsky anteriores a la 0.3.0 no
cuentan (`nighttruth.ALLSKY_DATED`): ni en la verdad de la noche ni en
`salud.allsky_corte`, que si no daria un aviso falso (4 de 7 noches el 09-12) y dice
cuantas noches deja sin mirar.

**Que cifras viejas quedan tocadas.** Las que usan la allsky o el consenso en
`docs/verificacion_2026-10-26.md` y `docs/m16_curva_fotometro.md`. En el periodo del
primero (28-08 a 25-10) entran 94 horas de consenso, salen 52 y 5 cambian de signo,
sobre 356. No se han recalculado: `hindcast` ya no corre con el archivo de hoy ("hay
varias curvas de WeatherNext").

**Sin tocar, por dudoso.** La franja de AstroCamp puede quedarse en "Cloudy" con el
cielo ya frio: 45 de las 451 lecturas corregidas tienen el cielo por debajo de -18 C, y
32 de ellas coinciden con 100 estrellas o mas. Se guarda lo que dijo el sensor.

Tests: `test_allsky.py`, `test_scrape_astrocamp.py`, `test_rehacer_sensores.py` y
`test_m13_allsky_hora_local.py` (reescrito: fijaba la conclusion equivocada).

---

## 27-10-2026 (3) — M9: los terciles del seeing salen del propio modelo y se recalculan solos

**Medido.** El seeing previsto va de 0,91" a 1,49" en 62 noches (26-08 a 26-10):
lo domina la constante de capa limite (0,90" con jet nulo) y el chorro solo
anade 0,11" a 20 m/s y 0,39" a 40 m/s. Los cortes fijos 1,35"/1,90" pedian un jet
de ~43/~63 m/s, que no hubo ninguna noche: "favorable" 58 de 58.

**Cambio (opcion A, decidida por Nino).** `seeingterciles.py`: cada noche se resume
como el seeing de la mediana del jet de sus horas de noche (19-05 UTC) y los cortes
son los percentiles 33,3 y 66,7 del ultimo anio. Trabajo semanal `seeing_terciles`
(desde las 10 UTC), guardado en `seeing_terciles.json`, que viaja al archivo
(`archivepush.LOOSE`, `colector.yml`). `seeing.current_terciles()` lo lee; con el
fichero ausente, raro o con menos de 30 noches, vuelven los cortes fijos de
respaldo. Hoy: 0,957"/1,009" -> 21 favorables, 20 normales, 21 desfavorables en las
62 noches pasadas. Aviso honesto: entre los dos cortes hay 0,05"; el tercil
ORDENA las noches por el chorro, no mide segundos de arco (sin FWHM local). En
invierno, con mas chorro, los cortes subiran solos a medida que entren noches.
Los tests fijan los cortes de respaldo (`conftest._terciles_fijos`) para no
depender del fichero de cada PC. Tests: `tests/test_m9_terciles_seeing.py` (8).

## 27-10-2026 (2) — M13: la allsky va por el reloj de Espana

> **REFUTADO el 23-12-2026** (ver esa entrada): no era el horario de la camara, era
> nuestra lectura de sus horas. `allsky_hour_valid` ya no existe.

**Causa medida.** La allsky de AstroCamp deja de dar estrellas cada madrugada a
una hora del RELOJ LOCAL: en 45 noches limpias (02-09 a 25-10) el corte cae entre
las 04:54 y las 06:13 locales (mediana 05:26), y el 25-10, con el cambio de hora,
salto de las 03:44 a las 04:49 UTC (una hora justa en UTC, ninguna en el reloj).
No es rocio ni exposicion: es su horario. La ventana de verdad era fija en UTC
(19-02) y desde el cambio de hora tiraba la casilla de las 03 UTC, que tuvo 332 y
410 estrellas las dos primeras noches.

**Cambio.** `nighttruth.allsky_hour_valid`: vale la casilla que termina a las
05:00 locales (Europe/Madrid) o antes; el principio lo sigue poniendo la noche
cerrada. Sustituye a `ALLSKY_HOURS` (tambien en `hindcast`). En verano da lo
mismo que antes; en invierno entra la casilla de las 03 UTC (y la de las 18 UTC
cuando ya es noche cerrada). El aviso de salud `allsky_corte` deja de saltar por
el corte habitual y solo avisa si la camara se apaga DENTRO de esa ventana
(`noches_con_corte_temprano`, `hora_corte_local`; desaparece `hora_corte_utc`).
Tests: `tests/test_m13_allsky_hora_local.py` (6, los 6 en rojo con el codigo
anterior).

## 27-10-2026 (2) — M16 en la curva del fotometro: entrenar y examinar con lo publicable

Detalle, tablas y noches: `docs/m16_curva_fotometro.md`; herramienta
`tools/m16_curva_fotometro.py` (solo lee el archivo, ~1,5 min).

**El cambio.** `calibration.training_rows` lee la prevision VIVA del modelo
(`ecmwf_ifs025`; ICON cuando lo pide `modelo_d1`) por recogida: su alcance d es
lo que habia a las 15 UTC de d dias antes de la noche (`asof.AsOf.issued`, via
la funcion nueva `calibration.live_rows_issued`), no la ultima recogida de la
etiqueta con `lead_h // 24`. El retroanalisis sigue entrando por su nombre y el
corte de escala de M17 vale tambien para lo vivo. Una fila viva sin
`retrieved_at` ya no entra (en el archivo real no hay ninguna). El examen
`nube_curva` (`curvecontest.cloud_duel`), `modelo_d1` y `simulate_cloud` lo
heredan sin tocarlos: puntuan con las mismas filas (`model_rows`). WeatherNext
no cambia (sus filas llevan su pasada y no varian entre recogidas: 0 de 75.888).

**Medido antes de cambiar** (archivo `0e365e96`):
- Control: la nube cambia en 1.777 de 2.357 pares vivos (mediana 8 puntos, p90
  51); la recogida de la vista es mas reciente que el corte en el 96 % de los
  pares de cada alcance, y el "1 dia" de una hora de madrugada se recogio 3 h
  antes de la hora (p10).
- El examen del 26-10 23:31Z, reproducido exacto con la vista (-0,00239
  [-0,00492, +0,00017], la misma aspirante a 4 decimales), decide lo mismo por
  recogida: sustituye, -0,00223 [-0,00462, +0,00019]. Examen dia a dia del
  28-09 al 27-10: la misma decision 29 de 30 dias (el 09-10, en el filo del
  margen, cambia).
- Fuera de muestra (prequencial semanal 01-09 -> 25-10, nube de las 15 UTC), la
  curva por recogida contra la vieja: +0,00015 [+0,00002, +0,00030] contra el
  fotometro (el mismo +0,00016 con la nube barajada: es nivel), +0,00005 contra
  el consenso, -0,00002 contra el voto de la noche, -0,00021 [-0,00041, -0,00003]
  contra el techo. Como mucho 0,0026 de P(despejado) en una noche.
- Control en rojo: una fuga perfecta (la nube viva = la verdad) sale peor por
  +0,0034 [+0,0016, +0,0055]; la fuga maxima real (la recogida justo antes de
  la hora) no se ve (-0,00038 [-0,00080, +0,00002]). La fuga SI se ve en la
  evaluacion: la misma curva puntuada noche a noche con la nube de la vista
  parece mejor contra el fotometro por 0,0066 [+0,0017, +0,0127].
- Arrastra: `modelo_d1` (archivo local, 1.438 h) ECMWF a 1 dia 0,1150 -> 0,1172
  y WeatherNext -0,0035 -> -0,0046 [-0,0091, +0,0002] contra el ECMWF; M17
  sep-oct nativa contra vigente -0,0022 -> -0,0019 [-0,0037, -0,0002].

**La curva de produccion NO se ha tocado**: entra por el examen semanal. Tests:
`tests/test_m16_curva_fotometro.py` (5; cuatro vistos en rojo con el codigo
anterior: la vista daba al examen un Brier de 0,78 donde lo publicable da 0,03;
el quinto, el corte de escala de lo vivo, es una guarda);
`test_curva_fotometro.py` y `test_backfill_history_models.py` actualizados (sus
filas vivas llevan ahora `retrieved_at`).

## 27-10-2026 — M7, M8 y M16 del retroanalisis (`docs/verificacion_2026-10-26.md`, seccion 10)

**M7. La fila archivada dice que curva la produjo.** `workers/archive_prediction.py`
cargaba la curva del FOTOMETRO y archivaba su version en todas las filas, aunque
desde el 04-09 esta noche saliera de la curva del techo y desde el 25-09 la
siguiente de la de WeatherNext. Ahora la curva la dice `tonight.report`, que es
quien la elige (`NightReport.curve_model`, `curve_fitted_at`, junto a
`cloud_truth`), y cada fila del modelo `astroweather` lleva tres columnas nuevas
del esquema: `curve_truth` ("techo" | "fotometro"), `curve_model` y
`curve_fitted_at`; `provider_model_version` pasa a nombrar la curva usada
(`astroweather/<modelo>@<fitted_at>`). Compatibilidad: lo archivado antes no
tiene las columnas y sale nulo (`union_by_name`); un archivo en el que aun no
hay ningun fichero nuevo ni siquiera las tiene, y quien las lea pregunta antes
con `queries.has_column` (lo hace `hindcast.Data.ours`).
`hindcast.Curves.classify` LEE el regimen cuando la fila lo trae y solo lo
reconstruye para las filas viejas. Tests: `tests/test_archive_prediction.py`
(6 nuevos, vistos en rojo con el codigo anterior).

**M8. `p_despejado` no siempre es P(despejado).** Desde el 05-09 el numero de
esta noche sale de la curva del techo (P(techo abierto)); el de la siguiente,
de la de WeatherNext (P(cielo despejado)). `p_despejado` NO se renombra ni se
quita: la web publica lo lee (`Pagina Web/astroweather.js`, `nubeHora`, como
`1 - p_despejado` cuando no hay nube cruda). Cada hora lleva al lado
`p_techo_abierto` o `p_cielo_despejado` segun la `verdad_terreno` de su noche
(el otro, nulo), y el JSON publica una vez `campos_hora` con el significado de
los cuatro campos de probabilidad. Tabla en el README («Donde sale el
producto»). Grep en `Pagina Web`: solo `astroweather.js:639` lee
`p_despejado`, y nada recorre las claves de la hora; los campos nuevos no
rompen nada. Tests: `tests/test_webexport.py` (4 nuevos, vistos en rojo).
Sobre el archivo real (`webexport.build(root=AstroWeather-Archive)`, noches
27 y 28-10, las dos con la curva del techo): 30 horas, `p_despejado` =
`p_techo_abierto` en todas. La rama de WeatherNext (`p_cielo_despejado`) solo
la cubre el test: el archivo local no tiene WeatherNext despues del 06-10.

**M16. Lo que se sabia a las 15 UTC, por `retrieved_at`.** `asof.py` es ahora
el unico sitio de la regla: `ISSUE_CUTOFF_HOUR_UTC` (se muda desde
`roofcalibration`, que la reexporta), `night_of`, `issue_cutoff`,
`AsOf.issued(hora, d)`, `AVAILABLE_AT_SQL` (recogida; WeatherNext, pasada + 7 h)
y `raw_ensemble_asof` (media del EPS por recogida; `hindcast.Data.eps_asof` la
usa). Quien lo usa:
- `scoreboard.cloud_scores`: los modelos vivos de Open-Meteo y la media del EPS
  se puntuan por recogida (alcance d = lo que habia a las 15 UTC de d dias antes
  de la noche), no por `lead_h // 24` de la vista. La media del EPS sale aparte
  (`ecmwf_ifs025_eps`): antes se promediaba con el determinista en la misma fila.
  WeatherNext, los retroanalisis y `astroweather` siguen saliendo de la vista
  (sus etiquetas si son su pasada). Sobre el archivo real, ECMWF 0,25 crudo
  contra el fotometro: D0 Brier 0,2247 -> 0,2557 y AUC 0,702 -> 0,659; D1
  0,2208 -> 0,2836. La vista mezclaba la recogida de la noche y la media del
  EPS: el marcador vivo era optimista. Las filas que no pasan por recogida
  (WeatherNext, `astroweather`) salen identicas: el control.
- `queries.connect(as_of=...)`: la vista `forecasts` solo ve lo disponible en
  ese instante (misma `AVAILABLE_AT_SQL`). Sin `as_of`, igual que antes.
- `roofcalibration.hourly_pairs`: ya elegia por recogida desde M1 (26-10); ahora
  pregunta con `AsOf.issued`. **La curva del techo NO cambia**: sobre el archivo
  real, los 275 pares hora-nube-techo salen identicos antes y despues (y las
  cinco series crudas de `asof` y la del EPS, identicas entrada a entrada).
  Control de que la comparacion discrimina: con la vista deduplicada (el metodo
  de antes de M1, `hindcast._legacy_roof_pairs`) cambia la nube en 155 de esos
  275 pares. No hacia falta interruptor: no hay cambio de curva que medir.
Fuera, a proposito: `calibration.training_pairs` (la curva del fotometro) mete
la prevision VIVA del ECMWF por la vista con `lead_h // 24` (dias 1-5): tiene
el mismo defecto, pero cambiarlo mueve la curva del fotometro y pasa por el
examen `nube_curva`; queda como pendiente con su medida por hacer. Tests:
`tests/test_m16_retrieved_at.py` (7, vistos en rojo con el codigo anterior: el
marcador daba D0 Brier 0,0025 -la recogida de las 23 UTC- donde toca 0,64).

## 26-10-2026 (2) — La curva del fotometro se reentrena sola, en su escala, y solo entra si gana

Paso 3 del aprendizaje continuo. Detalle y tablas: `docs/aprendizaje_continuo.md`,
seccion 4; M17 marcado como aplicado (opcion B) en `docs/m17_nube_total_ecmwf025.md`.

**Escala (M17, opcion B).** `calibration.NATIVE_TCC_SINCE = 2025-11-21`:
`training_rows` / `training_pairs` solo usan pasadas del ECMWF 0,25 con
`run_utc` desde el dia en que Open-Meteo empezo a guardar la TCC nativa. Entra
tambien la prevision VIVA del mismo modelo (alcance `lead_h // 24`, dias 1-5):
el retroanalisis no crece y sin ella reentrenar no aprenderia nada. Pares:
33.799 (retroanalisis desde 2024-02, mezclado) -> 10.357 (271 noches). Fuera de
muestra (deja-un-mes-fuera nov-2025 -> oct-2026, IC90 por noches): en
sep-oct 2026, donde la vigente del 30-08 tambien esta fuera de muestra, la
nativa gana por -0,0022 [-0,0041, -0,0003]; en el anio entero contra la
mezclada no se distingue (+0,0013 [-0,0004, +0,0031]). La ganancia es la
calibracion del extremo nublado (90-100 % de nube: observado 62,8 %, nativa
63,6 %, vigente 58,6 %). La verdad sigue siendo el fotometro: M3 (voto de los
tres sensores) pendiente, el consenso solo existe desde el 29-08.

**Aspirante contra vigente para esta curva** (`curvecontest.cloud_duel`,
trabajo `nube_curva`, SEMANAL desde las 10 UTC). K = 30 noches con fotometro
(la menor con horas nubladas en todas las ventanas de la simulacion del 01-03
al 26-10: con 7 y 14 hay examenes sin ninguna) y margen 0,0005 de Brier (p90
del ruido de reajuste con K = 30; con margen 0 la curva cambiaba 66 veces en
240 dias, con 0,0005, 7). Reservar cuesta +0,001 de Brier la noche siguiente
contra reajustar a ciegas. Semanal porque examinar cada dia da lo mismo
(0,1178 contra 0,1179, 7 cambios en ambos) y el trabajo cuesta 19 s (27 s con `modelo_d1`). La misma
funcion examina la curva de WeatherNext; hoy dice `sin_examen` (sus datos
acaban el 05-10, M14) y no toca nada. **Con el archivo de hoy**: `sustituye`
(nativa contra la vigente del 30-08, -0,0024 [-0,0049, +0,0002] en 30 noches). **Controles en rojo**
sobre las mismas noches: la mezclada (+0,0020), la pendiente al reves (+0,170)
y una curva plana a 0,99 (+0,016) salen rechazadas; en los tests, ademas, una
escala aplastada sintetica, y los tests se vieron fallar quitando el corte y
forzando el examen a aceptar.

**Modelo a 1 dia** (`curvecontest.rank_d1`, trabajo `modelo_d1`, semanal).
Deja-un-mes-fuera con la curva de cada modelo sobre las mismas horas: 1.438 h,
200 noches (02 a 10-2026). WeatherNext 0,1115, ECMWF 0,1150, ICON 0,1159;
WeatherNext -0,0035 [-0,0077, +0,0008] contra el ECMWF, dentro del ruido.
Solo se registra (`curve_decisions`, `curve="modelo_d1"`): el producto no
cambia de modelo.

**Tests**: `tests/test_curva_fotometro.py` (13, sin red);
`test_backfill_history_models.py` actualizado (el vivo del ECMWF ya cuenta).

---

## 26-10-2026 — El producto se puntua solo: nota diaria, aspirante contra campeona y salud

Tres piezas en el colector para que lo que midio el retroanalisis de hoy a mano
se mida cada manana sin nadie. Detalle, formatos y cifras:
`docs/aprendizaje_continuo.md`.

**Comun.** `skill.py` (Brier, AUC, remuestreo por noches) y `nighttruth.py`
(marco de la noche, verdades de nubes y consenso, verdad del techo por la tabla
de AstroCamp, lo publicado) salen de `hindcast.py`, que los importa. Control:
`hindcast --resamples 50` antes y despues da los mismos numeros salvo la fila
"barajada" y el orden de dos filas, que cambian igual entre dos ejecuciones del
mismo codigo. Tres almacenes nuevos de solo anadir (`schema.py`):
`night_publications`, `night_scores`, `curve_decisions`, que viajan al archivo
(`archivepush.MIRRORED`, enlaces en `colector.yml`).

**1. Nota de cada noche** (`nightscore.py`, trabajo `nota`, diario desde las
10 UTC). Lo publicado a las 16 UTC del dia y de la vispera (capturado por
`publicar` en cada commit de `noche.json`, porque el runner clona con
profundidad 1), lo que paso (techo total y con Sol < -18, fotometro,
CloudWatcher, allsky, consenso y voto) y sus aciertos. Rehace las ultimas 4
noches y nunca sustituye una verdad del techo por otra peor. Relleno:
`python -m astroweather.nightscore --backfill`. **Control positivo**: D0 desde
el 05-09, 42 noches, 30 aciertos, 1 falsa alarma, 5 sorpresas, 6 cierres, Brier
0,160, AUC 0,89, igual que el informe; horas de techo de las 59 noches
identicas; capturas releidas del Parquet contra historial git, 0 diferencias.

**2. Aspirante contra campeona** (`curvecontest.py`, `techo_curva` ya no guarda
a ciegas). Aspirante ajustada sin las ultimas 14 noches puntuables; sustituye
solo si su Brier del veredicto en esas noches es menor por >= 0,02. K y margen
salen de simular el protocolo del 20-09 al 26-10: K = 14 es el menor con noches
cerradas en todas las ventanas; 0,02 es el p90 del ruido de reajuste (sin
margen la curva cambiaba 18 veces en 37 dias). Coste de reservar, no medible
este otono (+0,004 [-0,040, +0,050] de Brier la noche siguiente contra
reajustar a ciegas). Con el archivo de hoy: `sustituye` (la horaria de M1 gana a
la del cruce mensual por -0,054 en 14 noches); **control en rojo**: una curva
con la pendiente al reves y otra plana a 0,99 salen rechazadas y la vigente no
se toca. Decisiones en `curve_decisions`.

**3. Salud** (`health.py`, trabajo `salud` en cada pasada; bloque `salud` en
`estado_colector.json`; `marcador.json` en el repo de datos, solo si cambia un
nivel o una cifra diaria). Nota movil de 14 noches contra la climatologia,
cadencia y frescura de techo, CloudWatcher, estacion, fotometro y allsky, corte
de madrugada de la allsky (M13) y ultima decision de la curva; `ok` / `aviso` /
`rojo`. **Control en rojo con los datos de hoy**: techo, CloudWatcher y
estacion en rojo (4 lecturas el 25-10 de 34-36 esperadas: M11); el 20-09, en
verde. El corte de la allsky salta en septiembre (5 de 7 noches) y no esta
semana (2 de 7: la camara llega ya a las 04 UTC).

**Coste medido** (escritorio): `nota` 9,0 s, `techo_curva` 14,2 s (como antes),
`salud` 0,6 s por pasada (1,8 s la primera del dia). NO medido en el runner.

Tests: `tests/test_aprendizaje_continuo.py` (23, sin red), cada uno visto en
rojo con su fallo puesto (merge desactivado, aspirante que entra siempre, sin
rojo de cadencia, deltas de todos los meses, fotos repetidas que parten el
intervalo).

## 26-10-2026 — M1: la curva del techo, por horas y sin fuga

Primera mejora del retroanalisis de hoy (`docs/verificacion_2026-10-26.md`,
seccion 10). La curva P(techo abierto | nube prevista) tenia un TECHO: el
cruce salia de la climatologia mensual (30 %, base 0,56) y solo la pendiente
de las horas, asi que con 0 % de nube no pasaba de sigmoid(0,955) = 0,72,
cuando hora a hora, al decir 0,64-0,73, el techo estaba abierto el 96-98 %.

**Que cambia** (`roofcalibration.py`):

- Con `NIGHTS_FOR_HOURLY_REFIT` noches (20, antes 60) los DOS parametros salen
  de las horas; los meses quedan como comprobacion. Por debajo, o si el ajuste
  libre sale con pendiente >= 0, manda el metodo anterior; sin horas
  suficientes `fit()` se niega como antes (arranque en frio intacto).
- Horas de NOCHE ASTRONOMICA (Sol < -18 grados, `ephem`), no de 18 a 05 UTC:
  la ventana fija metia horas con el Sol sobre el horizonte a finales de agosto.
- La nube es la que habia al corte de las 15 UTC, elegida por `retrieved_at`
  en el Parquet crudo (`asof.py`, la reconstruccion del retroanalisis movida a
  un modulo comun). La vista deduplicada daba la recogida de las 21-23 UTC de
  esa misma noche: en estas 266 horas coincide con la del corte solo en el 42 %.
- `method` dice ahora "horario: 2 parametros, horas de noche astronomica, nube
  disponible a las 15 UTC"; el JSON conserva sus campos. El aviso de la web ya
  no manda comprobar el cruce contra el 30 % mensual (era el techo).

**Medido** (`python -m astroweather.hindcast --m1`, cada noche con una curva
ajustada por el codigo de produccion SOLO con las noches anteriores; IC95 por
remuestreo de noches, 2000 remuestreos):

- Control del instrumento: la P(abrir) publicada, recalculada con la curva
  vigente al publicar, sale identica en 42 de 42 noches (error max 0,0005); el
  metodo anterior reajustado reproduce la curva publicada (dBrier 0,000).
- Veredicto, 42 noches del 05-09 al 25-10: Brier 0,159 -> 0,119 (dif -0,040
  [-0,082, +0,001]); con el arranque en 8 noches, como el retroanalisis, 0,092
  (dif -0,068 [-0,111, -0,023]): reproduce el -0,067 del informe. Acierto 0,86
  -> 0,83 (0,86 con 8 noches); AUC 0,90 -> 0,81 (dif -0,09 [-0,22, +0,01]).
- Horas esperadas contra reales (41 noches): sesgo -3,5 h -> -1,7 h [-2,9,
  -0,5]; MAE 4,3 -> 3,5 h.
- Hora a hora (227 h de noche astronomica): Brier 0,202 -> 0,191 (dif -0,011
  [-0,068, +0,050], NO significativo) y AUC 0,83 -> 0,73: lo pierde el periodo
  con curvas que cambian de noche a noche, no la forma (cualquier curva fija da
  el AUC de la nube cruda, 0,85).
- **Noches cerradas: empeora 2 de 7.** 27-09 (0,09 -> 0,58) y 19-10 (0,48 ->
  0,76) pasan a falsa alarma; 28-09 ya lo era (0,68 -> 0,89); 17 y 18-10 suben a
  0,25 y siguen en Cerrado; 16-09 y 20-10 quedan en 0 por las puertas.
- Meses: MAE mensual 0,124 -> 0,145 en los 31 meses (el cruce viejo estaba
  ajustado a ellos); en enero-julio de 2026, que ninguna ha visto por horas,
  0,102 contra 0,104: empate. El BSS mensual de la nota de `tonight` baja de
  +54 % a +19 %.
- Curva de hoy (55 noches, 266 h): intercepto 0,955 -> 2,104, pendiente -3,18
  -> -3,13 [-4,8; -2,0]; cruce 30 % -> 67 %. P(0/30/60/100 %) = 0,72 / 0,50 /
  0,28 / 0,10 -> 0,89 / 0,76 / 0,56 / 0,26.

El umbral de 20 noches es un juicio, no una medida: en este otono seco el de 8
gana al de 20 (dif -0,027 [-0,052, -0,011]), pero con 8-16 noches las curvas
salian planas (P(100 %) de 0,52-0,58, "Abierto" con cubierto previsto). Hoy hay
55 noches y el resultado es el mismo con cualquiera de los dos. Llega a
produccion cuando se empuje: el runner reentrena la curva cada dia.

Ademas: `tests/conftest.py` pone astropy sin descarga del IERS (los servidores
daban 400 hoy y 11 tests de `test_webexport.py` caian en rojo con HEAD sin
tocar); `matplotlib` queda excluido a proposito del colector (solo lo importa
`hindcast.py`, que se corre a mano; `test_requisitos_del_colector` lo pedia);
y `monthly_pairs` lee la tabla de horas abiertas de la misma raiz que la
prevision.

---

## 26-10-2026 (2) — M6: la ventana y las horas esperadas, dentro de la noche astronomica

Segunda mejora del retroanalisis de hoy (seccion 10 de
`docs/verificacion_2026-10-26.md`). La rejilla de presentacion va de ocaso-1 h
a orto+1 h (`ephem.WINDOW_MARGIN`), pero la curva del techo de M1 se ajusta solo
con horas de Sol < -18 grados; aplicarla al crepusculo es extrapolar. Con M1, la
noche del 26-10 daba 11,9 horas esperadas con 10,3 h de noche astronomica
(imposible), 13 + 26 ventanas publicadas acababan despues del orto y la falsa
alarma del 28-09 se apoyo en una ventana de 06-08 UTC.

**Que cambia**:

- `ephem.dark_slot_weights`: una casilla cuenta si su punto medio tiene el Sol
  por debajo de `ASTRONOMICAL` (= `roofcalibration.DARK_SUN_ALTITUDE`, la
  constante de M1; un test las ata), y la que cruza -18 grados cuenta en
  PROPORCION (su fraccion oscura), no entera. Decidido asi porque el criterio
  del punto medio a secas se pasaba: 11 casillas en 10,3 h. Con el peso, la suma
  de `peso * p` no puede pasar de las horas de noche astronomica.
- `NightReport` (`tonight.py`) guarda el ocaso y el orto astronomicos y
  `usable_hours`, `verdict_window`, `opening_probability` y `best_window` solo
  miran esas casillas; las ventanas se recortan a [ocaso, orto] astronomicos.
  `gates.opening_window` y `opening_probability` aceptan `weights` (opcional:
  sin el, todo igual que antes). Un informe sin ocaso/orto astronomicos
  conserva el comportamiento anterior.
- Rendimiento por objeto (`q_expected`): `webexport`, `nightview` y `dome` ponen
  probabilidad 0 a las muestras con el Sol por encima de -18 grados.
- JSON publicado: la REJILLA (`horas`) no cambia. `horas_utilizables_esperadas`
  y `horas_utilizables_oscuras` pasan a ser la misma cuenta (solo noche
  astronomica); la de antes, crepusculo incluido, va en
  `horas_utilizables_rejilla` (campo nuevo, aditivo). `expected_hours` de la
  tarjeta del techo de la cupula, igual que `horas_utilizables_esperadas`.

**Medido** (`python -m astroweather.hindcast --m6`, 42 noches del 05-09 al 25-10,
curva de M1 ajustada prequencialmente, la rejilla publicada a las 16 UTC, IC95
por remuestreo de noches, 2000 remuestreos; `NightReport` real, sin
reimplementar):

- Control positivo: con M6 quitado, las 42 noches reproducen
  `m1_resultados.json` con diferencia 0 (P(abrir) de M1 y de la curva publicada,
  Brier, acierto, sesgo y MAE de horas).
- Invariante: horas esperadas > noche astronomica en 17 de 42 noches sin M6
  (hasta x1,28), en 0 con M6 (maximo x0,89). Ventanas fuera de [ocaso, orto]
  astronomicos: 13 -> 0; acabando tras el orto: 2 -> 0. En las 207
  publicaciones (esta noche y la siguiente): tras el orto 13 + 26 -> 0, fuera de la noche (+-40 min)
  36 + 52 -> 0; el veredicto pasaria a Cerrado en 5 + 4 de ellas (nunca a
  Abierto).
- Veredicto: NINGUNO de los 42 cambia. Brier 0,119 -> 0,122 (+0,003 [-0,003,
  +0,011]); acierto 0,83 igual (31 aciertos, 3 falsas alarmas, 4 fallos, 4
  cierres). El 28-09 sigue siendo falsa alarma (0,89 -> 0,85; la ventana pasa
  de 06-08 UTC a 03:00-04:35 UTC), 27-09 y 19-10 no se mueven (0,58 y 0,76: su
  ventana ya estaba en la oscuridad). M6 corrige la ventana, no esas noches.
- Horas esperadas contra horas de techo de la tabla (41 noches, incluyen la
  apertura en crepusculo): sesgo -1,7 [-2,9, -0,5] -> -4,0 [-5,2, -2,7] h; MAE
  3,5 -> 5,0 h. Contra horas abiertas con el Sol < -18 (24 noches con
  lecturas): +0,6 [-0,7, +1,9] -> -1,9 [-3,1, -0,7] h; MAE 2,6 -> 3,3 h. O sea
  que las horas de crepusculo tapaban una curva conservadora (tope 0,89); no es
  un defecto de M6, pero la cifra nueva sale corta y esta dicho.
- `tonight` (curva de M1 ajustada en memoria con el archivo): noche del 26-10,
  11,9 -> 8,2 h esperadas con 10,3 h de noche; P(abrir) 0,89 igual, ventana
  00:00-02:00 UTC igual.

---

## 26-10-2026 — El fotometro se rellena por huecos, no desde la ultima medida (M12)

El retroanalisis de lo previsto frente a lo real encontro que la verdad terreno
de nubes tenia agujeros: en octubre de 2026 solo **103 de 245 horas oscuras**
tenian fotometro `stars289`, y STARS4ALL las servia.

**Causa:** `fetch_tess.top_up` pedia desde la ULTIMA medida archivada menos dos
horas. `tess_vivo` escribe la ultima hora y media cada pocos minutos, asi que
esa ultima medida siempre era reciente y lo que caia entre dos pasadas del
vivo (PC apagado, runner que no arranca) no se pedia nunca.

**Arreglo:** `top_up` mira los ultimos `VENTANA_DIAS = 4` dias enteros, busca
en el archivo los tramos de mas de 5 min sin muestra y pide solo esos (los que
quedan a menos de 1 h se piden juntos). Cuatro dias cubren un fin de semana con
el colector caido (~72 h, mas un dia de periodo del trabajo `tess`); un apagon
mas largo se pide desde la ultima archivada, como antes. Pedir la ventana entera
habria reescrito ~5.700 filas repetidas cada dia; por huecos, una pasada sin
agujeros no escribe ni pide nada.

**Tests** (`tests/test_tess_top_up.py`, sin red, STARS4ALL doblado): la noche
entre dos pasadas del vivo queda completa (510 de 510 minutos; el codigo
anterior dejaba 31) y la segunda pasada escribe 0 filas (el anterior reescribia
121). Sin comprobar contra STARS4ALL real: la red de la sesion no llegaba al
servicio.

## 08-09-2026 (tarde) — H_a no se puede calibrar, y no es falta de datos

Intento de cerrar el pendiente historico: medir `AEROSOL_SCALE_HEIGHT_M`, el
1700 que lleva desde el principio con el comentario «calibrable contra AERONET».
Modulo nuevo `aerosolfit.py` con el estimador, su guardian y 12 tests.

**Correccion de lo escrito esta misma manana:** el PM2.5 de AstroCamp NO sirve
para esto. H_a es una altura de escala de extincion optica y el PM2.5 es masa
por metro cubico; y una sola altura no separa el perfil del sesgo del aparato.
El dato lo canta: el sensor da 6,99 ug/m3 donde CAMS da 5,10 a 583 m mas abajo
— razon 1,37, que bajo el modelo exponencial daria una altura NEGATIVA.

**Lo medido, contra el repo de datos** (el `data/` local estaba atrasado y por
poco concluyo con un cero falso):

- **Sin especies, H_a es indeterminable POR CONSTRUCCION.** `site_aod =
  aod_total * exp(-583/H_a)`: la pendiente absorbe el factor. Barriendo H_a de
  500 m a 20 km sobre 3.200 horas limpias, el R2 sale **identico a doce
  decimales**. Esa es la rama que corre hoy en `extinction.evaluate`.
- **Con especies tampoco, con el fotometro como observable.** Colinealidad
  `aod_dust`~`aod_total` = 0,957. Senal/ruido = 0,138 por hora (0,033 mag de
  senal contra 0,241 de dispersion). Simulado sobre la distribucion real de
  AOD, +/-16 % pide ~100.000 horas; con 1.000 el intervalo sigue en [562, 3746].
- **Ritmo real: 7 horas utiles en 16 dias** (129 h de CAMS ADS -> 40 con
  fotometro en noche astronomica -> 7 sin Luna). 1.000 horas son seis anios.

**No es «todavia no», es «asi no».** El prerrequisito es un observable con
coeficiente CONOCIDO: `k_extinction` medida, donde B = 1,086 por definicion y f
se despeja de una noche con estrellas a varias masas de aire. Esa columna esta
**VACIA (0 de 3.765.260 filas)**, el hueco que SPEC §1.1 ya declaraba. Queda
como el cuello de botella declarado.

`aerosolfit.fit_scale_height` se NIEGA con motivo en las tres situaciones
reales (sin especies, colinealidad alta, pocas horas) en vez de devolver un
numero. El observable entra por parametro: el dia que haya k medida, el mismo
estimador la acepta sin tocar una linea.

Ademas, un fallo que era del TEST y no del codigo: `assert bajo < verdad < alto`
sobre UN intervalo del 68 % falla una de cada tres veces por definicion.
Sustituido por una prueba de cobertura sobre 60 realizaciones.

---

## 08-09-2026 — El PM2.5 de AstroCamp, leido de un PNG

La pregunta era si el numero de particulas en suspension de la pagina de
AstroCamp tiene que ver con la calima. **Medido sobre nuestro archivo** (22.752
horas, feb-2024 -> sep-2026): correlacionados pero no lo mismo. PM2.5 contra
AOD total r = +0,67; contra el polvo en superficie r = +0,84. En las colas se
despegan: con umbral p95, el **53 % de las horas de AOD alto tienen PM2.5
normal** y el **51 % de las de PM2.5 alto tienen AOD normal**. La calima viaja
en capa elevada (1,5-5 km) y a 1650 m el observatorio esta dentro o debajo, que
es justo por lo que `site_aod()` no escala el termino de polvo. Sirve de
**alarma de episodio**, no de medidor de transparencia: en el 1 % de horas de
mas polvo, el PM2.5 se pone en su propio percentil 99.

**Worker nuevo `fetch_astrocamp_dust.py`.** Se sondeo el servidor entero: no
hay CSV, JSON ni API -- ese sensor solo existe como PNG. Asi que se digitaliza.
Media horaria a `measurements.pm2_5` (columna nueva), cada 8 h, con el PNG
archivado entero para poder recalcular cualquier otra agregacion.

**El control positivo -- curvas de valor conocido inyectadas en el PNG real --
destapo tres fallos que ya estaban escritos y ninguno daba error, solo numeros:**

1. La calibracion iba contra las lineas de rejilla; matplotlib no siempre las
   pone cada 10 y el digitalizador devolvia la mitad. Ahora va contra las
   MARCAS del eje.
2. Con la curva alta el relleno tapa la rejilla de debajo (a 45 ug/m3
   desaparecen 4 de 9) y el guardian saltaba en falso.
3. **La leyenda es opaca**: por encima de ~90 ug/m3 se publicaba su borde
   inferior como si fuera el sensor. Un 7 % de menos, en silencio, y solo en el
   episodio mas fuerte que puede haber. Esas columnas se declaran desconocidas
   y la hora sale marcada.

Precision final: **error maximo 0,23 ug/m3 de 4 a 86**. Contra CAMS en las
ultimas 23 h: r = +0,76, sesgo +1,7 ug/m3. Y **guardian**, visto en rojo: si
AstroCamp reescala el eje o cambia el tamano del grafico, el worker revienta en
vez de publicar numeros mal escalados con el trabajo en verde.

De regalo, el ejemplo en vivo de la pregunta: de 09-07 12h a 09-08 10h el AOD
se multiplico por 4,6 (0,050 -> 0,230) mientras el sensor de superficie subia un
30 % (6,5 -> 8,5 ug/m3).

---

## 07-09-2026 — WeatherNext 3 entra como candidato, no como sustituto

Google publicó el 03-09 WeatherNext 3: inicialización horaria con imagen
geoestacionaria en vivo, nubes por capas a 0,1°, 64 miembros servidos como
media y cinco cuantiles, horizonte 48 h en las corridas horarias. Lo que NO
publica es una sola cifra de nubosidad: las mejoras anunciadas son de
precipitación. Por eso entra como **un modelo más del marcador** (`scoreboard`,
Brier y AUC contra el fotómetro), y no toca nada hasta que gane en AUC al
ifs025 con la misma verdad.

**Worker `fetch_weathernext.py`** (escrito por Gemini vía `coop/`, integrado
con tres correcciones): media y cuantiles como seis modelos con `member=None`,
para que el esquema no cambie; unidades a las canónicas (fracción→%, K→°C,
m→mm, Pa→hPa); `lead_h` comprobado contra `valid-run` como invariante;
consulta filtrada por partición `init_time` antes de nada. Las correcciones:
dirección del viento y humedad derivadas **solo de la media** (el p10 de u con
el p10 de v no es un vector; un cuantil de una función no es la función de los
cuantiles); `model_grid_elevation=None` porque la cota de la celda de Open-Meteo
no es la de WeatherNext, y la provenance no puede prestar números; y el BOM
que PowerShell deja en los ficheros. 10 tests en frío con fixture; sin acceso
todavía, así que nada de esto ha visto un dato real: los nombres de columna y
la forma de `geography` están marcados SIN COMPROBAR hasta el primer
`SELECT * LIMIT 1`.

**Licencia, corregida:** el pronóstico del futuro cae bajo los términos
experimentales de GDM, no bajo CC BY (eso es solo el dato de hace más de una
hora). Uso interno sin límite; publicable solo como servicio de valor añadido
**no recuperable** con la cita obligatoria. Publicar la nubosidad por capas tal
cual en la web no está permitido. Condiciona el lienzo, no el motor.

Acceso pedido el 07-09-2026 (formulario de Google DeepMind, 5-7 días hábiles).

## 05-09-2026 — El veredicto se calibra contra el techo real, y nombra su ventana

**El síntoma (04-09, 21 UTC):** la web decía «Abierto 92 %» con 100 % de nubes
previstas de 21 a 23 UTC. No era un fallo de datos: el JSON decía exactamente
eso. Eran dos mecanismos encadenados, y ninguno podía salir en rojo.

1. **La curva del fotómetro no bajaba del 58 % ni con el cielo cubierto.** Su
   verdad terreno es el residuo contra el modelo de cielo, que mide la Luna
   además de las nubes. Contra el techo real de Nerpio —horas abiertas por mes
   de AstroCamp, 31 meses de 2024-02 a 2026-08— sale **26 puntos optimista**.
2. **La noche valía lo que su mejor hora** en cuanto sumaba 4 h esperadas, y con
   una curva que nunca baja de 0,49 eso era siempre. **74 veredictos publicados,
   cero «Cerrado».**

**Lo medido antes de tocar nada.** La fracción abierta mensual sigue a la
fracción de horas nocturnas con nube prevista < 30 %: r = 0,89, sesgo 0,00
(control con meses barajados: r = 0,00). A escala de minutos, los 18 techos
abren y cierran como uno solo (0/18 o 18/18), nunca están abiertos con la
bandera del CloudWatcher en nublado (1 muestra de 180), y abren 30-60 min
después de que pase a verde. En 9 noches no hay un solo cierre por tiempo a
media noche: todos los cierres son 30-45 min después del orto. Esa misma noche
del 04-09 el techo abrió a las 22:01 UTC, 36 min después de que la bandera
pasara a verde y con 100 % previsto: en Nerpio el 100 % del ECMWF acierta el
42 % de las horas.

**`roofcalibration.py` (nuevo).** `P(techo abierto | nube prevista)` como
logística con cada parámetro de la escala que lo determina: el **cruce** (30 %)
de los meses —31 medias mensuales no distinguen la pendiente: el ajuste libre
se va a un escalón— y la **pendiente** (−3,3, intervalo 10-90 % por bootstrap de
noches [−7,5; −0,3]) de las 53 horas de techo con previsión. MAE mensual 0,123
contra 0,181 de la climatología constante; 0,119 en los 8 meses de 2026 sin
verlos. `load_calibrator()` prefiere esta curva y cae a la del fotómetro si no
existe; la nota del informe y `confianza.verdad_terreno` dicen cuál manda.

**`gates.opening_window` (nuevo) y `opening_probability` (cambiado).** La noche
vale la hora más floja de la mejor ventana de dos horas seguidas —mínimo, no
producto: las horas vecinas comparten el error de previsión— y la ventana viaja
en `veredicto_abrir.ventana`. La web la pinta bajo la palabra. Con la nueva
regla y la nueva curva, la noche del 04-09 sale **Abierto 62 %, ventana 02-04
UTC** (cierto: abrieron), y la del 05-09 **Cerrado 35 %**: el primer Cerrado
del producto.

**LA NOTA DE LAS 60 NOCHES, dentro del producto.** `NIGHTS_FOR_HOURLY_REFIT =
60`. `fit()` cuenta noches y cambia solo a ajuste horario de los dos
parámetros; el JSON publica `noches` y `noches_objetivo` y un aviso con cuántas
faltan (hoy 54); el aviso cambia a «comprobar que el cruce horario siga cerca
del 30 % mensual» el día que se cumpla. `tests/test_roofcalibration.py` cubre
el cambio de método, y `test_control_positivo_la_curva_del_fotometro_sale_optimista`
es el control positivo: la curva vieja sobre meses de techo tiene que salir
optimista, o el test no mide. El trabajo `techo_curva` del colector reajusta
cada día tras las 08 UTC y `roof_calibration.json` viaja como fichero suelto.

**Lo que NO cambia y hay que reconciliar:** la cúpula (`nightview`) sigue
estimando su «probabilidad de techo» con la curva del fotómetro por el factor
humano de `roof.py`; ahora puede discrepar del JSON. Y dos avisos de
instrumentos: la allsky cae a 0 estrellas todas las noches desde las 03 UTC
(no es nube) y la temperatura de cielo «despejado» del CloudWatcher bajó de −14
a −8 °C con la calima: la bandera no es un umbral fijo.

---

## 30-08-2026 — El suelo pasa a ser una serie, y la verdad de nubes deja de medir la Luna

Tres deudas que venían con fecha puesta, cerradas juntas porque son la misma
cadena: el suelo → el residuo del modelo → la etiqueta de despejado → el
calibrador → la probabilidad que se publica.

### El suelo era un número donde hacía falta una curva

El 29-08 se jubiló `NATURAL_FLOOR_MAG = 21.71` por promediar una rampa de siete
años. Lo que quedó fue **un** número: el de hoy, medido sobre 400 días… aplicado
también a 2019. Sobre 15.514 horas estables, el residuo del modelo salía así:

| año | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|
| centro | −0,374 | −0,374 | −0,405 | −0,312 | −0,244 | −0,182 | −0,071 | +0,064 |

Una rampa de **0,437 mag** que no es del modelo: es el cielo cambiando debajo, y
se comía el 64 % de la tolerancia de la verdad terreno sin que se notara.

`fit_floor_series` mide la deriva con **la misma definición** que `fit_epoch_floor`
—el suelo que anula el sesgo en horas sin Luna— aplicada a una ventana que se
desliza: 22 puntos de 2019-09 (21,585) a 2026-08 (22,056). `epoch_floor(when)`
interpola y **acota en los extremos**: fuera del archivo no se extrapola una
tendencia, que es exactamente como se inventó la constante que acabamos de
jubilar. Sin argumento sigue devolviendo el de hoy, así que el producto no
cambia de camino.

Resultado: rango entre años **0,437 → 0,077 mag**, centro global **−0,239 → +0,000**,
sigma 0,309 → 0,243. Constantes re-derivadas sobre 11.790 horas de ajuste:
`CLEAR_LEVEL_CENTRE` −0,0164 → **+0,001**, `CLEAR_LEVEL_TOLERANCE` 0,687 → **0,511**
(tres sigmas robustas; la sigma bajó de 0,2290 a 0,1704 porque la deriva la
inflaba una cuarta parte).

### La verdad de nubes medía la Luna, y era el umbral de dispersión

`CLEAR_SCATTER_THRESHOLD = 0.10` se aplicaba igual con Luna que sin ella, y el
residuo no tiene el mismo ruido en los dos casos: la ley lunar cae como
10^(−θ/48,55), así que un error pequeño en ella se vuelve una rampa **dentro** de
la hora. Medido sobre horas con 0-10 % de nubes previstas —fuente independiente
de nuestra etiqueta— la dispersión mediana del residuo es 0,0180 sin Luna y
0,0339 con ella: **factor 1,89**.

Con umbral fijo eso rechazaba una de cada cuatro horas limpias con Luna. El
desglose por régimen lo dejaba claro: el rechazo por **dispersión** pasaba de
10,4 % a 46,8 % mientras el de nivel apenas se movía de 2,4 % a 13,1 %.

| | sensibilidad sin/con Luna | falso claro sin/con Luna | r(etiqueta, altura lunar) |
|---|---|---|---|
| umbral fijo | 96,4 % / 75,6 % | 53,1 % / 21,0 % | −0,393 |
| umbral ×1,89 | 96,4 % / 85,7 % | 53,1 % / ~50 % | **−0,275** |

**El factor sale de la medida, no de cuadrar el resultado**, y la distinción
importa porque el resultado se cuadra solo: ensanchando el umbral la tasa de
despejado sube siempre. Lo que dice que 1,89 es honesto es que a ese valor los
dos regímenes pasan a **equivocarse igual** — con umbral fijo la Luna no daba
más especificidad, daba rechazo indiscriminado. (Ese 53 % de falso claro sin
Luna no es nuestro: es que una previsión de 90-100 % de nubes acierta poco aquí,
así que sirve para comparar regímenes y no como acierto absoluto.)

**Lo que NO arregla:** con Luna la sensibilidad se queda en 85,7 % contra 96,4 %.
Quedan diez puntos que ya no son umbral, es que el modelo lunar tiene más error
que el modelo sin Luna. Se declara en vez de taparse ensanchando más.

### El calibrador, refitado

Brier **0,169 → 0,136**; climatología 0,192 → 0,149. El **BSS baja de +11,7 % a
+9,1 %**, y hay que decir por qué: la tasa base de despejado sube del 74,1 % al
81,8 % —ya no se rechazan las horas limpias con Luna— así que la climatología es
un rival más difícil. La previsión acierta más en absoluto y saca menos ventaja
relativa. Efecto en el producto: P(abrir) de esta noche 0,879 → 0,920.

### La puerta de viento: la corrección se medía y no se aplicaba

`wind_correction()` mide desde el 29-08 que el modelo prevé el **55 %** del
viento medio real (terreno de montaña contra una celda de 25 km) y eso viajaba
al panel **como aviso** mientras `tonight.report` seguía pasándole a la puerta la
racha **cruda**. Un aviso no cierra un techo: ahora el factor se aplica, y
mientras no haya pares suficientes vale 1,0 y el aviso sigue en pie (hoy: 48
pares de los 200 que exige `MIN_WIND_PAIRS`).

Aplicar al racheado el factor del viento medio es un supuesto y se declara: no
hay racha medida en ninguna fuente —la página del sitio publica media— pero las
dos salen de la misma celda y el mismo esquema, y el supuesto falla del lado
seguro (sube la racha, cierra antes).

Y se crea la verdad que faltaba: `gust_scores()` compara la racha prevista con
el **pico** de los promedios medidos en la hora. No es una racha —es una cota
inferior, y el nombre y el docstring lo dicen— pero ya da un número accionable:
en el **14,6 %** de las horas la racha prevista queda **por debajo de un promedio
ya observado**, y eso no es incertidumbre, es estar mal.

---

## 30-08-2026 — La allsky escribía magnitudes instrumentales en la columna del fotómetro

Salió preguntándose por qué el panel no enseñaba «Cielo medido». La respuesta
buena está más abajo (el scheduler duerme con el escritorio), pero por el camino
apareció esto: **3.350 filas con `sky_mag_raw` entre −16,80 y −15,07**, todas
desde el 29-08 y todas del instrumento `indi-allsky-cam1`. El rango físicamente
posible es [14, 23] y `is_plausible_sky_mag` lo aplica… en el camino del TESS.

No es un fallo de la allsky: `fetch_allsky` guarda `-2.5·log10(ADU)` **a
propósito**, y su comentario lo dice — es una magnitud **instrumental**, monótona
en el ADU y con **punto cero arbitrario**, porque convertirla sin cruzarla antes
con el TESS sería inventarse el punto cero. El fallo es que la guarda en **la
misma columna** que el fotómetro calibrado, y de las cuatro consultas que leen
`median(sky_mag_raw)` solo **una** filtraba por instrumento:

| Consumidor | Filtraba por instrumento |
|---|---|
| `skybackground.medir_suelo` | sí |
| `verification` / `webexport._sensores` | sí |
| `calibration.observed_clear_hours` | **no** |
| `moonvalidation.collect` | **no** |
| `queries` (vista `nights`) | **no** |

**Ya estaba entrando.** Desde el 29-08 hay 103 cubos de 10 minutos con lectura de
cielo y **85 de ellos son SOLO de la allsky** (los dos instrumentos no se solapan
en el tiempo, así que la mediana del cubo es la suya entera). Tres de esos cubos
pasan ya los filtros de noche cerrada y Luna baja de la verdad terreno de nubes,
con **residuos de −34 mag** contra el modelo. Hoy no llegan al mínimo de cuatro
muestras por hora, así que aún no han torcido el calibrador; con una noche
completa sin fotómetro lo harían.

**Corregido:** las tres consultas filtran `instrument_type = 'TESS'`, que es lo
que las otras hacían ya. Test de regresión con las dos fuentes en el mismo cubo:
sin el filtro, una hora de fotómetro limpio sale etiquetada como nublada.

---

## 30-08-2026 — «Cielo más oscuro» publicaba el instante más brillante de la noche

**Cómo salió:** la pregunta fue por qué el panel daba **17,14** para esta noche
—sin nubes— cuando la noche anterior el fotómetro había medido **20** con la Luna
*más* llena. No era una contradicción entre el modelo y la medida: era un signo.

En mag/arcsec² **más grande es más oscuro** (21,9 es cielo negro, 17 es cielo con
la Luna alta). `webexport._night` calculaba
`darkest = min(s.predicted_mag for s in skies if s.is_night)`, o sea el instante
**más brillante**, y lo publicaba en un campo llamado `mag_cenit_mas_oscuro` y
rotulado «Cielo más oscuro». Estaba así desde que nació el fichero (`54ba594`).
`nightview.py` calcula lo mismo con `max()` y `higher_is_better=True` desde
siempre: **dos ficheros, el mismo concepto, signos opuestos, y el que se
publicaba era el malo.**

**Qué decía la medida, comprobado contra el archivo.** La noche del 29-08 (Luna
96,9 %) el fotómetro subió a **20,30** a las 21:56 locales, con la Luna a 6,6°
recién salida, y bajó a 18,46 a las 23:55 con la Luna a 29°. El modelo la seguía
con **+0,36 mag** de desvío en la parte oscura. Para esta noche (Luna 92,2 %) el
modelo predice la misma forma: **20,19** al cerrar el crepúsculo y **17,05** en
la culminación lunar. El «20» medido era el MEJOR momento de anoche y el «17»
del panel el PEOR de hoy — la misma noche, dos extremos, y el rótulo decía que
era el mismo tipo de número. (No hay medida del fondo de la madrugada del 30
porque el fotómetro deja de reportar entre las 00:01 y las 05:40 locales.)

**Corregido, y en dos números en vez de uno**, porque en noche con Luna uno solo
no describe nada: entre el mejor instante y el habitual hay tres magnitudes, o
sea un **factor 16** de fondo.

- `mag_cenit_mas_oscuro` pasa a ser el **máximo** — lo que dice su nombre.
- Nuevo `mag_cenit_tipico`: la **mediana** sobre la oscuridad astronómica, que
  es lo que uno se va a encontrar de verdad. El panel lo enseña al lado.
- **Al semáforo de consejos va el típico, no un extremo.** Sus textos dicen «el
  fondo de cielo se queda en X», y eso solo es cierto de un valor
  representativo: con el mejor instante recomendaría galaxias por veinte minutos
  de cielo bueno. Medido sobre esta noche, los semáforos salen **idénticos** con
  la mediana y con el mínimo de antes, y distintos con el máximo — o sea que el
  arreglo corrige el número que se cita sin cambiar el consejo.

**Y el fallo de método:** el único test que tocaba este campo lo llevaba como
**dato de entrada** (`"mag_cenit_mas_oscuro": 17.08`, copiado de una salida real
y por tanto equivocada), así que enseñaba el valor malo en vez de protegerlo.
Ahora hay uno que compara contra `max()` y `median()` recalculados, y se ha
comprobado que falla volviendo a poner `min()`.

---

## 30-08-2026 — La separación a la Luna se medía desde el baricentro del sistema solar

**Cómo salió:** haciendo que el buscador de la web encontrara M31. Al comprobar
que el número del motor y el que dibuja la cúpula del navegador fueran el mismo,
no lo eran: para NGC 7635 esa noche el motor decía **70,7°** donde la Luna estaba
a **55,7°**.

**Qué pasaba.** `Target.positions` calculaba
`coordinates.separation(get_body("moon", when))`: el objeto en **ICRS**, que es
*baricéntrico*, contra la Luna en **GCRS**, que es *geocéntrico*. Entre esos dos
marcos hay una **traslación de una unidad astronómica**, no un giro, así que la
Luna acababa colocada donde se la ve desde el baricentro del sistema solar.
Astropy lo avisaba en CADA llamada —«angular separation can depend on the
direction of the transformation»— y el aviso llevaba semanas leyéndose como ruido
de la librería: era el número saliendo mal, escrito en la salida de los tests.

**Cuánto importaba.** Sobre los 983 objetos puntuados de la noche del 30-08: error
**mediano de 23°** y **máximo de 38°** (NGC 1893). Con la ley de dispersión medida
aquí —10^(−θ/48,55°)— quince grados son un **factor dos** en el brillo lunar sobre
el objeto, que entra en su rendimiento hora a hora. Cambian las horas de **100
objetos** (hasta −3,3 h), **seis veredictos** (M57 y M17 mejoran, NGC 1333 e
IC 143 empeoran) y el primero de la lista de la noche.

**Qué NO tocaba:** la ley lunar en sí. Se ajustó con el fotómetro **cenital**,
donde θ es la distancia cenital de la Luna (90 − altura) y no pasa por esta
función; el término del cenit en `targets.py` también la usaba ya así. Sólo estaba
mal la separación **del objetivo**, que es la que hace direccional al modelo.

**Corregido:** la separación se mide en el MISMO marco que la altura que se
publica (`altaz.separation(moon.transform_to(frame))`), verificado contra las tres
formas honestas de calcularlo —los dos en AltAz, los dos en GCRS, y a mano sobre
la AR/Dec aparente de la Luna—: las tres dan 55,74. Y ahora el motor y la cúpula
del navegador coinciden dentro de **0,46°** sobre los 40 objetos × 59 marcos, que
antes discrepaban hasta 38°. Test de regresión en
`tests/test_targets.py::test_separacion_a_la_luna_en_el_mismo_marco_que_la_altura`.

**Y el fallo de método que lo dejó vivir tanto:** ningún test comparaba la
separación contra nada. Los 276 que había pasaban con el número mal.

## 30-08-2026 — Se publica el catálogo entero de la noche, no sólo lo que se recomienda

El motor puntuaba ~1.000 objetos y publicaba los ~150 que sacaban horas. Un objeto
se caía del buscador de la web **exactamente cuando la respuesta era interesante**:
M31 con Luna llena no aparecía, la web lo mandaba a SIMBAD y lo pintaba como
objeto externo con el rótulo «el motor NO lo ha puntuado». Lo había puntuado:
cero, y con el motivo escrito («el cielo no baja de 20.0 mag/arcsec² esta noche:
esta clase no cuaja»).

`noche.json` cambia `ranking` (top 150 con horas > 0) por **`catalogo`** (todo lo
evaluado, ordenado, con `porque`). El fichero pasa de 34 a 60 kB comprimidos, que
es lo que cuesta que el buscador cubra lo que el motor mira. La lista de
recomendados del desplegable la filtra ya la página.

También nuevo: **`veredicto_abrir`** por noche —Abierto/Cerrado con su umbral y su
regla dentro— para que la palabra que enseña la página salga del motor y no de un
corte escrito en el navegador.

---

## 28-08-2026 — La ley de dispersión lunar del sitio, y el contrato de v8 que resultó falso

**Qué se buscaba:** la "respuesta angular del fotómetro", porque el 28-08 por la
mañana se había concluido que el exceso de brillo con Luna era luz parásita del
instrumento (el test del AOD, sobre un rango de 52×, no encontró dependencia con
el aerosol → "no es atmósfera").

**Qué salió:** la conclusión era errónea y el propio archivo la refuta. El test
del AOD descarta el **aerosol**, no la atmósfera: la dispersión Rayleigh la fija
la densidad del aire, que es constante, así que un fallo en ese término tampoco
correlaría con el AOD. Cuatro medidas, en orden:

1. **No son nubes iluminadas por la Luna** (el rival que el AOD no toca, y del
   mismo signo). Con horas planas —dispersión intrahoraria < 0,02 mag, donde sin
   Luna el modelo clava el cero: residuo +0,004— el exceso sigue entero: −0,67
   mag a 20-30° de altura lunar y −1,02 a 30-40°.
2. **La forma es una función de fase.** La función de dispersión medida se
   describe con una exponencial única a **3,8 % de rms**.
3. **El aerosol sigue descartado** sobre la cantidad correcta: 1.730 horas
   estables, AOD de 0,010 a 0,540 (**54×**), respuesta plana (×0,97 a ×1,15).
4. **Y el que decide: la Luna BAJO el horizonte.** La luz parásita necesita el
   haz directo. Con el centro de la Luna por debajo de −0,83° —ya invisible— el
   exceso es **+0,19 mag a 5-7σ** y decae con la altura de la sombra geométrica
   de la atmósfera. Control con Luna nueva: **+0,009 mag**.

**Cambios en el código:**
- Nuevo `astroweather/moonscatter.py`: `f(θ) = 1,3612e7·10^(−θ/48,55°)` con suelo
  en la función publicada de Mauna Kea (este sitio no puede dispersar menos), y
  `beam_transmission(altura)`, la transmisión del haz medida al cruzar el
  horizonte, que llega a cero a −6°.
- **Derogado el contrato de SPEC v8 §2.2 «B_moon_physical = 0 bajo el
  horizonte»**. El `smoothing_UI` con escala inventada de 1,5° estaba tapando
  física real; ahora es física y entra en mag_sky y en horas-SNR.
- `calibration.py`: centro y tolerancia del test de nivel re-derivados contra el
  modelo nuevo (+0,10/0,74 → **−0,016/0,687**), y exclusión de las horas con la
  Luna dentro del campo del TESS-W (θ < 12°, 144 muestras de 131.096: ahí el
  instrumento mira a la Luna y la medida se va ×2,8).
- Nuevo `astroweather/moonvalidation.py`: el criterio conjunto contra noches
  reservadas por hash de la fecha (no por corte temporal, que mezclaría la
  validación con el ciclo de 18,6 años de la declinación lunar).
- `scoreboard.py`: el titular de la persistencia sale ahora del signo del número
  y no de lo que se creía. Afirmaba que la línea base ganaba cuando ya perdía.

**Lo que arregla, medido:** contra la verdad limpia, la curva de fiabilidad pasa
de 75,3 % a **90,1 %** de horas despejadas cuando la previsión da 0-10 % de
nubes (el extremo de cubierto no se mueve: 40,0 → 41,6 %), la tasa base pasa de
53,5 % a 74,1 %, y el BSS del calibrador de **+3,5 % a +11,7 %**. Y la
persistencia, que "batía al modelo por 14 puntos" con intervalo de confianza
limpio, **pierde por 54,1 puntos**: no era pericia meteorológica, era que entre
una noche y las 1-5 siguientes la fase lunar apenas cambia.

**Lo que NO se cumple, y no se fuerza:** el criterio pedía |r| < 0,15 entre
iluminación lunar y fracción de noche despejada. Queda en **−0,42**. Lo que resta
es **sensibilidad y no sesgo**: con Luna se ve nube fina que sin Luna se pierde
(dispersión con Luna llena ×1,59 en horas que la previsión da despejadas contra
×2,96 en las que da nubladas; un artefacto del modelo escalaría igual en las
dos). Un umbral que lleva r a −0,05 hace que las horas con previsión de 90-100 %
de nubes salgan despejadas el **71,5 %** de las veces, contra el 42,1 % de ahora.
Eso no es una verdad mejor, es un detector apagado.

**Rojo a propósito:** `test_a_full_moon_night_is_a_narrowband_night` queda en
xfail. Con el cielo corregido el par de constantes de banda estrecha
(`MOON_FILTER_FACTOR` 0,12 y `SKY_GATE` 19,5) estaba calibrado contra un cielo
1,8 mag demasiado oscuro, y el producto pasa a decir que con Luna llena no se
hace banda estrecha, que como consejo es falso. SPEC §2.3 ya da valores por
filtro (Ha 3nm ≈ 0,05, OIII ≈ 0,20, SII ≈ 0,08) que el código no usa; se
re-derivan los dos juntos con la LUT de SkyCalc.

**Y un problema nuevo y mayor, abierto en SPEC §2.2 bis:** midiendo la
reproducibilidad de la ley lunar aparece que **la mediana del cielo sin Luna sube
+0,56 mag entre 2019 y 2026**, monótona y robusta a estación y a suelo modelado
fijo, con el ciclo solar prediciendo el signo contrario. `NATURAL_FLOOR_MAG =
21.71` es una media de siete años que no describe ningún año, y eso es lo que
domina la incertidumbre honesta de la ley lunar: **±17 % (0,17 mag) entre años a
geometría fija**, no el 3,8 % del ajuste.

---

## v8 — Especificación normativa limpia (27-08-2026)

**Motivo:** la auditoría ChatGPT-2 demostró (grep confirmado) que el maestro v7 contenía instrucciones normativas obsoletas conviviendo con sus correcciones ("BLH solo GFS" en §1.6/§4 vs corregido en §1.4.3d; `score.py` y endpoints "score+confianza" vs el score eliminado en v6) — un riesgo técnico real si un agente de código implementa la instrucción muerta. La v8 reescribe TODO en formato corto: contratos, invariantes, física vigente, plan y decisiones. La historia sale del documento normativo (a este fichero).

**Cambios integrados en v8 (de las auditorías Gemini-1 y ChatGPT-2, verificados antes de aplicar):**

*Verificados empíricamente el 27-08-2026:*
- **`elevation` de Open-Meteo tiene tres semánticas** (ChatGPT-2, BLOQUEANTE; verificado con las 3 llamadas): por defecto = DEM de downscaling en la coordenada (1542 m en la coord exacta; 1302 con la coord redondeada — ¡el redondeo importa!); `&elevation=1650` = ajusta superficie a cota real (P_sfc 836 ≈ 843 medidos); `&elevation=nan` = cota real de la celda del modelo (**1067 m**). Consecuencias: Δh de aerosol pasa de 348 a **583 m**; todas las llamadas de superficie llevan `&elevation=1650` y coordenadas exactas 38.16583/−2.32672. *(Invalida la interpretación de un "verificado" de v5: se verificó el valor, no su significado — segunda vez con la misma lección.)*
- **RainViewer discontinuó el nowcast el 1-1-2026** (ChatGPT-2; verificado: `nowcast: 0 frames`). Queda solo radar observado (licencia personal/educativa); el nowcast de precipitación será propio (advección).
- **BDRC (dust.aemet.es): THREDDS navegable pero datos con 401** en fileServer/OPeNDAP/NCSS incluso en la raíz "Public" (Gemini-1, BLOQUEANTE; verificado). BDRC sale de la cadena por defecto del AOD_dust; GEOS-FP promovido.
- **El dominio EPS `ecmwf_ifs` (9 km) existe pero hoy no sirve cloud_cover en Nerpio** (0 valores; ChatGPT-2 lo propuso con etiquetas [LO SÉ]/[NO ME CONSTA] exactas). Queda como prueba en sombra periódica.
- **Texto normativo obsoleto en v7 confirmado por grep** (ChatGPT-2) → esta v8.

*Adoptados por lógica/documentación (ChatGPT-2):*
- Horas-SNR: separar `Q_cond` y `E[Q] = P_usable × Q_cond`; publicar ambas ("si despeja / esperadas").
- Techo: "probabilidad de condiciones aptas para abrir"; climatología como feature/intercepto (multiplicarla sobre P calibrada contaba dos veces el prior); validación asimétrica contra techo real.
- Capas de nubes ECMWF derivadas de RH en niveles fijos → en un sitio a 1650 m "low" incluye niveles bajo tierra: reconstrucción site-relative por proveedor; C_eff como candidato a validar (no axioma).
- MOS "desde el día 1" matizado: AEMET OpenData no ofrece archivo horario largo (endpoint = tiempo reciente; pendiente confirmar con clave) → **las etiquetas históricas de nubes/cielo salen del TESS (2019→)**, hallazgo propio que ningún auditor explotó; T/viento superficie: ERA5-Land como pseudo-obs o serie propia.
- LUT de SkyCalc sin eje AOD (SkyCalc no lo expone); corrección de aerosol aparte vía k.
- Bucle 1 renombrado "AR inspirada en Masciadri" (el paper usa P=50 a 1 min multi-noche; réplica como challenger) y restringido a variables inerciales (nubes por extrapolación cinemática — coincide con Gemini-1).
- OpenNGC `SurfBr` solo galaxias/banda B → contraste cuantitativo solo para la lista curada; categorías de dificultad para el resto.
- Airglow: F10.7 como componente lenta suavizada (27/81 d) con incertidumbre — no predictor horario del MVP.
- `setup_id` obligatorio en cada FWHM + tabla de configuración instrumental.
- Calibrador de P: logístico global con covariables; estratificar solo con muestra demostrada.
- Rodajas: Calima + Transparencia fusionadas (el catálogo v7 tenía un parámetro sin rodaja).
- Dos MVPs con nombre: operacional (rodajas 1–3) / recomendador (4–6) — resolvía la contradicción "producto central en Fase 1" vs "necesita fondo y seeing".
- Atlas Lorenz: licencia comercial no confirmada → benchmark. CAMS global ~45 km (no 11).
- HV: contrato h = AGL (z_geopotencial − 1650) con test sintético.

*Adoptados de Gemini-1:*
- CloudWatcher: mide la ventana 8–14 µm, no el IR integral (coincide con ChatGPT-2 vía "Corrected Sky Temperature") → predictor empírico calibrado contra eventos de rocío como primario; Brunt fallback. Identificar la semántica exacta del campo de cloud.html.
- Término BL de HV con escala dinámica (BLH del ECMWF 9 km) como challenger en sombra.
- `provider_model_version` como feature + decaimiento temporal de muestras en el Bucle 5.
- Filtro de excentricidad en el pipeline FWHM.
- Validación estratificada por régimen meteorológico (frentes vs convección) además de walk-forward.

*Rechazados con motivo:*
- "Migrar todo al ECMWF 9 km" (ChatGPT-1) — sin niveles de presión (verificado): híbrido.
- "Eliminar la física analítica del seeing, GBM directo" (Gemini-1) — arranque en frío sin FWHM histórico y sin física no hay producto día-1 ni prior para sitios sin sensores; el GBM ya es el challenger final del plan.
- Rodajas 1-2-6 de Gemini (seeing antes que seguridad) — para un observatorio remoto los gates no son opcionales; ChatGPT-2 (1-2-3) coherente con su propia crítica.
- BDRC como "institucional GTS/EUMETCast" (Gemini-1) — el 401 es real pero la vía es un login/registro cuyas condiciones se desconocen: "pendiente de credenciales", no "imposible".

**Marcador de auditorías (verificación ejecutada):** ChatGPT-2: 6 bloqueantes → 4 verificados y confirmados, 2 correctos por lógica; etiquetado [LO SÉ]/[NO ME CONSTA] impecable; la mejor ronda del proyecto. Gemini-1: 5/6 objeciones válidas (1 verificada), 1 tropiezo de lectura (propuso verificar el backfill de miembros EPS que el documento ya declaraba imposible) y 1 detalle inflado. ChatGPT-1 (sobre v5): ~20 confirmaciones, 6–7 huecos reales, 1 error corregido (9 km).

## v7 — Documento maestro para auditoría cruzada (27-08-2026)

v6 íntegra + Guía para el auditor externo (§0: qué atacar, escala de honestidad, formato) + Plan de implementación (§9: catálogo de parámetros de cara al usuario, tronco Fase 0 + rodajas verticales con DoD, lienzo nocturno sobre la orografía, predicción de techo, "se muestra la noche / se archiva el día"). Prompt de auditoría en `PROMPT_AUDITORIA_V7.md`.

## v6 — Rediseño tras auditoría ChatGPT-1, contrastada (27-08-2026)

Correcciones factuales verificadas: Historical Forecast = serie de leads cortos (no "tal como se emitió"); Previous Runs = backfill determinista real (≥2,5 años ecmwf_ifs025); **miembros EPS retenidos solo ~4–5 días → archivarlos desde el día 1**; "probabilidad real" → P_raw + calibrador; ECMWF híbrido 9 km (superficie/BLH) + 0.25° (perfiles); v_eff definida. Rediseño: score único → tres salidas; horas-SNR como producto central; bandas fotométricas separadas (V/sensor/e⁻); seeing en terciles; β de Richardson → features+flag (β como challenger); B_moon físico=0 bajo horizonte (rolloff=UI); LUT SkyCalc para NB; rocío con T_sky medida y margen en °C; almacenamiento raw+canónico ancho (fuera EAV); sin Redis/Celery; Fase 0 de instrumentación; presupuesto.

## v5 — Verificación empírica de la ingesta (26/27-08-2026)

Todas las APIs llamadas en real. Hallazgos: `dust` de Open-Meteo AQ = µg/m³ superficie (NO AOD de polvo; la corrección v4 se quedaba sin fuente síncrona → CAMS prefetch + BDRC + heurística); Ensemble API (51 miembros EPS); Historical/Previous Runs; vientos en km/h por defecto (→ `&wind_speed_unit=ms`); presión de sitio por cota real; endpoint Wyoming migrado a wsgi+CSV; K&S rama ρ<10° + validación SkyCalc; twilight; zodiacal Leinert; sesgo de censura del dataset. **Inventario de AstroCamp verificado**: TESS stars289 (serie pública desde ~2019, 21.97 mag/arcsec² medidos; API Grafana `tsdb/query` datasourceId:2), allsky indi-allsky, 2 CloudWatchers, 2 estaciones (843 hPa), estado de techos, horas de cúpula 2012–2026. Webs analizadas: DarkSkySites (LUMIX/APEX/LLFC), lightpollutionmap (SB_2012–2025, API con key), red STARS4ALL (658 dashboards; conector sondeado en 19 estaciones: ~40 % vivas), GEOS-FP accesible, F10.7 JSON, OpenTopoData, RainViewer, Barcelona Dust RC.

## v4 y anteriores (documento original + 2 revisiones externas previas)

v4: filtro de niveles subterráneos, corrección de AOD por especies, acoplamiento viento-rocío, Ri_bulk reescalado, mar de nubes (γ con signo), rolloff lunar, α_comp por morfología, FlatBuffers/cdsapi asíncrono/particionado Hive. v3: modelo radiativo de rocío, detector Ri, retrodispersión LP por nubes, doble zona sb_core/sb_faint, masa de aire dinámica, Parquet+DuckDB, árboles-con-lags primero. v2: checklist exhaustivo de variables, Hufnagel–Valley implementable, endpoints y snippets, sistemas operacionales profesionales (ALTA/FATE/MKWC), motor de recomendación de targets. v1: concepción (cinco familias de parámetros, K&S, ensemble multi-modelo, verificación como producto).

---

**Método de versionado adoptado** (ficha CabraBase `auditoria-cruzada-de-documentos`): el autor no audita su propio documento — cada versión mayor pasa por auditoría externa cruzada + verificación empírica de las afirmaciones de TODOS (documento y auditores) antes de aplicarse. Verificar existencia ≠ verificar significado.
