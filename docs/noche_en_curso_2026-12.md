# La noche en curso: la previsión, corregida con el techo de ahora (23-12-2026)

**Qué hace.** De noche, cada pasada del colector (30 min) coge la probabilidad horaria ya publicada y la mueve hacia
lo que dice el techo en ese momento. Mucho en la hora siguiente, casi nada a ocho horas. Va en `ahora.json`, en un
bloque nuevo, `noche_en_curso`. `noche.json` no se toca ni se rehace.

**Qué se gana**, medido en 54 noches que no se usaron para ajustar (27-10 a 22-12): el error (Brier) baja a la mitad a
media hora y un tercio a una hora. A partir de ahí la ventaja se va apagando, y a ninguna distancia empeora.

Código: `astroweather/nowcast.py` · publicación: `webpublish.publicar_ahora` · examen: `tools/noche_en_curso.py` ·
pruebas: `tests/test_nowcast.py`.

## 1. Cómo corrige

    peso w = exp(-h / memoria)      h = horas entre la lectura del techo y la hora prevista
    logit(corregida) = (1 - w) · logit(publicada) + w · nivel

| Techo | nivel | equivale a | memoria |
|---|---|---|---|
| abierto | +3,90 | 98 % | 3,19 h |
| cerrado | −3,37 | 3 % | 2,64 h |

Son constantes en el código, con fecha (`PARAMS`), y no un fichero de estado: se mueven poco (ajustadas noche a noche
desde el 27-10, la memoria con techo abierto va de 2,97 a 3,35 h y la de cerrado de 2,33 a 2,66) y un fichero suelto
tendría que viajar por el archivo y podría pisarlo una máquina atrasada. Se rehacen con
`python -m astroweather.nowcast --fit --root <archivo>` (35 s); `nowcast.fit()` y `nowcast.refit()` quedan listas para
quien quiera meterlas en un examen automático. `curvecontest.py` no se ha tocado.

**Cuatro garantías que no dependen del ajuste:** una hora cerrada por una puerta de seguridad no sube nunca · un techo
cerrado nunca sube una hora y uno abierto nunca la baja · sin lectura que valga, sale la publicada tal cual · si falta
un dato, el bloque lo dice en `motivo` y no corrige: nunca pone un valor de repuesto.

### Cuándo no se corrige

**Si la página viene sin techos** se usa la última fila del archivo, con la misma regla que una lectura en vivo: su
cuenta decide si es «abierto» o «parcial» (1 de 18 no es abierto), su hora decide si es vieja, y el «Safe/Unsafe» de la
página solo se cruza con ella si las separan 5 minutos o menos. Si no consta cuántos había abiertos, `sin_lectura`.

| `motivo` | Cuándo |
|---|---|
| `aun_no_abren` | techo cerrado antes de ocaso + 30 min |
| `lectura_vieja` | más de 90 min, o página congelada (la estación y los detectores parados; no ha pasado nunca de noche en 1.937 paneles) |
| `sin_lectura` | no hay dato del techo |
| `sin_seguridad` | hay techo pero falta el «Safe/Unsafe», o es de otro momento: no se puede saber si la lectura se contradice |
| `lectura_contradictoria` | cerrado con el observatorio en «Safe», abierto con «Unsafe», o menos de la mitad de los techos abiertos |
| `sin_prevision` | nadie ha publicado una previsión para esta noche |
| `prevision_incompleta` | a la publicada le falta alguna hora de las que quedan, o el dato de su puerta |

En las 1.977 pasadas nocturnas del archivo: 60 `sin_seguridad` (casi todas, páginas crudas que no se guardaron) y
ninguna con la previsión incompleta. En los `ahora.json` publicados, 24 de 2.375 paneles con techo no traían seguridad,
y en otros 72 la web de AstroCamp no contestó.

**Abren con el ocaso, no con la noche astronómica.** En 62 aperturas (agosto a diciembre) la mediana es 5 min después
del ocaso y hora y media antes de la noche astronómica; 44 de las 62 son antes de ocaso + 30 min.

**El «Safe/Unsafe» del observatorio aporta; el CloudWatcher, no más que él.** Pasada la primera hora tras el ocaso, un
techo cerrado estaba abierto una hora después el 51 % de las veces con «Safe» (43 lecturas, 22 noches) y el 8 % con
«Unsafe» (439 lecturas, 39 noches). Usarlo baja el Brier a media hora de 0,077 a 0,067. No se usan la allsky ni el
consenso.

## 2. El examen

Cada noche se corrige con los números ajustados **solo con las noches anteriores**, el techo tal como se leyó
(`retrieved_at`) y la última previsión ya publicada en ese instante. La verdad son las lecturas del techo que llegaron
después. La forma se fijó mirando solo noches anteriores al 27-10 (commit `60efcd4`, previo al examen). Intervalos del
95 % remuestreando noches enteras. Brier: menos es mejor.

    python tools/noche_en_curso.py --root <archivo>

| A | Publicada | Corregida | «Seguirá como ahora» | Corregida − publicada | Barajada − publicada |
|---|---|---|---|---|---|
| 0,5 h | 0,134 | **0,067** | 0,050 | −0,067 [−0,096, −0,042] | +0,182 [+0,110, +0,262] |
| 1 h | 0,134 | **0,083** | 0,072 | −0,051 [−0,078, −0,027] | +0,149 [+0,088, +0,218] |
| 2 h | 0,134 | **0,102** | 0,111 | −0,032 [−0,059, −0,009] | +0,082 [+0,045, +0,125] |
| 3 h | 0,133 | **0,110** | 0,146 | −0,023 [−0,048, +0,000] | +0,043 [+0,014, +0,073] |
| 4 h | 0,134 | **0,115** | 0,154 | −0,019 [−0,041, +0,001] | +0,022 [+0,000, +0,045] |
| 6 h | 0,138 | **0,121** | 0,182 | −0,017 [−0,033, −0,003] | +0,005 [−0,007, +0,017] |

- **Contra la publicada** gana claro hasta 2 h. A 3 y 4 h la mejora roza el cero: probable, no demostrada.
- **Contra «seguirá como ahora»** la corregida pierde a 0,5 y 1 h (0,067 y 0,083 contra 0,050 y 0,072) y gana desde las
  2 h. La razón está en las puertas: con el techo abierto y una puerta de viento cerrando la hora, aquí se publica 0 a
  propósito. Pasó en 4 noches, y a la media hora el techo seguía abierto el 84 % de las veces. En las horas que no
  cierra ninguna puerta la corregida gana en todos los plazos: 0,035 contra 0,036 a media hora, 0,058 contra 0,065 a
  1 h, 0,087 contra 0,111 a 2 h y 0,119 contra 0,183 a 6 h.
- **Control barajado** (corregir con el techo de otra noche del examen): empeora, como tiene que ser. En 20 barajes el
  mejor resultado a 4 h es −0,003 y a 6 h −0,007; lo real es −0,019 y −0,017.

**Las dos primeras horas de la noche y el resto:**

| A | Dos primeras horas | Resto |
|---|---|---|
| 0,5 h | −0,065 [−0,105, −0,025] | −0,067 [−0,098, −0,041] |
| 1 h | −0,041 [−0,077, −0,009] | −0,053 [−0,084, −0,026] |
| 2 h | −0,011 [−0,047, +0,022] | −0,036 [−0,065, −0,010] |
| 3 h | −0,002 [−0,033, +0,029] | −0,024 [−0,051, −0,000] |
| 4 h | — | −0,019 [−0,041, +0,001] |
| 6 h | — | −0,017 [−0,033, −0,003] |

Al empezar la noche el techo ayuda solo para la hora siguiente. A 4 y 6 h no hay lecturas: serían de antes del ocaso.

**Con otra fórmula debajo.** Con la candidata del análisis de partida (capas de nube, lluvia y racha) en lugar de la
publicada, y los números de aquí sin reajustar: −0,042 [−0,061, −0,025] a 0,5 h, −0,028 [−0,046, −0,014] a 1 h y dentro
del ruido después (de −0,012 a −0,004), sin empeorar en ningún plazo. Cuando cambie la fórmula de verdad se repite con
`--previsiones otra.csv`.

## 3. Tres noches reales, pasada a pasada

`publicada>corregida`, en %; horas UTC (en Nerpio, una más). Enteras:
`python tools/noche_en_curso.py --root <archivo> --noche 2026-10-29`.

**29-10, se cerró a mitad**

| Pasada | Techo | 20 h | 21 h | 22 h | 23 h | 00 h | 02 h | 04 h |
|---|---|---|---|---|---|---|---|---|
| 19:31 | abierto | 50>95 | 35>86 | 29>73 | 29>62 | 28>52 | 28>40 | 27>34 |
| 21:31 | abierto | | 35>97 | 29>93 | 29>84 | 28>72 | 28>52 | 27>39 |
| **22:01** | **cerrado** | | | 29>5 | 29>9 | 28>13 | 28>20 | 27>23 |
| 01:01 | cerrado | | | | | | 28>9 | 27>16 |

El cierre no lo ve venir (a las 21:31 daba un 93 % para las 22 h): se entera en la pasada en que ocurre. No reabrió hasta las 06:31, ya de día.

**30-11, abrió tarde**

| Pasada | Techo | 19 h | 20 h | 21 h | 22 h | 00 h | 02 h | 05 h |
|---|---|---|---|---|---|---|---|---|
| 17:01 | cerrado, `aun_no_abren` | 73>73 | 79>79 | 82>82 | 82>82 | 76>76 | 50>50 | 37>37 |
| 18:31 | cerrado | 73>12 | 79>29 | 82>49 | 82>61 | 76>66 | 50>46 | 37>36 |
| 19:31 | cerrado | 82>5 | 82>13 | 82>31 | 84>51 | 88>77 | 89>84 | 89>88 |
| **20:01** | **abierto** | | 82>97 | 82>95 | 84>94 | 88>92 | 89>91 | 89>90 |

**2-12, abierta entera** (se preveía nube de madrugada y no llegó)

| Pasada | Techo | 21 h | 23 h | 00 h | 01 h | 02 h | 03 h | 05 h |
|---|---|---|---|---|---|---|---|---|
| 18:31 | abierto | 87>94 | 58>75 | 41>57 | 33>46 | 32>41 | 33>39 | 42>46 |
| 22:01 | abierto | | 58>93 | 41>83 | 33>70 | 32>60 | 33>53 | 42>53 |
| 01:01 | abierto | | | | 33>96 | 32>90 | 33>80 | 42>69 |

## 4. El formato, para la web

`ahora.json` gana una clave. `leido_utc` no cambia, ni ninguna clave de `sensores`. Cuando la página viene sin techos,
`sensores` lleva además `techos_abiertos_archivo` y `techos_total_archivo`: la cuenta de la misma fila del archivo que
`techos_estado_archivo`, con la hora de `del_archivo.techos`. `techos_abiertos` y `techos_total` siguen a `null`.

| `noche_en_curso` | Qué significa |
|---|---|
| objeto | es de noche: del ocaso a la última casilla de noche astronómica (la misma regla que `noche.json`: si el alba cae antes de y media, esa última fracción ya no cuenta) |
| `null` | no es de noche |
| la clave no está | el cálculo falló; el motivo queda en el log |

En los dos últimos casos la web pinta `noche.json`, como hasta ahora. Ejemplo real (pasada de las 02:31 UTC del 3-12):

```json
"noche_en_curso": {
 "noche": "2026-12-02",
 "corregida": true,
 "motivo": null,
 "observacion": {
  "techo": "abierto", "techos_abiertos": 18, "techos_total": 18, "seguridad": "Safe",
  "leido_utc": "2026-12-03T02:31:32+00:00", "antiguedad_min": 0.0
 },
 "prevision_utc": "2026-12-02T22:31:57+00:00",
 "horas": [
  {"t_utc": "2026-12-03T02:00:00+00:00", "p_publicada": 0.319, "p_corregida": 0.973, "seguro_para_abrir": true},
  {"t_utc": "2026-12-03T03:00:00+00:00", "p_publicada": 0.326, "p_corregida": 0.936, "seguro_para_abrir": true},
  {"t_utc": "2026-12-03T04:00:00+00:00", "p_publicada": 0.361, "p_corregida": 0.863, "seguro_para_abrir": true},
  {"t_utc": "2026-12-03T05:00:00+00:00", "p_publicada": 0.421, "p_corregida": 0.811, "seguro_para_abrir": true}
 ],
 "ventana": {"desde": "2026-12-03T02:31+00:00", "hasta": "2026-12-03T05:34+00:00", "p_media": 0.894},
 "probabilidad_restante": 0.936,
 "probabilidad_restante_publicada": 0.361,
 "horas_esperadas_restantes": 2.7,
 "horas_esperadas_restantes_publicadas": 1.1,
 "horas_oscuras_restantes": 3.1,
 "texto": "Techo abierto a las 03:31. De 04:00 a 05:00, 94 % de probabilidad de que esté abierto (la previsión decía 33 %). Queda noche útil de 03:31 a 06:34.",
 "texto_en": "Roof open at 03:31. From 04:00 to 05:00, 94% chance that it is open (the forecast said 33%). Usable night left: 03:31 to 06:34.",
 "version": "nowcast/1"
}
```

- `noche`: la fecha en que empezó. De madrugada es la de **ayer**, y `noche.json` ya no la lleva (ver abajo).
- `corregida: false`: las dos columnas de `horas` son iguales y `motivo` dice por qué (tabla del punto 1).
- Con `sin_prevision`, `horas` va vacía; con `prevision_incompleta` van las que haya. En los dos casos `ventana` y los
  cuatro totales (`probabilidad_restante…`, `horas_esperadas_restantes…`) son `null`: **no pintarlos como cero**.
- `observacion.techo`: `"abierto"`, `"cerrado"`, `"parcial"` o `null`. Con la página sin techos, la cuenta y
  `leido_utc` son los de la fila del archivo; `techos_abiertos` y `techos_total` pueden ser `null` si están todos cerrados
  y la fila no traía cuenta.
- `horas`: solo las de noche astronómica que quedan, la que está en curso incluida.
- `ventana`: el tramo seguido más largo con la corregida al 50 % o más; `null` si no hay ninguno.
- `probabilidad_restante`: la misma cuenta que `probabilidad_de_abrir` (dos horas seguidas), sobre lo que queda.
- Los textos llevan la hora de Nerpio; los campos, UTC.

## 5. Coste, fallos y registro

- **Coste:** 0,14 s por pasada en este PC (mediana de 1.303 bloques; 0,25 s en el 95 % de los casos), de día 0,11 s, que son
  la efeméride. La pasada normal dura 45-47 s y GitHub factura por minuto: no cambia el gasto. `ahora.json` pasa de
  0,8 kB a 2,5-3,5 kB de noche. Medido en el runner: no.
- **Si falla,** `ahora.json` sale igual, sin la clave, y el error queda en el log.
- **No se guarda nada nuevo.** Cada bloque publicado queda en el historial git de `ahora.json`, y además se rehace desde
  el archivo, porque sus entradas están allí con su hora: el techo (`measurements`), el «Safe/Unsafe» (las páginas de
  `raw/`) y lo publicado (`night_publications`). Comprobado con los 1.287 `ahora.json` nocturnos publicados desde el
  27-10 que tienen su pasada en el archivo: 1.238 dan las mismas horas, cifra a cifra. En 33 la pasada acababa de
  publicar previsión nueva y el archivo usa la anterior; en 16 la página de AstroCamp vino incompleta o distinta en una
  de las dos lecturas (la web y el archivo la bajan por separado, con segundos de diferencia). Lo que de verdad se
  publicó está siempre en el historial git. Un almacén más serían miles de ficheros al año para repetir lo mismo.

## 6. Límites y cosas vistas de paso

1. **`noche.json` pierde la noche en curso tras las 00 UTC** (`webexport.build` empieza por el día de hoy). Aquí se
   resuelve leyendo la última captura de `night_publications`, pero la web se queda sin esa noche en `noche.json`, y
   nadie la actualiza de madrugada: la previsión de las 04 h es la de las 21 h.
2. **Las puertas cierran horas con el techo abierto de verdad**, sobre todo la del viento. El 21-11 (viento y lluvia) y
   el 25-11 (viento) se publicó 0 % casi toda la noche; el techo estuvo abierto en 14 de 18 y en 7 de 23 pasadas. Aquí
   se respeta la puerta; el sitio de revisarlo es `gates.py`.
3. **El «Safe/Unsafe» no se archiva** en `measurements`: solo está en las páginas crudas. Para el examen se sacó de ahí.
4. **Si no hay previsión de racha, lluvia ni CAPE, `noche.json` publica `seguro_para_abrir: true`** y el hueco solo se
   cuenta en un aviso de `confianza.avisos` (`gates.evaluate` da «ok» a lo que no tiene dato). Desde aquí no se
   distingue de una puerta comprobada. No ha pasado en ninguna de las 422 publicaciones. Si `gates.py` publicara `null`,
   este bloque ya lo diría (`prevision_incompleta`) y no corregiría.
5. **Mejora posible, sin hacer:** entre el ocaso y 30 min después, «cerrado» con «Unsafe» sí informa (abierto a la hora
   el 10 % de las veces, 31 noches). Se vio con el examen ya abierto; cambiar la regla por eso sería afinar con las
   mismas noches con las que se juzga. Hay que probarla con noches nuevas.
6. Son 54 noches de otoño e invierno. En verano, con noches cortas y tormentas, no está medido.
