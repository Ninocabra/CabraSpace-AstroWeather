# Publicar más noches: hasta dónde llega la fórmula de capas

23-12-2026. Programado y **sin publicar**: solo sale con la fórmula de capas encendida
(`rooflayers.PUBLISHED_FORMULA`), que sigue en `vigente`.

## 1. La respuesta corta

**De momento no se publica ninguna noche más. La de dentro de 2 días se queda en la puerta;
las de 3 y 4 están lejos.** Todo lo demás está hecho: el día que un plazo pase, se abre
cambiando una tabla y la web ya lo pinta.

Regla fijada antes de medir: un plazo se publica si la fórmula bate **con claridad** (el
intervalo del 95 % no toca el cero) a los dos rivales: decir siempre «abre», en aciertos, y
la frecuencia del mes, en Brier. Detrás de un plazo que no pasa no se publica ninguno.

| antelación | noches | acierta | siempre «abre» | ventaja en aciertos por noche | Brier: capas / mes | diferencia de Brier | ¿pasa? |
|---|---|---|---|---|---|---|---|
| el mismo día | 83 | 76 | 62 | +0,169 [+0,036, +0,313] | 0,072 / 0,183 | −0,111 [−0,173, −0,050] | sí |
| 1 día | 81 | 72 | 60 | +0,148 [+0,012, +0,297] | 0,095 / 0,186 | −0,091 [−0,163, −0,018] | sí |
| **2 días** | 80 | 69 | 59 | **+0,125 [−0,025, +0,275]** | 0,108 / 0,188 | −0,080 [−0,156, −0,002] | **no, por poco** |
| 3 días | 79 | 66 | 58 | +0,101 [−0,051, +0,266] | 0,122 / 0,190 | −0,068 [−0,152, +0,019] | no |
| 4 días | 78 | 63 | 57 | +0,077 [−0,115, +0,256] | 0,150 / 0,192 | −0,042 [−0,135, +0,057] | no |

Noches del 17-09 al 21-12-2026. Cada una se predice con un ajuste hecho solo con noches ya
cerradas y con la previsión que había en el archivo a las 15 UTC (por `retrieved_at`). «Abre»
es techo abierto 2 h o más. Control: dándole a cada noche la previsión de otra, los cinco
plazos pierden contra los dos rivales.

**Una corrección que cambia la respuesta.** La primera cuenta remuestreaba noches sueltas y
daba por claros los 2 días ([+0,013, +0,225]). Pero el tiempo dura varios días: diez noches
seguidas de anticiclón no son diez pruebas. Remuestreando bloques de 3, 5 y 7 noches seguidas
(en la tabla, el intervalo más ancho de los tres), los 2 días tocan el cero. Lo cazó la
revisión externa.

**Decisión de Nino.** A 2 días la fórmula acierta 69 de 80 y mejora a la frecuencia del mes;
lo que no está demostrado, con un solo otoño, es que acierte más que «siempre abre». Si prefiere publicarlos ya, es poner `True` en
`LEAD_SKILL[2]["clara"]`. No corre prisa: la fórmula de capas aún no está encendida.

Otras tres cosas medidas:

- **La hora de la pasada.** `noche.json` se rehace cada 6 h. Con lo que hay a las 00 o a las 06
  UTC, la noche de ese mismo día acierta 72 de 82, no 76 de 83. Por eso la frase publicada
  dice «con la previsión de las 15 UTC».
- **El ajuste congelado.** La medida reajusta los coeficientes cada día y producción todavía no
  (mejora 7). Congelándolos el 27-10 los aciertos son los mismos: 50 y 50 de 52 el mismo día,
  45 y 45 de 50 a un día, 41 y 42 de 49 a dos.
- **Decir «como la última noche»** acierta 71 de 83 el mismo día: la fórmula, 76, le gana pero
  sin claridad (+0,060 [−0,024, +0,145]). A 1 y a 2 días sí la bate (60 de 81 y 55 de 80).

## 2. Qué sale en `noche.json`

- `noches`: las dos de siempre, enteras. Con capas ganan `antelacion_dias` y `fiabilidad`.
- `noches_siguientes`: lista nueva, solo con capas; hoy sale vacía. Cada noche lleva probabilidad, veredicto,
  ventana, horas esperadas y horas. Sin catálogo, seeing ni recomendaciones.
- `fiabilidad`: `noches`, `aciertos`, `siempre_abre`, `desde`, `hasta` y la frase en
  `texto` / `texto_en`: «Con la previsión de las 15 UTC, el mismo día acierta 76 de 83 noches;
  decir siempre «abre», 62.»

**Por qué van aparte y no como tercera noche de `noches`.** Quien lee `noches` (la web, la
nota diaria, el examen, la noche en curso) cuenta con que la primera es la de hoy, la segunda
la de mañana y todas llevan cielo y catálogo. Por eso `nights=2` sigue igual en
`archive_prediction`, `webpublish` y `write`. La nota de los plazos largos ya la lleva la
sombra (`formula_shadow`, noches 0 a 4).

Si una noche de un plazo abierto no se puede calcular o cae a la fórmula vigente, no sale,
y `confianza.avisos` dice por qué. Un fallo ahí no impide publicar hoy y mañana.

Los números están en `webexport.LEAD_SKILL`: **son una foto del 23-12**, no se recalculan
solos.

## 3. Lo que cuesta

Mismo instante y mismos datos, sin red (la cúpula sale sin nubes en las dos):

| | `noche.json` | comprimido | construirlo (procesador) |
|---|---|---|---|
| main, vigente | 772.582 | 77.377 | 147 s |
| esta rama, vigente | 773.529 | 77.660 | 146 s |
| esta rama, capas | 776.793 | 78.449 | 86 s |
| esta rama, capas y los 2 días abiertos | 783.463 | 78.987 | 88 s |

Una noche de más pesaría 6,7 KB (0,5 comprimida) y costaría **1 s de procesador**. Los tiempos son
de un PC cargado, 4 o 5 veces más lento que el runner: valen para comparar entre sí.

## 4. Dos defectos arreglados de paso

1. **El plan B de la nube decía mal de qué modelo era.** Cuando esa noche no hay nube del
   modelo de la curva se coge la de otro, pero se seguía firmando con el nombre del primero. Si
   el otro era WeatherNext, `noche.json` publicaba su nube cruda, que sus términos prohíben.
   Ahora cada hora lleva el modelo de su propia fila. Además el plan B **se leía a sí mismo**:
   lo publicado se archiva como modelo `astroweather` con la hora de la pasada, así que siempre
   era la fila más nueva. Ya no puede.
2. **Faltaba citar a Open-Meteo.** Su licencia (CC BY 4.0) pide crédito, enlace a su página, a
   la licencia y decir que se ha modificado. Va en `atribucion` con las dos fórmulas.

**Con `vigente` no cambia nada más.** Comparado valor a valor con main, con el mismo instante
y los mismos datos: 29.857 valores iguales, 0 distintos y 13 añadidos (los 6 campos de la
fórmula de capas y los 7 de la cita de Open-Meteo).

Para compararlo hubo que poner DuckDB en un hilo. Sin eso, **dos pasadas seguidas de main
tampoco salen iguales** (unos 60 valores del seeing): cuatro modelos empatan en `run_utc` y
el viento en altura se coge de cualquiera (`queries.py`). Es de antes y no se ha tocado.

## 5. Repetir la medida

```powershell
python tools\lead_skill.py --root "C:\Users\ninoc\Documents\PixInsight\CabraSpace\AstroWeather-Archive"
```

Solo lee; unos minutos. Para abrir un plazo: repetirla con más noches (`--hasta`), y si la
última línea dice SI, cambiar la tabla `LEAD_SKILL` entera. La web ya pinta las que lleguen.

Pruebas: `tests/test_mas_noches.py`.
