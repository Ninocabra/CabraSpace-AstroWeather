# La fórmula de capas: P(techo abierto) con nube por capas, lluvia y viento

23-12-2026. Está programada, calculándose en cada pasada y **sin publicar**: el
interruptor sigue en `vigente`.

## 1. Qué es

Una logística con cinco variables, fijadas antes de medir: nube baja, media y alta (la
media de `ecmwf_ifs`, `icon_seamless`, `gfs_seamless` y `meteofrance_seamless`),
probabilidad de lluvia y racha (las dos de `ecmwf_ifs`). Se ajusta contra el techo real,
solo con horas de noche astronómica: 112 noches y 855 horas, del 27-08 al 22-12.

| base | nube baja | nube media | nube alta | prob. de lluvia | racha (por 10 m/s) |
|---|---|---|---|---|---|
| +3,31 | −4,74 | −4,18 | −1,17 | −3,35 | −2,53 |

Una nube baja pesa cuatro veces lo que una alta; la vigente las suma en una sola cifra.

Lo que cambia respecto a la vigente:

- **Una vara para todas las noches.** Hoy la víspera se calcula contra el fotómetro
  (cielo despejado). Con capas, esta noche y las siguientes dicen lo mismo: P(techo abierto).
- **El viento va dentro.** Baja la probabilidad y sale en «limita», pero no pone la hora a
  cero. Solo cierra por encima de 25 m/s (90 km/h) de racha prevista: la mayor del archivo
  es 24,7, así que por encima no hay ni una hora de la que aprender.
- **La lluvia sigue cerrando** exactamente igual que hoy.

Código: `astroweather/rooflayers.py` (variables, ajuste, interruptor), `tonight.py`,
`gates.py`, `webexport.py` y `formulashadow.py` (la sombra).

## 2. Lo medido

Retroanálisis con el código de producción: cada noche se predice con un ajuste hecho solo
con las noches ya cerradas y con las previsiones archivadas a las 15 UTC. Noches del 27-10
al 22-12, contra lo que se publicó de verdad. Brier: menos es mejor. Intervalos del 95 %,
remuestreando noches enteras.

| | casos | capas | publicado | diferencia | aciertos |
|---|---|---|---|---|---|
| hora a hora, mismo día | 564 h, 53 noches | 0,093 | 0,141 | **−0,048 [−0,088, −0,014]** | 498 contra 447 |
| hora a hora, víspera | 553 h, 52 noches | 0,117 | 0,130 | −0,013 [−0,059, +0,028] | 461 contra 456 |
| por noche, mismo día | 52 noches | 0,066 | 0,090 | −0,024 [−0,075, +0,017] | 50 contra 46 |
| por noche, víspera | 51 noches | 0,100 | 0,112 | −0,012 [−0,083, +0,050] | 46 contra 46 |

**Solo la primera fila está demostrada.** En las otras tres la fórmula sale mejor, pero la
diferencia cabe en el azar.

A 2, 3 y 4 días acierta 43, 41 y 38 de 51 noches. Decir siempre «Abierto» acierta 36, y
ninguna de las tres diferencias de Brier contra decir la media se separa de cero.

**Control en rojo.** Con el techo de otra noche en el ajuste, la propia fórmula se niega a
guardarse (61 de 61 ajustes salen sin sentido físico). Saltándose esa guarda, pierde contra
lo publicado en las cinco barajas, hora a hora y con puertas (+0,02 a +0,14).

**El viento.** De las 128 horas oscuras que cerró la puerta publicada, el techo estuvo
abierto el 16 %. De las 57 que cerró la lluvia, el 2 %. La noche del 21-11 se publicó 0 % y
abrió 11 h; capas habría dicho 79 %. Poner las puertas de hoy encima de la fórmula nueva la
empeora 0,008 el mismo día y 0,020 la víspera, sin salir del ruido.

**Por qué la racha va sin corregir.** El factor de hoy (×1,80) sale del viento medio de
todas las horas, casi todas de calma. Por tramos, con racha prevista de 0-4 m/s el modelo se
queda corto (0,8 previsto, 3,2 medido), pero de 12 en adelante ya no (5,5 contra 5,0). Al
multiplicarlo todo, la puerta «de 11,1 m/s» cierra en realidad con 6,2 m/s previstos.

**Un ajuste para todas las antelaciones.** Uno por cada antelación puntúa peor a día 0
(+0,008 [+0,003, +0,015]) y no mejora ninguna. Añadir la antelación como variable no cambia
nada (−0,0000 [−0,0006, +0,0005]).

## 3. Si faltan datos

| qué falta | qué sale |
|---|---|
| un modelo (o publica una capa vacía, o cambia de escala) | el ajuste hecho con los otros tres, y se avisa. Cuesta como mucho 0,015 de Brier hora a hora; con cualquiera de los cuatro fuera sigue por delante de lo publicado |
| dos modelos, la racha, la lluvia, o el fichero de ajuste (ausente o ilegible) | la fórmula vigente entera, y se avisa. Nunca una mezcla ni unos coeficientes de repuesto |
| la última recogida tiene más de 24 h | cuenta como que falta |

Una recogida rota se reconoce comparándola con los otros modelos. Con una capa vacía puesta
a propósito, se detecta en el 69-73 % de las recogidas si es la baja, 87-89 % la media y
95-98 % la alta. Lo que se escapa son sobre todo noches en que tampoco los demás ven nubes.

## 4. Límites

1. **Un solo otoño.** No ha visto ni enero ni la primavera, y la elección de estas cinco
   variables se hizo mirando el mismo periodo con el que se mide aquí. La comparación limpia
   es la sombra, que empieza ahora.
2. **Poca nube y mucho viento** (racha prevista de 8 m/s o más): peca de optimista, 0,43
   contra 0,24 real entre 8 y 10 m/s, pero son 8 noches.
3. A 4 días no llega Meteo-France: sale siempre con tres modelos.
4. El ajuste se renueva solo desde que está en el examen automático (trabajo
   `formulas_ajuste`): cada día, y solo si el nuevo gana al de ayer. Si conviene publicarla lo
   dice otro examen, `formula_examen`, con lo que archive la sombra
   (`docs/aprendizaje_continuo.md`, sección 5).

## 5. La sombra

El trabajo `sombra` corre cada 6 h, después de publicar, y archiva en `formula_shadow` lo
que dicen las dos fórmulas para las noches 0 a 4, hora a hora y el veredicto. Si falla, la
publicación ya ha salido. La nota diaria las puntúa y el resumen está en `marcador.json`,
`salud.formulas`: noches, aciertos, Brier y diferencia con su intervalo (a partir de 10
noches) por cada antelación. `dif_brier` negativo quiere decir que gana capas. Si la sombra
estuvo parada, esa antelación se queda sin puntuar: no se da por dicho hoy lo de otro día.
Si lleva más de 18 horas sin archivar nada que sirva, la salud da aviso (`salud.fuentes`).

**Coste: unos 15 s por pasada con previsión** (cuatro al día), estimado, no medido en el
runner. En este PC, con los 10.903 ficheros del archivo, la sombra tarda 0,56-0,66 de lo que
tarda `prediccion`, y `prediccion` tarda allí 22-26 s. Esas pasadas ya facturan 4 o 5 minutos;
15 s más harán saltar al siguiente una de cada cuatro: unos 30 minutos facturados al mes.

## 6. Encenderla y volver atrás

En `astroweather/rooflayers.py`:

```python
PUBLISHED_FORMULA = FORMULA_LAYERS    # encender
PUBLISHED_FORMULA = FORMULA_CURRENT   # volver atrás
```

No hay que tocar nada más, y volver atrás no pierde datos. Antes de encenderla, comprobar
que existe `roof_layers.json` en el archivo (lo crea la primera pasada de la sombra); sin él
sale la vigente con un aviso.

Con ella encendida, el examen de la curva vigente (`curvecontest.roof_duel`) coge su nube y sus
puertas de `formula_shadow`: las de lo publicado pasan a ser las de capas.

## 7. Repetir las cifras

```powershell
python tools\formula_capas.py --root "C:\Users\ninoc\Documents\PixInsight\CabraSpace\AstroWeather-Archive"
```

Solo lee. Da todo lo contado contra lo publicado, el control, las puertas y lo que cuesta
perder un modelo. **No da** cinco cosas que se midieron aparte, con guiones que no se han
guardado: un ajuste por antelación frente a uno solo, la racha prevista por tramos, el acierto
con poca nube y mucho viento, el
porcentaje de recogidas rotas que se detectan y el coste.
